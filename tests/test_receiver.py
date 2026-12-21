"""Tests for the rules in docs/format.md and the replies in the receiver design (issue #2)."""

import asyncio
import json
import logging
import socket
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx2 as httpx
import pytest
from conftest import AUTH, EXAMPLE, TOKEN, make_batch, make_sample, rows, settle
from fastapi.testclient import TestClient


def post(client, body, headers=AUTH):
    """Sends a batch. After a `200`, it waits until the worker has processed the batch."""
    content = body if isinstance(body, bytes) else json.dumps(body).encode()
    response = client.post("/ingest", content=content, headers=headers)
    if response.status_code == 200:
        settle(client.app.state.settings)
    return response


def sample_ids(settings) -> set[str]:
    return {row[0] for row in rows(settings, "samples")}


# --- Done when: the example twice gives the same content as once -----------------------------


def test_example_is_saved(client, settings):
    response = post(client, EXAMPLE)
    assert response.status_code == 200
    assert len(rows(settings, "samples")) == len(EXAMPLE["samples"])
    assert rows(settings, "rejected_samples") == []


def test_raw_sample_is_unchanged_with_unknown_fields(client, settings, batch):
    batch["samples"][0]["new_field"] = {"nested": [1, 2.5, "ü"]}
    batch["samples"].append(make_sample(type="step_count", value=10, unit="count", extra=True))
    assert post(client, batch).status_code == 200
    saved = {row[0]: json.loads(row[4]) for row in rows(settings, "samples")}
    for sample in batch["samples"]:
        assert saved[sample["id"]] == sample


def test_example_twice_equals_once(app, client, settings):
    ticks = iter(f"2030-02-01T00:00:{n:02d}.000Z" for n in range(60))
    app.state.store._clock = lambda: next(ticks)
    batch = EXAMPLE | {"samples": EXAMPLE["samples"] + [make_sample(end="2020-01-01T00:00:00.000Z")]}
    post(client, batch)
    once = (rows(settings, "samples"), rows(settings, "rejected_samples"))
    assert once[1], "the test needs an unusable sample"
    post(client, batch)
    assert (rows(settings, "samples"), rows(settings, "rejected_samples")) == once


def test_changed_sample_replaces_saved_sample(client, settings):
    sample = make_sample()
    post(client, make_batch([sample]))
    post(client, make_batch([sample | {"value": 71.0}]))
    (row,) = rows(settings, "samples")
    assert json.loads(row[4])["value"] == 71.0


# --- Rules for a receiver --------------------------------------------------------------------


def test_batch_id_is_not_used_to_find_duplicate_samples(client, settings):
    first, second = make_sample(), make_sample()
    post(client, make_batch([first]))
    post(client, make_batch([first, second]))  # other batch_id, same sample
    assert sample_ids(settings) == {first["id"], second["id"]}


def test_last_sample_with_the_same_id_applies(client, settings):
    sample = make_sample()
    post(client, make_batch([sample, sample | {"value": 1.0}, sample | {"value": 2.0}]))
    (row,) = rows(settings, "samples")
    assert json.loads(row[4])["value"] == 2.0


def test_deleted_is_processed_after_samples(client, settings):
    sample = make_sample()
    post(client, make_batch([sample], [{"id": sample["id"], "type": "body_mass"}]))
    assert rows(settings, "samples") == []


def test_deletion_removes_saved_sample_and_ignores_unknown_id(client, settings):
    keep, drop = make_sample(), make_sample()
    post(client, make_batch([keep, drop]))
    deleted = [{"id": drop["id"], "type": "body_mass"}, {"id": make_sample()["id"], "type": "body_mass"}]
    assert post(client, make_batch(deleted=deleted)).status_code == 200
    assert sample_ids(settings) == {keep["id"]}


def test_deletion_removes_rejected_sample(client, settings):
    bad = make_sample(end="2020-01-01T00:00:00.000Z")
    post(client, make_batch([bad]))
    assert len(rows(settings, "rejected_samples")) == 1
    post(client, make_batch(deleted=[{"id": bad["id"], "type": "body_mass"}]))
    assert rows(settings, "rejected_samples") == []


def test_valid_resend_removes_the_rejected_entry(client, settings):
    bad = make_sample(end="2020-01-01T00:00:00.000Z")
    post(client, make_batch([bad]))
    post(client, make_batch([bad | {"end": "2030-01-15T06:00:00.000Z"}]))
    assert rows(settings, "rejected_samples") == []
    assert sample_ids(settings) == {bad["id"]}


