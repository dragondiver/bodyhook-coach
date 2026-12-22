"""The sign-in of the MCP server: the fixed token, the tokens of an OIDC provider, the Host header
and the settings. The provider and its keys are made here; nothing goes over the network."""

import json
import logging
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx2
import jwt
import pytest
from conftest import AUTH, EXAMPLE, TOKEN
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from bodyhook_coach import oidc
from bodyhook_coach.app import create_app
from bodyhook_coach.oidc import Rejected
from bodyhook_coach.settings import Oidc, Settings, SettingsError

ISSUER = "https://login.example.com"
AUDIENCE = "project-1"
SUBJECT = "user-123456"
MCP_TOKEN = "m" * 32
PUBLIC = "https://coach.example.com/coach"
METADATA = "/.well-known/oauth-protected-resource/coach/mcp"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def jwk(key, kid: str) -> dict:
    data = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    return data | {"kid": kid, "use": "sig"}


class Provider:
    """The answers of the provider, and a count of the requests."""

    def __init__(self):
        self.down = False
        self.discovery = {"issuer": ISSUER, "jwks_uri": f"{ISSUER}/keys"}
        self.keys = [jwk(KEY, "k1")]
        self.requests: list[str] = []

    def __call__(self, url: str) -> object:
        self.requests.append(url)
        if self.down:
            raise ConnectionError("down")
        if url == f"{ISSUER}/.well-known/openid-configuration":
            return self.discovery
        assert url == self.discovery["jwks_uri"]
        return {"keys": self.keys}


def token(key=KEY, kid="k1", algorithm="RS256", **changes) -> str:
    claims = {"iss": ISSUER, "aud": [AUDIENCE, "other"], "sub": SUBJECT, "exp": int(time.time()) + 600}
    claims |= changes
    claims = {k: v for k, v in claims.items() if v is not None}
    return jwt.encode(claims, key, algorithm=algorithm, headers={"kid": kid})


def make_settings(tmp_path, **changes) -> Settings:
    values = {
        "token": TOKEN,
        "db_path": tmp_path / "test.sqlite3",
        "max_body_bytes": 1024 * 1024,
        "profile_path": tmp_path / "none.toml",
        "mcp_token": MCP_TOKEN,
        "oidc": Oidc(ISSUER, AUDIENCE, frozenset({SUBJECT})),
        "public_url": PUBLIC,
    }
    return Settings(**(values | changes))


@pytest.fixture
def provider() -> Provider:
    return Provider()


@pytest.fixture
def client(tmp_path, provider):
    app = create_app(make_settings(tmp_path))
    app.state.mcp.verifier.keys._fetch = provider
    with TestClient(app, base_url="http://localhost:8000") as test_client:
        yield test_client


def list_tools(client, bearer: str | None, **headers):
    all_headers = {"Accept": "application/json, text/event-stream"} | headers
    if bearer is not None:
        all_headers["Authorization"] = f"Bearer {bearer}" if isinstance(bearer, str) else b"Bearer " + bearer
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    return client.post("/mcp", json=body, headers=all_headers)


def test_the_fixed_token_and_a_token_of_the_provider_open_mcp(client, provider):
    assert list_tools(client, MCP_TOKEN).status_code == 200
    assert provider.requests == []  # the provider is asked only when a token needs it
    assert list_tools(client, token()).status_code == 200
    assert list_tools(client, token()).status_code == 200
    assert len(provider.requests) == 2  # discovery and keys, one time


def hs256_with_public_key() -> str:
    """The classic confusion: an HMAC with the public key as its secret. PyJWT refuses to make it,
    so the test makes it by hand."""
    import base64
    import hashlib
    import hmac

    pem = KEY.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    part = lambda data: base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=")
    claims = {"iss": ISSUER, "aud": AUDIENCE, "sub": SUBJECT, "exp": int(time.time()) + 600}
    signed = part({"alg": "HS256", "kid": "k1"}) + b"." + part(claims)
    signature = base64.urlsafe_b64encode(hmac.new(pem, signed, hashlib.sha256).digest()).rstrip(b"=")
    return (signed + b"." + signature).decode()


