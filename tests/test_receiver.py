"""Tests for the rules in docs/format.md and the replies in the receiver design (issue #2)."""

import asyncio
import json
import logging
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import httpx2 as httpx
import pytest
from conftest import AUTH, EXAMPLE, TOKEN, make_batch, make_sample, rows


def post(client, body, headers=AUTH):
    content = body if isinstance(body, bytes) else json.dumps(body).encode()
    return client.post("/ingest", content=content, headers=headers)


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


def test_batch_id_is_not_used_for_duplicates(client, settings):
    first, second = make_sample(), make_sample()
    post(client, make_batch([first]))
    post(client, make_batch([second]))  # same batch_id, other samples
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


def test_missing_batch_fields_other_than_the_four_do_not_give_400(client):
    batch = {k: v for k, v in EXAMPLE.items() if k not in ("batch_id", "sender", "sent_at")}
    assert post(client, batch).status_code == 200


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


def run_asgi(app, headers: list[tuple[bytes, bytes]], chunks: list[bytes]):
    """Calls the app directly. Returns the status and the number of times it asked for the body."""
    asked, sent = [], []
    queue = list(chunks)

    async def receive():
        asked.append(1)
        if queue:
            return {"type": "http.request", "body": queue.pop(0), "more_body": bool(queue)}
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
    asyncio.run(app(scope, receive, send))
    status = next(m["status"] for m in sent if m["type"] == "http.response.start")
    return status, len(asked)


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
    response = client.get("/ingest", headers={"Accept-Language": "de"})
    assert response.status_code == 405
    assert response.json() == {"error": "Diese URL nimmt diese HTTP-Methode nicht an."}


# --- Health -----------------------------------------------------------------------------------


def test_health_needs_no_token_and_shows_no_data(client):
    response = client.get("/health")
    assert (response.status_code, response.json()) == (200, {"status": "ok"})


def test_health_gives_503_without_database(app, client):
    app.state.store._db.close()
    assert client.get("/health").status_code == 503


# --- Done when: a failed write leaves nothing and gives 503 -----------------------------------


def test_failed_write_leaves_no_part_of_the_batch_and_gives_503(client, settings):
    old = make_sample()
    post(client, make_batch([old]))
    db = sqlite3.connect(settings.db_path)
    db.execute("CREATE TRIGGER fail BEFORE DELETE ON samples BEGIN SELECT RAISE(ABORT, 'fail'); END")
    db.commit()
    db.close()
    new = make_sample()
    response = post(client, make_batch([new], [{"id": old["id"], "type": "body_mass"}]))
    assert response.status_code == 503
    assert "Try again later" in response.json()["error"]
    assert sample_ids(settings) == {old["id"]}  # the new sample is not there
    # The connection works after the rollback.
    db = sqlite3.connect(settings.db_path)
    db.execute("DROP TRIGGER fail")
    db.commit()
    db.close()
    assert post(client, make_batch([new])).status_code == 200
    assert sample_ids(settings) == {old["id"], new["id"]}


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
    def broken(plan):
        raise KeyError("secret-value")

    monkeypatch.setattr(app.state.store, "save", broken)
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
    expected = {s["id"] for b in batches for s in b["samples"]}
    deleted = shared[0]["id"]
    saved = sample_ids(settings)
    assert expected - {deleted} <= saved
    assert len(saved) in (len(expected), len(expected) - 1)  # the last batch decides about the deleted id
    db = sqlite3.connect(settings.db_path)
    assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    db.close()