def test_unknown_fields_in_the_batch_are_ignored(client):
    assert post(client, EXAMPLE | {"new_field": [1]}).status_code == 200


def test_batch_fields_that_the_receiver_does_not_need_can_be_missing(client):
    batch = {k: v for k, v in EXAMPLE.items() if k not in ("sent_at", "time_zone", "readable_since")}
    batch["sender"] = {"installation_id": EXAMPLE["sender"]["installation_id"]}
    assert post(client, batch).status_code == 200


@pytest.mark.parametrize(
    "change",
    [
        {"batch_id": None},
        {"batch_id": 5},
        {"batch_id": "not-a-uuid"},
        {"batch_id": EXAMPLE["batch_id"].upper()},
        {"batch_id": EXAMPLE["batch_id"] + "\n"},
        {"run_id": None},
        {"run_id": "x"},
        {"sender": None},
        {"sender": {}},
        {"sender": {"installation_id": 5}},
        {"sender": {"installation_id": "ABC"}},
    ],
)
def test_missing_or_invalid_ids_give_400_and_store_nothing(client, settings, change):
    assert post(client, EXAMPLE | change).status_code == 400
    assert rows(settings, "batches") == []


@pytest.mark.parametrize("name", ["batch_id", "run_id", "sender"])
def test_absent_ids_give_400(client, settings, name):
    response = post(client, {k: v for k, v in EXAMPLE.items() if k != name})
    assert response.status_code == 400
    assert "UUID" in response.json()["error"]
    assert rows(settings, "batches") == []


# --- Done when: one unusable sample does not stop the others ----------------------------------


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"end": "2020-01-01T00:00:00.000Z"}, "end_before_start"),
        ({"start": "2030-02-30T00:00:00.000Z", "end": "2030-02-30T00:00:00.000Z"}, "date"),
        ({"start": "2030-01-01T24:00:00.000Z"}, "date"),
        ({"unit": "lb"}, "schema:const:unit"),
        ({"value": "heavy"}, "schema:type:value"),
        ({"start": "yesterday"}, "schema:pattern:start"),
        ({"value": 1e999}, "not_storable"),
    ],
)
def test_unusable_sample_does_not_stop_the_others(client, settings, change, reason):
    good_before, bad, good_after = make_sample(), make_sample(**change), make_sample()
    # 1e999 is valid JSON that Python reads as infinity, so send the text.
    text = json.dumps(make_batch([good_before, bad, good_after])).replace("Infinity", "1e999")
    assert post(client, text.encode()).status_code == 200
    assert sample_ids(settings) == {good_before["id"], good_after["id"]}
    ((key, sample_id, saved_reason, raw, _),) = rows(settings, "rejected_samples")
    assert (key, sample_id, saved_reason) == (bad["id"], bad["id"], reason)
    json.loads(raw)


@pytest.mark.parametrize(
    "entry",
    [
        None,
        5,
        "text",
        [],
        [[]],
        {},
        {"id": None},
        {"id": 5},
        {"id": "ABC"},
        {"id": "x" * 10_000},
        {"id": {"a": 1}},
    ],
)
def test_entry_without_usable_id_is_rejected_not_500(client, settings, entry):
    good = make_sample()
    assert post(client, make_batch([entry, good])).status_code == 200
    assert sample_ids(settings) == {good["id"]}
    ((key, sample_id, reason, raw, _),) = rows(settings, "rejected_samples")
    assert key.startswith("raw:") and sample_id is None
    assert reason in ("not_an_object", "no_id")
    json.loads(raw)
    post(client, make_batch([entry, good]))
    assert len(rows(settings, "rejected_samples")) == 1  # the same entry is not saved twice


def test_entry_that_is_not_an_object_is_logged_without_its_content(client, caplog):
    caplog.set_level(logging.INFO)
    post(client, make_batch(["secret-text"]))
    assert "secret-text" not in caplog.text
    assert "not_an_object" in caplog.text


def test_malformed_deletions_are_skipped_and_logged(client, settings, caplog):
    keep, drop = make_sample(), make_sample()
    post(client, make_batch([keep, drop]))
    caplog.set_level(logging.WARNING)
    deleted = [None, 5, "x", {}, {"id": 5, "type": "body_mass"}, {"id": "nope", "type": "x"},
               {"id": keep["id"]}, {"id": drop["id"], "type": "body_mass"}]  # fmt: skip
    assert post(client, make_batch(deleted=deleted)).status_code == 200
    assert sample_ids(settings) == {keep["id"]}  # {"id": keep} has no type: skipped
    assert caplog.text.count("skipped malformed deletion") == 7


