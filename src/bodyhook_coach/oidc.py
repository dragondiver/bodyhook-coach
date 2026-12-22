"""Checks the access token of an OIDC provider for the MCP server (docs/mcp.md).

The provider signs the tokens. The coach checks each token itself: the signature with the public
keys of the provider, the issuer, the audience, the expiry and the user ID. It asks the provider
only for its discovery document and its keys, at the first token and then about one time an hour.
So the coach starts when the provider is down.

The log never has a token or the content of a token: only the kind of the error, and for a user
that is not allowed the last four characters of the ID.
"""

import json
import logging
import threading
import time
from collections.abc import Callable
from typing import Any

import anyio
import anyio.to_thread
import httpx2
import jwt

from .settings import Oidc

log = logging.getLogger("bodyhook_coach.oidc")

# Only signatures with a public key. So a public key can never work as the secret of an HMAC, and a
# token without a signature (`none`) never passes.
ALGORITHMS = ("RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384", "ES512", "EdDSA")
KEY_TYPES = ("RSA", "EC", "OKP")
KEY_LIFETIME_S = 3600.0
RETRY_S = 30.0  # the shortest time between two requests to the provider
CLOCK_LEEWAY_S = 30
FETCH_TIMEOUT_S = 10.0  # for one request as a whole
MAX_REPLY_BYTES = 1024 * 1024  # a discovery document and a key set are a few KB

Fetch = Callable[[str], object]


class Rejected(Exception):
    """Why a token or an answer of the provider is not accepted. The text has no value of either."""


async def _get(url: str) -> bytes:
    body = bytearray()
    # One limit for the whole request: a limit for each read does not stop a reply that drips.
    with anyio.fail_after(FETCH_TIMEOUT_S):
        async with (
            httpx2.AsyncClient(timeout=FETCH_TIMEOUT_S) as client,  # it does not follow redirects
            client.stream("GET", url, headers={"Accept-Encoding": "identity"}) as response,
        ):
            response.raise_for_status()
            async for chunk in response.aiter_raw():  # as sent: nothing is unpacked in memory
                body += chunk
                if len(body) > MAX_REPLY_BYTES:
                    raise Rejected("the reply of the sign-in provider is too large")
    return bytes(body)


def fetch_json(url: str) -> object:
    """Blocking. Call it from a thread without an event loop."""
    return json.loads(anyio.run(_get, url))


class Keys:
    """The public signing keys of the provider, cached."""

    def __init__(self, issuer: str, fetch: Fetch, clock: Callable[[], float]):
        self._issuer, self._fetch, self._clock = issuer, fetch, clock
        self._keys: dict[str | None, tuple[Any, str | None]] = {}
        self._fetched: float | None = None
        self._tried: float | None = None
        self._lock = threading.Lock()

    def cached(self, kid: str | None) -> tuple[Any, str | None] | None:
        """The key and its algorithm, if the cache has it and is not too old."""
        if self._fetched is None or self._clock() - self._fetched >= KEY_LIFETIME_S:
            return None
        if kid is None:  # a token without a key ID can only mean the one key
            return next(iter(self._keys.values())) if len(self._keys) == 1 else None
        return self._keys.get(kid)

    def load(self, kid: str | None) -> tuple[Any, str | None]:
        """Blocking. Asks the provider, but not again within `RETRY_S`."""
        with self._lock:
            key = self.cached(kid)
            if key is None and (self._tried is None or self._clock() - self._tried >= RETRY_S):
                self._tried = self._clock()
                self._refresh()
                key = self.cached(kid)
        if key is None:
            raise Rejected("no key for this token")
        return key

    def _refresh(self) -> None:
        discovery = self._fetch(f"{self._issuer.rstrip('/')}/.well-known/openid-configuration")
        if not isinstance(discovery, dict) or discovery.get("issuer") != self._issuer:
            raise Rejected("the discovery document names another issuer")
        url = discovery.get("jwks_uri")
        if not isinstance(url, str) or not url.startswith("https://"):
            raise Rejected("jwks_uri is not an https URL")
        jwks = self._fetch(url)
        keys = {}
        for data in jwks["keys"]:  # type: ignore[index]
            if not isinstance(data, dict) or data.get("kty") not in KEY_TYPES:
                continue
            if data.get("use", "sig") != "sig":
                continue
            try:
                key = jwt.PyJWK.from_dict(data).key
            except (jwt.PyJWTError, ValueError, TypeError, KeyError):
                continue  # a key of a kind that PyJWT does not read
            keys[data.get("kid")] = (key, data.get("alg"))
        self._keys, self._fetched = keys, self._clock()


class OidcVerifier:
    def __init__(self, config: Oidc, fetch: Fetch = fetch_json, clock: Callable[[], float] = time.monotonic):
        self._config = config
        self.keys = Keys(config.issuer, fetch, clock)
        self._limiter: anyio.CapacityLimiter | None = None

    async def verify(self, token: str) -> bool:
        """True if the token opens the MCP server. Each failure is False."""
        try:
            header = jwt.get_unverified_header(token)
            algorithm, kid = header.get("alg"), header.get("kid")
            if algorithm not in ALGORITHMS:
                raise Rejected("the algorithm is not allowed")
            if kid is not None and not isinstance(kid, str):
                raise Rejected("the key ID is not a text")
            key = self.keys.cached(kid)
            if key is None:
                # Its own limit: requests to a slow provider must not use the threads of /ingest.
                self._limiter = self._limiter or anyio.CapacityLimiter(2)
                key = await anyio.to_thread.run_sync(self.keys.load, kid, limiter=self._limiter)
            public_key, key_algorithm = key
            if key_algorithm not in (None, algorithm):
                raise Rejected("the key is for another algorithm")
            claims = jwt.decode(
                token,
                public_key,
                algorithms=[algorithm],
                issuer=self._config.issuer,
                audience=self._config.audience,
                leeway=CLOCK_LEEWAY_S,
                options={"require": ["exp", "iss", "aud", "sub"]},
            )
            subject = claims["sub"]
        except Rejected as error:
            log.warning("token rejected: %s", error)
            return False
        except Exception as error:  # noqa: BLE001 - every failure is a 401, never a 500
            log.warning("token rejected: %s", type(error).__name__)
            return False
        if not isinstance(subject, str) or subject not in self._config.subjects:
            tail = f" (...{subject[-4:]})" if isinstance(subject, str) and len(subject) > 4 else ""
            log.warning("token rejected: this user is not allowed%s", tail)
            return False
        return True