@pytest.mark.parametrize(
    "bad",
    [
        lambda: token(exp=int(time.time()) - 600),
        lambda: token(exp=None),
        lambda: token(iss="https://other.example.com"),
        lambda: token(iss=ISSUER + "/"),
        lambda: token(aud="other"),
        lambda: token(aud=None),
        lambda: token(sub="user-999999"),
        lambda: token(sub=None),
        lambda: token(key=OTHER_KEY),
        lambda: token(kid="unknown"),
        lambda: jwt.encode({"sub": SUBJECT}, None, algorithm="none"),
        hs256_with_public_key,
        lambda: token(algorithm="PS256") + "x",
        lambda: "not.a.token",
        lambda: TOKEN,  # the token of the app
        lambda: "m" * 31,
        lambda: MCP_TOKEN + "m",
        lambda: "ü" * 40,
    ],
    ids=[
        "expired",
        "no-exp",
        "issuer",
        "issuer-slash",
        "audience",
        "no-audience",
        "subject",
        "no-subject",
        "signature",
        "unknown-key",
        "alg-none",
        "hs256-public-key",
        "broken",
        "garbage",
        "app-token",
        "short",
        "long",
        "non-ascii",
    ],
)
def test_a_wrong_token_is_401(client, bad, caplog):
    value = bad()
    with caplog.at_level(logging.DEBUG):
        reply = list_tools(client, value if value.isascii() else value.encode())
    assert reply.status_code == 401
    assert reply.json() == {"error": "The token is missing or incorrect."}
    assert reply.headers["www-authenticate"] == (
        f'Bearer error="invalid_token", resource_metadata="https://coach.example.com{METADATA}"'
    )
    assert value not in caplog.text and SUBJECT not in caplog.text and "user-999999" not in caplog.text


def test_a_foreign_user_appears_in_the_log_with_four_characters(client, caplog):
    list_tools(client, token(sub="stranger-987654"))
    assert "...7654" in caplog.text and "stranger" not in caplog.text


def test_no_token_is_401_with_the_metadata(client):
    reply = list_tools(client, None)
    assert reply.status_code == 401
    assert (
        reply.headers["www-authenticate"] == f'Bearer resource_metadata="https://coach.example.com{METADATA}"'
    )


def test_the_metadata_needs_no_sign_in(client):
    reply = client.get(METADATA)
    assert reply.status_code == 200
    assert reply.json() == {
        "resource": f"{PUBLIC}/mcp",
        "authorization_servers": [ISSUER],
        "bearer_methods_supported": ["header"],
        "resource_name": "Bodyhook Coach",
    }


def test_the_provider_down_is_401_and_it_recovers(tmp_path, provider):
    provider.down = True
    app = create_app(make_settings(tmp_path))
    keys = app.state.mcp.verifier.keys
    now = [1000.0]
    keys._fetch, keys._clock = provider, lambda: now[0]
    with TestClient(app, base_url="http://localhost") as client:  # it starts
        assert list_tools(client, token()).status_code == 401
        provider.down = False
        assert list_tools(client, token()).status_code == 401  # not again so soon
        assert len(provider.requests) == 1
        now[0] += 31
        assert list_tools(client, token()).status_code == 200
        # An unknown key asks again, so a new key of the provider works without a restart.
        provider.keys.append(jwk(OTHER_KEY, "k2"))
        now[0] += 31
        assert list_tools(client, token(key=OTHER_KEY, kid="k2")).status_code == 200
        # Old keys are not used for ever.
        provider.down = True
        now[0] += 3601
        assert list_tools(client, token()).status_code == 401


@pytest.mark.parametrize(
    "discovery",
    [
        {"issuer": "https://other.example.com", "jwks_uri": f"{ISSUER}/keys"},
        {"issuer": ISSUER, "jwks_uri": "http://login.example.com/keys"},
        {"issuer": ISSUER},
        ["not", "an", "object"],
    ],
)
def test_a_wrong_discovery_document_is_401(client, provider, discovery):
    provider.discovery = discovery
    assert list_tools(client, token()).status_code == 401
    assert len(provider.requests) == 1  # it does not fetch keys from there


def test_a_key_with_an_algorithm_opens_only_for_this_algorithm(client, provider):
    provider.keys = [jwk(KEY, "k1") | {"alg": "RS256"}]
    assert list_tools(client, token()).status_code == 200
    assert list_tools(client, token(algorithm="PS256")).status_code == 401