def test_later_unusable_sample_does_not_remove_the_saved_one(client, settings):
    sample = make_sample()
    post(client, make_batch([sample]))
    post(client, make_batch([sample | {"end": "2020-01-01T00:00:00.000Z"}]))
    assert sample_ids(settings) == {sample["id"]}
    assert len(rows(settings, "rejected_samples")) == 1


# --- Replies ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"{",
        b"not json",
        b"\xff\xfe\x00",
        b'{"a": NaN}',
        b'{"a": Infinity}',
        b'{"a": -Infinity}',
        b"[" * 100_000,
        b'{"a":' * 5_000,
        b"1" * 5_000,
        json.dumps(EXAMPLE).encode("utf-16"),
    ],
)
def test_unreadable_json_gives_400(client, body):
    response = post(client, body)
    assert response.status_code == 400
    assert set(response.json()) == {"error"}


@pytest.mark.parametrize(
    "batch",
    [
        [],
        None,
        5,
        "text",
        {},
        EXAMPLE | {"format": "other"},
        {k: v for k, v in EXAMPLE.items() if k != "format"},
        EXAMPLE | {"version": 2},
        EXAMPLE | {"version": 1.5},
        EXAMPLE | {"version": True},
        EXAMPLE | {"version": "1"},
        {k: v for k, v in EXAMPLE.items() if k != "version"},
        EXAMPLE | {"samples": {}},
        EXAMPLE | {"samples": None},
        EXAMPLE | {"deleted": "x"},
        {k: v for k, v in EXAMPLE.items() if k != "samples"},
        {k: v for k, v in EXAMPLE.items() if k != "deleted"},
    ],
)
def test_wrong_batch_gives_400_and_saves_nothing(client, settings, batch):
    assert post(client, batch).status_code == 400
    assert rows(settings, "samples") == []


@pytest.mark.parametrize("field", ["samples", "deleted"])
def test_more_than_1000_entries_gives_413(client, settings, field):
    entry = {"samples": make_sample(), "deleted": {"id": make_sample()["id"], "type": "x"}}[field]
    assert post(client, make_batch(**{field: [entry] * 1001})).status_code == 413
    assert rows(settings, "samples") == []
    assert post(client, make_batch(**{field: [entry] * 1000})).status_code == 200


def test_deep_nesting_inside_a_sample_gives_200_or_400_never_500(client):
    deep = "[" * 990 + "]" * 990
    text = json.dumps(make_batch([make_sample()])).replace('"unit": "kg"', f'"unit": "kg", "x": {deep}')
    assert post(client, text.encode()).status_code in (200, 400)


def test_huge_integer_gives_400_or_rejected_sample(client):
    text = json.dumps(make_batch([make_sample()])).replace('"value": 70.5', f'"value": {"9" * 5000}')
    assert post(client, text.encode()).status_code in (200, 400)
    text = json.dumps(make_batch([make_sample()])).replace('"value": 70.5', f'"value": {"9" * 400}')
    assert post(client, text.encode()).status_code == 200


def test_lone_surrogate_in_a_sample_is_stored(client, settings):
    sample = make_sample(source={"name": "\\ud800", "bundle_id": "x"})
    text = json.dumps(make_batch([sample])).replace("\\\\ud800", "\\ud800")
    assert post(client, text.encode()).status_code == 200
    assert len(rows(settings, "samples")) == 1


def test_replies_have_the_error_body(client):
    response = post(client, b"{")
    assert response.headers["content-type"].startswith("application/json")
    assert response.json() == {"error": "The body is not valid JSON in UTF-8."}


# --- Auth -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": ""},
        {"Authorization": "Bearer"},
        {"Authorization": "Bearer "},
        {"Authorization": f"Bearer {TOKEN[:-1]}"},
        {"Authorization": f"Bearer {TOKEN}x"},
        {"Authorization": f"Bearer {'u' * 32}"},
        {"Authorization": f"Basic {TOKEN}"},
        {"Authorization": TOKEN},
        {"Authorization": f"Bearer {TOKEN} extra"},
    ],
)
def test_wrong_token_gives_401(client, settings, headers):
    response = post(client, EXAMPLE, headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert rows(settings, "samples") == []


def test_non_ascii_token_gives_401_not_500(client):
    response = client.post("/ingest", content=b"{}", headers={"Authorization": "Bearer ü".encode("latin-1")})
    assert response.status_code == 401


def test_scheme_is_case_insensitive(client):
    assert post(client, EXAMPLE, {"Authorization": f"bearer {TOKEN}"}).status_code == 200


def run_asgi(app, headers: list[tuple[bytes, bytes]], chunks: list[bytes], then: str = "disconnect"):
    """Calls the app directly. Returns the status and the number of times it asked for the body.

    The reply headers are in `run_asgi.headers`. After the last chunk, `then` decides: the client
    disconnects, or it sends nothing more and the app waits ("hang"). With "end", the body ends.
    """
    asked, sent = [], []
    queue = list(chunks)

    async def receive():
        asked.append(1)
        if queue:
            more = bool(queue[1:]) or then != "end"
            return {"type": "http.request", "body": queue.pop(0), "more_body": more}
        if then == "hang":
            await asyncio.Event().wait()
        return {"type": "http.disconnect"}

    async def send(message):
        sent.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "path": "/ingest",
        "raw_path": b"/ingest",
        "query_string": b"",
        "headers": headers,
        "client": ("127.0.0.1", 1),
        "server": ("127.0.0.1", 80),
        "scheme": "http",
    }
    asyncio.run(asyncio.wait_for(app(scope, receive, send), 5))  # a hanging app fails the test
    start = next(m for m in sent if m["type"] == "http.response.start")
    run_asgi.headers = {k.decode(): v.decode() for k, v in start["headers"]}
    return start["status"], len(asked)


def test_token_is_checked_before_the_body_is_read(app):
    status, asked = run_asgi(app, [(b"authorization", b"Bearer wrong")], [b"{}"])
    assert (status, asked) == (401, 0)


def test_too_large_content_length_is_refused_before_the_body_is_read(app):
    headers = [(b"authorization", f"Bearer {TOKEN}".encode()), (b"content-length", b"999999999")]
    status, asked = run_asgi(app, headers, [b"{}"])
    assert (status, asked) == (413, 0)


# --- Body limit -------------------------------------------------------------------------------


def test_body_over_the_limit_gives_413_with_content_length(client, settings):
    response = post(client, b" " * (settings.max_body_bytes + 1))
    assert response.status_code == 413
    assert "1 MB" in response.json()["error"]


def test_body_over_the_limit_gives_413_without_content_length(live_server, settings):
    def chunks():
        for _ in range(settings.max_body_bytes // 4096 + 2):
            yield b" " * 4096

    request = httpx.Request("POST", live_server + "/ingest", headers=AUTH, content=chunks())
    assert "content-length" not in request.headers
    assert request.headers["transfer-encoding"] == "chunked"
    with httpx.Client() as http:
        response = http.send(request)
    assert response.status_code == 413


def test_body_at_the_limit_is_read(client, settings):
    body = b" " * (settings.max_body_bytes - 2) + b"{}"
    assert post(client, body).status_code == 400  # read completely, but not a batch


# --- Language ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("header", "start"),
    [
        (None, "The body"),
        ("en", "The body"),
        ("de", "Der Body"),
        ("de-DE,de;q=0.9,en;q=0.8", "Der Body"),
        ("en;q=0.5, de;q=0.9", "Der Body"),
        ("fr, de;q=0.1", "Der Body"),
        ("fr", "The body"),
        ("de;q=0", "The body"),
        ("de;q=abc, en", "The body"),
        ("*", "The body"),
        (b"\xff, ;;;", "The body"),
    ],
)
def test_language_comes_from_accept_language(client, header, start):
    headers = AUTH | ({"Accept-Language": header} if header is not None else {})
    assert post(client, b"{", headers).json()["error"].startswith(start)


def test_texts_with_placeholders_in_german(client):
    response = post(client, make_batch(samples=[0] * 1001), AUTH | {"Accept-Language": "de"})
    assert response.json()["error"] == "Das Feld „samples“ hat mehr als 1000 Einträge."


def test_unknown_path_and_method_have_the_error_body(client):
    assert client.get("/nothing").json() == {"error": "There is nothing at this URL."}
    response = client.put("/ingest", headers={"Accept-Language": "de"})
    assert response.status_code == 405
    assert response.json() == {"error": "Diese URL nimmt diese HTTP-Methode nicht an."}


# --- Health -----------------------------------------------------------------------------------