@contextmanager
def web_server(reply):
    """A local server. `reply(handler)` writes the answer to a GET."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            try:
                reply(self)
            except (BrokenPipeError, ConnectionResetError):
                pass  # the coach stopped to read

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as served:
        threading.Thread(target=served.serve_forever, daemon=True).start()
        try:
            yield f"http://127.0.0.1:{served.server_port}/"
        finally:
            served.shutdown()


def answer(body: bytes, status: int = 200, **headers):
    def reply(handler):
        handler.send_response(status)
        for name, value in headers.items():
            handler.send_header(name, value)
        handler.end_headers()
        handler.wfile.write(body)

    return reply


def test_a_reply_of_the_provider_is_read():
    with web_server(answer(b'{"keys": []}')) as url:
        assert oidc.fetch_json(url) == {"keys": []}


def test_a_reply_that_drips_has_a_total_time_limit(monkeypatch):
    monkeypatch.setattr(oidc, "FETCH_TIMEOUT_S", 0.5)

    def drip(handler):
        handler.send_response(200)
        handler.end_headers()
        for _ in range(100):  # 5 s in all, each read is fast
            handler.wfile.write(b" ")
            handler.wfile.flush()
            time.sleep(0.05)

    with web_server(drip) as url:
        began = time.monotonic()
        with pytest.raises(TimeoutError):
            oidc.fetch_json(url)
        assert time.monotonic() - began < 3


def test_a_reply_has_a_size_limit(monkeypatch):
    monkeypatch.setattr(oidc, "MAX_REPLY_BYTES", 1000)
    with web_server(answer(b'"' + b"a" * 5000 + b'"')) as url, pytest.raises(Rejected, match="too large"):
        oidc.fetch_json(url)


@pytest.mark.parametrize("status", [302, 500])
def test_a_redirect_or_an_error_of_the_provider_is_not_followed(status):
    with web_server(answer(b"{}", status, Location="/other")) as url, pytest.raises(httpx2.HTTPStatusError):
        oidc.fetch_json(url)


def test_rejected_is_an_exception_without_values():
    assert str(Rejected("jwks_uri is not an https URL"))


@pytest.mark.parametrize(
    ("host", "status"),
    [
        ("coach.example.com", 200),
        ("coach.example.com:443", 200),
        ("localhost:8000", 200),
        ("127.0.0.1:8767", 200),
        ("evil.example.com", 421),
        ("coach.example.com:444", 421),
    ],
)
def test_the_host_header(client, host, status):
    assert list_tools(client, MCP_TOKEN, Host=host).status_code == status


def test_a_foreign_origin_is_refused(client):
    assert list_tools(client, MCP_TOKEN, Origin="https://coach.example.com").status_code == 200
    assert list_tools(client, MCP_TOKEN, Origin="https://evil.example.com").status_code == 403


def test_without_a_public_url_only_localhost(tmp_path):
    app = create_app(make_settings(tmp_path, oidc=None, public_url=None))
    with TestClient(app, base_url="http://localhost") as client:
        assert list_tools(client, MCP_TOKEN).status_code == 200
        assert list_tools(client, MCP_TOKEN, Host="coach.example.com").status_code == 421
        assert list_tools(client, None).headers["www-authenticate"] == "Bearer"
        assert client.get(METADATA).status_code == 404


def test_only_oidc_has_no_fixed_token(tmp_path, provider):
    app = create_app(make_settings(tmp_path, mcp_token=None))
    app.state.mcp.verifier.keys._fetch = provider
    with TestClient(app, base_url="http://localhost") as client:
        assert list_tools(client, MCP_TOKEN).status_code == 401
        assert list_tools(client, token()).status_code == 200


def test_the_mcp_token_does_not_open_ingest(client):
    headers = {"Authorization": f"Bearer {MCP_TOKEN}"}
    assert client.post("/ingest", json=EXAMPLE, headers=headers).status_code == 401
    assert client.get("/ingest", params={"installation_id": "x"}, headers=headers).status_code == 401
    assert (
        client.post("/ingest", json=EXAMPLE, headers={"Authorization": f"Bearer {token()}"}).status_code
        == 401
    )
    assert client.post("/ingest", json=EXAMPLE, headers=AUTH).status_code == 200
    assert client.get("/health").json() == {"status": "ok"}
    # The Host check is only for /mcp.
    assert client.get("/health", headers={"Host": "other.example.com"}).status_code == 200


def test_without_a_sign_in_for_mcp_there_is_no_mcp(tmp_path):
    app = create_app(make_settings(tmp_path, mcp_token=None, oidc=None))
    with TestClient(app) as client:
        for path in ("/mcp", METADATA):
            reply = client.post(path, json={}, headers={"Authorization": f"Bearer {TOKEN}"})
            assert reply.status_code == 404
            assert reply.json() == {"error": "There is nothing at this URL."}
        assert client.post("/ingest", json=EXAMPLE, headers=AUTH).json() == {"stored": True}


def test_without_a_sign_in_for_mcp_no_mcp_code_runs(tmp_path):
    env = {
        "BODYHOOK_TOKEN": TOKEN,
        "BODYHOOK_DB": str(tmp_path / "db.sqlite3"),
        "BODYHOOK_MCP_TOKEN": "",
        "BODYHOOK_OIDC_ISSUER": "",
        "BODYHOOK_PUBLIC_URL": "",
    }
    code = (
        "import sys; from bodyhook_coach.app import create_app; create_app();"
        "print([m for m in sys.modules if m == 'mcp' or m.startswith(('mcp.', 'jwt'))])"
    )
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[]"


BASE = {"BODYHOOK_TOKEN": TOKEN}
OIDC_ENV = {
    "BODYHOOK_OIDC_ISSUER": ISSUER,
    "BODYHOOK_OIDC_AUDIENCE": AUDIENCE,
    "BODYHOOK_OIDC_SUBJECTS": f" {SUBJECT}, second ,",
    "BODYHOOK_PUBLIC_URL": PUBLIC + "/",
}


def test_settings_for_mcp():
    settings = Settings.from_env(BASE | OIDC_ENV | {"BODYHOOK_MCP_TOKEN": MCP_TOKEN})
    assert settings.mcp_token == MCP_TOKEN and settings.public_url == PUBLIC
    assert settings.oidc == Oidc(ISSUER, AUDIENCE, frozenset({SUBJECT, "second"}))
    empty = {name: "" for name in (*OIDC_ENV, "BODYHOOK_MCP_TOKEN")}
    assert not Settings.from_env(BASE | empty).mcp_enabled


@pytest.mark.parametrize(
    ("changes", "name"),
    [
        ({"BODYHOOK_MCP_TOKEN": "short"}, "BODYHOOK_MCP_TOKEN"),
        ({"BODYHOOK_MCP_TOKEN": "a b" * 20}, "BODYHOOK_MCP_TOKEN"),
        ({"BODYHOOK_MCP_TOKEN": TOKEN}, "different from BODYHOOK_TOKEN"),
        ({"BODYHOOK_OIDC_ISSUER": ISSUER}, "all of BODYHOOK_OIDC_ISSUER"),
        (OIDC_ENV | {"BODYHOOK_OIDC_AUDIENCE": " "}, "all of"),
        (OIDC_ENV | {"BODYHOOK_OIDC_SUBJECTS": " , "}, "all of"),
        (OIDC_ENV | {"BODYHOOK_OIDC_ISSUER": "http://login.example.com"}, "BODYHOOK_OIDC_ISSUER"),
        (OIDC_ENV | {"BODYHOOK_PUBLIC_URL": ""}, "BODYHOOK_PUBLIC_URL"),
        (OIDC_ENV | {"BODYHOOK_PUBLIC_URL": "http://coach.example.com"}, "BODYHOOK_PUBLIC_URL"),
        ({"BODYHOOK_PUBLIC_URL": "coach.example.com"}, "BODYHOOK_PUBLIC_URL"),
        ({"BODYHOOK_PUBLIC_URL": "https://coach.example.com/?a=1"}, "BODYHOOK_PUBLIC_URL"),
        ({"BODYHOOK_PUBLIC_URL": "https://user@coach.example.com"}, "BODYHOOK_PUBLIC_URL"),
        ({"BODYHOOK_PUBLIC_URL": "https://coach.example.com:abc"}, "BODYHOOK_PUBLIC_URL"),
    ],
)
def test_wrong_settings_stop_the_coach_and_do_not_show_a_value(changes, name):
    with pytest.raises(SettingsError, match=name) as error:
        Settings.from_env(BASE | changes)
    assert TOKEN not in str(error.value)