def test_health_needs_no_token_and_shows_no_data(client):
    response = client.get("/health")
    assert (response.status_code, response.json()) == (200, {"status": "ok"})


class FailingDb:
    """Wraps the connection of the store and fails for a statement, like a damaged disk."""

    def __init__(self, db, prefix: str, error: Exception):
        self._db, self._prefix, self._error = db, prefix, error

    def __getattr__(self, name):
        return getattr(self._db, name)

    def execute(self, sql, *args):
        if sql.lstrip().startswith(self._prefix):
            raise self._error
        return self._db.execute(sql, *args)


def test_health_gives_503_if_the_database_fails(app, client):
    app.state.store._read = FailingDb(
        app.state.store._read, "SELECT", sqlite3.OperationalError("disk I/O error")
    )
    response = client.get("/health")
    assert response.status_code == 503
    assert response.headers["retry-after"] == "60"


@pytest.mark.parametrize("path", ["/health", "/ingest"])
def test_other_database_errors_give_500_with_the_place_in_the_log(app, caplog, path):
    error = sqlite3.DatabaseError("database disk image is malformed secret-value")
    app.state.store._db = FailingDb(app.state.store._db, "", error)
    app.state.store._read = FailingDb(app.state.store._read, "", error)
    caplog.set_level(logging.INFO)
    with TestClient(app) as client:
        if path == "/health":
            response = client.get(path)
        else:
            response = post(client, EXAMPLE)
    assert response.status_code == 500
    assert "unexpected DatabaseError at" in caplog.text and "secret-value" not in caplog.text


# --- Done when: a failed write leaves nothing and gives 503 -----------------------------------


def test_full_disk_gives_503_and_saves_nothing(app, client, settings):
    db = app.state.store._db
    pages = db.execute("PRAGMA page_count").fetchone()[0]
    db.execute(f"PRAGMA max_page_count = {pages + 3}")
    samples = [make_sample(source={"name": "x" * 2000, "bundle_id": "x"}) for _ in range(50)]
    assert post(client, make_batch(samples)).status_code == 503
    assert rows(settings, "samples") == []
    db.execute("PRAGMA max_page_count = 1000000")
    assert post(client, make_batch(samples)).status_code == 200


def test_unexpected_error_gives_500_and_logs_no_message(app, client, caplog, monkeypatch):
    def broken(*args):
        raise KeyError("secret-value")

    monkeypatch.setattr(app.state.store, "enqueue", broken)
    caplog.set_level(logging.INFO)
    response = client.post("/ingest", content=json.dumps(EXAMPLE), headers=AUTH)
    assert response.status_code == 500
    assert response.json() == {"error": "The receiver has an internal error."}
    assert "KeyError" in caplog.text and "secret-value" not in caplog.text


# --- Logs -------------------------------------------------------------------------------------


def test_logs_have_ids_and_counts_but_no_values_and_no_token(client, caplog):
    caplog.set_level(logging.DEBUG)
    bad = make_sample(
        value=123.456789, end="2020-01-01T00:00:00.000Z", source={"name": "Marker Name", "bundle_id": "m"}
    )
    post(client, make_batch([make_sample(value=987.654321), bad]))
    post(client, EXAMPLE, {"Authorization": "Bearer wrong-token-text"})
    text = caplog.text
    assert bad["id"] in text and "end_before_start" in text and "samples=1 unusable=1" in text
    for secret in ("987.654321", "123.456789", "Marker Name", TOKEN, "wrong-token-text"):
        assert secret not in text


# --- Parallel requests ------------------------------------------------------------------------


def test_parallel_batches_lose_nothing(live_server, settings):
    shared = [make_sample() for _ in range(30)]
    batches = [
        make_batch(
            [make_sample() for _ in range(40)] + shared, [{"id": shared[0]["id"], "type": "x"}] * (n % 2)
        )
        for n in range(24)
    ]

    def send(batch):
        return httpx.post(live_server + "/ingest", json=batch, headers=AUTH, timeout=30).status_code

    with ThreadPoolExecutor(12) as pool:
        statuses = list(pool.map(send, batches))
    assert statuses == [200] * 24
    settle(settings)
    expected = {s["id"] for b in batches for s in b["samples"]}
    deleted = shared[0]["id"]
    saved = sample_ids(settings)
    assert expected - {deleted} <= saved
    assert len(saved) in (len(expected), len(expected) - 1)  # the last batch decides about the deleted id
    db = sqlite3.connect(settings.db_path)
    assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    db.close()


# --- Time limit, one batch at a time, closing connections --------------------------------------

AUTH_HEADER = (b"authorization", f"Bearer {TOKEN}".encode())


@pytest.mark.body_timeout(0.2)
def test_slow_body_gives_408_with_connection_close(app):
    started = time.monotonic()
    status, _ = run_asgi(app, [AUTH_HEADER, (b"content-length", b"1000000")], [b"0123456789"], "hang")
    assert status == 408
    assert run_asgi.headers["connection"] == "close"
    assert time.monotonic() - started < 1


def raw_request(url: str, body: bytes, first: int | None = None, pause: float | None = 0, language: str = ""):
    """Sends a request over a socket. `first` bytes go out, then the rest after `pause` seconds."""
    host, port = url.removeprefix("http://").split(":")
    head = f"POST /ingest HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer {TOKEN}\r\n{language}"
    head += f"Content-Length: {len(body)}\r\n\r\n"
    with socket.create_connection((host, int(port)), timeout=5) as sock:
        sock.sendall(head.encode() + body[:first])
        if first is not None and pause is not None:  # pause None: never send the rest
            time.sleep(pause)
            sock.sendall(body[first:])
        reply = b""
        while chunk := sock.recv(65536):
            reply += chunk
            if reply.endswith((b"}", b"}\n")):
                break
    headers, _, content = reply.partition(b"\r\n\r\n")
    return int(headers.split()[1]), headers.lower(), content


@pytest.mark.body_timeout(0.3)
def test_slow_body_gives_408_on_a_real_connection_in_german(live_server):
    started = time.monotonic()
    body = json.dumps(EXAMPLE).encode()
    status, headers, content = raw_request(
        live_server, body + b" " * 1000, 10, None, "Accept-Language: de\r\n"
    )
    assert status == 408 and b"connection: close" in headers
    assert "rechtzeitig" in json.loads(content)["error"]
    assert time.monotonic() - started < 1.5  # the receiver answered after 0.3 s


def test_client_that_disconnects_during_the_body_gives_no_500_and_no_traceback(app, caplog):
    caplog.set_level(logging.DEBUG)
    status, _ = run_asgi(app, [AUTH_HEADER, (b"content-length", b"1000")], [b'{"for'], "disconnect")
    assert status < 500
    assert "Traceback" not in caplog.text
    assert [r for r in caplog.records if r.levelno >= logging.ERROR] == []
    assert "disconnected" in caplog.text


@pytest.mark.body_timeout(0.5)
def test_one_batch_at_a_time_and_waiting_does_not_count_for_the_time_limit(live_server, settings):
    body = json.dumps(EXAMPLE).encode()
    holders = [
        threading.Thread(target=raw_request, args=(live_server, body, 1, 0.4)) for _ in range(2)
    ]  # each holds the gate for 0.4 s, the limit is 0.5 s
    started = time.monotonic()
    for holder in holders:
        holder.start()
        time.sleep(0.1)
    health = httpx.get(live_server + "/health", timeout=2)
    assert health.status_code == 200 and time.monotonic() - started < 0.4  # /health does not wait
    status, _, _ = raw_request(live_server, body)  # waits for both, about 0.7 s, more than the limit
    waited = time.monotonic() - started
    for holder in holders:
        holder.join()
    assert status == 200 and waited > 0.5
    assert len(rows(settings, "samples")) == len(EXAMPLE["samples"])


def test_slash_at_the_end_is_a_404_with_the_error_body_not_a_redirect(client):
    response = client.post("/ingest/", content=b"{}", headers=AUTH, follow_redirects=False)
    assert response.status_code == 404
    assert response.json() == {"error": "There is nothing at this URL."}


def test_401_and_413_close_the_connection(app):
    status, _ = run_asgi(app, [(b"authorization", b"Bearer wrong")], [b"{}"])
    assert status == 401 and run_asgi.headers["connection"] == "close"
    headers = [AUTH_HEADER, (b"content-length", b"999999999")]
    status, _ = run_asgi(app, headers, [b"{}"])
    assert status == 413 and run_asgi.headers["connection"] == "close"


def test_log_lines_for_single_entries_are_limited_to_20(client, caplog):
    caplog.set_level(logging.WARNING)
    post(client, make_batch([5] * 50, [None] * 30))
    singles = [r for r in caplog.records if "unusable sample" in r.message or "malformed" in r.message]
    assert len(singles) == 20
    assert "not logged one by one" in caplog.text
