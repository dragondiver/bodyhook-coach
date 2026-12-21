"""Rules 1, 3, 9, 10 and 11 of docs/format.md: store first, process later, report the status."""

import json
import sqlite3
import threading
import uuid
from dataclasses import replace

import pytest
from conftest import AUTH, EXAMPLE, ROOT, make_batch, make_sample, rows, settle
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from bodyhook_coach.app import create_app

STATUS_SCHEMA = json.loads((ROOT / "schema/bodyhook-status-v1.schema.json").read_text())
INSTALLATION = EXAMPLE["sender"]["installation_id"]
RUN = EXAMPLE["run_id"]


def new_id() -> str:
    return str(uuid.uuid4())


def batch_for(run=RUN, installation=INSTALLATION, samples=(), deleted=(), batch_id=None) -> dict:
    return make_batch(
        samples,
        deleted,
        run_id=run,
        sender=EXAMPLE["sender"] | {"installation_id": installation},
        **({"batch_id": batch_id} if batch_id else {}),
    )


def send(client, batch):
    return client.post("/ingest", content=json.dumps(batch).encode(), headers=AUTH)


def status(client, installation=INSTALLATION, run=None, headers=AUTH):
    query = {"installation_id": installation} | ({"run_id": run} if run else {})
    return client.get("/ingest", params=query, headers=headers)


@pytest.fixture
def idle_settings(settings):
    """Settings for an app whose worker does not start. The test starts it."""
    return replace(settings, start_worker=False)


@pytest.fixture
def idle_client(idle_settings):
    with TestClient(create_app(idle_settings)) as client:
        yield client


def bad(**changes) -> dict:
    return make_sample(end="2020-01-01T00:00:00.000Z", **changes)


# --- Store first (rule 1) ---------------------------------------------------------------------


def test_post_stores_the_raw_batch_and_replies_before_any_processing(idle_client, idle_settings):
    batch = batch_for(samples=[make_sample(), bad()])
    response = send(idle_client, batch)
    assert response.status_code == 200
    assert rows(idle_settings, "samples") == [] and rows(idle_settings, "rejected_samples") == []
    ((_, _, batch_id, run_id, _, size, body, state, *_),) = rows(idle_settings, "batches")
    assert (batch_id, run_id, state) == (batch["batch_id"], RUN, 0)
    assert json.loads(body) == batch and size == len(body)
    reply = status(idle_client).json()
    assert (reply["batches_stored"], reply["batches_processed"], reply["batches_pending"]) == (1, 0, 1)
    assert reply["samples_saved"] == 0 and reply["last_processed_at"] is None


def test_the_worker_processes_and_deletes_the_raw_batch_but_keeps_the_counts(idle_client, idle_settings):
    batch = batch_for(samples=[make_sample(), make_sample(), bad()], deleted=[{"id": new_id(), "type": "x"}])
    send(idle_client, batch)
    idle_client.app.state.worker.start()
    settle(idle_settings)
    ((_, _, batch_id, _, _, _, body, state, _, _, _, processed_at, saved, deleted),) = rows(
        idle_settings, "batches"
    )
    assert (batch_id, body, state, saved, deleted) == (batch["batch_id"], None, 1, 2, 1)
    assert processed_at.endswith("Z")
    reply = status(idle_client).json()
    assert reply["samples_unusable"] == {"end_before_start": 1}
    assert (reply["batches_processed"], reply["batches_pending"]) == (1, 0)
    assert reply["last_processed_at"] == processed_at


def test_stored_batches_are_processed_after_a_restart(idle_settings):
    batches = [batch_for(samples=[make_sample()]) for _ in range(3)]
    with TestClient(create_app(idle_settings)) as first:
        assert [send(first, b).status_code for b in batches] == [200] * 3
    assert rows(idle_settings, "samples") == []  # stopped before it processed anything
    with TestClient(create_app(replace(idle_settings, start_worker=True))) as second:
        settle(idle_settings)
        reply = status(second).json()
    assert (reply["batches_stored"], reply["batches_processed"], reply["samples_saved"]) == (3, 3, 3)
    assert len(rows(idle_settings, "samples")) == 3


def test_a_restart_keeps_the_counts_of_a_run(settings):
    with TestClient(create_app(settings)) as first:
        send(first, batch_for(samples=[make_sample(), bad()]))
        settle(settings)
        before = status(first, run=RUN).json()
    with TestClient(create_app(settings)) as second:
        assert status(second, run=RUN).json() == before


# --- Order (rule 9) ---------------------------------------------------------------------------


def test_a_deletion_in_a_later_batch_comes_after_the_sample(idle_client, idle_settings):
    kept, dropped = make_sample(), make_sample()
    send(idle_client, batch_for(samples=[kept, dropped]))
    send(idle_client, batch_for(deleted=[{"id": dropped["id"], "type": "body_mass"}]))
    idle_client.app.state.worker.start()
    settle(idle_settings)
    assert {row[0] for row in rows(idle_settings, "samples")} == {kept["id"]}


def test_the_order_of_arrival_decides_not_the_run_or_the_batch_id(idle_client, idle_settings):
    again = make_sample()
    other_run = new_id()
    # The deletion arrives first, then the sample, from an older run.
    send(idle_client, batch_for(run=RUN, deleted=[{"id": again["id"], "type": "body_mass"}]))
    send(idle_client, batch_for(run=other_run, samples=[again]))
    idle_client.app.state.worker.start()
    settle(idle_settings)
    assert {row[0] for row in rows(idle_settings, "samples")} == {again["id"]}


def test_the_worker_processes_one_batch_at_a_time_in_order(idle_client, idle_settings, monkeypatch):
    seen = []
    worker = idle_client.app.state.worker
    real = worker._store.save
    monkeypatch.setattr(worker._store, "save", lambda plan, seq=None: (seen.append(seq), real(plan, seq)))
    for _ in range(5):
        send(idle_client, batch_for(samples=[make_sample()]))
    worker.start()
    settle(idle_settings)
    assert seen == sorted(seen) and len(seen) == 5


# --- batch_id (rule 3) ------------------------------------------------------------------------


def test_the_same_batch_again_is_not_stored_twice_and_keeps_its_run(idle_client, idle_settings):
    batch = batch_for(samples=[make_sample()])
    other_run = new_id()
    assert send(idle_client, batch).status_code == 200
    assert send(idle_client, batch).status_code == 200
    copy = batch | {"run_id": other_run, "samples": [make_sample()]}  # from another run, other samples
    assert send(idle_client, copy).status_code == 200
    assert len(rows(idle_settings, "batches")) == 1
    assert status(idle_client, run=RUN).json()["batches_stored"] == 1
    assert status(idle_client, run=other_run).json()["batches_stored"] == 0
    idle_client.app.state.worker.start()
    settle(idle_settings)
    assert {row[0] for row in rows(idle_settings, "samples")} == {s["id"] for s in batch["samples"]}


def test_a_copy_after_processing_is_still_recognized(client, settings):
    batch = batch_for(samples=[make_sample()])
    send(client, batch)
    settle(settings)
    assert send(client, batch | {"samples": [make_sample()]}).status_code == 200
    settle(settings)
    assert len(rows(settings, "samples")) == 1
    assert status(client, run=RUN).json()["batches_stored"] == 1


def test_the_same_batch_id_from_another_installation_is_a_new_batch(client, settings):
    other = new_id()
    first = batch_for(samples=[make_sample()])
    send(client, first)
    send(client, batch_for(installation=other, samples=[make_sample()], batch_id=first["batch_id"]))
    settle(settings)
    assert len(rows(settings, "batches")) == 2
    assert status(client, installation=other).json()["batches_stored"] == 1


# --- Failure (rule 9) -------------------------------------------------------------------------


def break_save(worker, bad_seq, error=None, times=None):
    error = error or RuntimeError("secret-value")
    real, counter = worker._store.save, {"n": 0}

    def save(plan, seq=None):
        if seq == bad_seq and (times is None or counter["n"] < times):
            counter["n"] += 1
            raise error
        return real(plan, seq)

    worker._store.save = save
    return real, counter


def test_a_failed_batch_is_tried_again_and_then_the_queue_stops(idle_client, idle_settings, caplog):
    for _ in range(3):
        send(idle_client, batch_for(samples=[make_sample()]))
    worker = idle_client.app.state.worker
    _, counter = break_save(worker, 2)
    worker.start()
    settle(idle_settings)
    other_run = status(idle_client, run=new_id()).json()  # an unknown run: the queue state still shows
    assert (other_run["batches_failed"], other_run["last_error"]) == (1, "RuntimeError")
    reply = status(idle_client).json()
    assert counter["n"] == idle_settings.max_tries
    assert (reply["batches_processed"], reply["batches_pending"], reply["batches_failed"]) == (1, 2, 1)
    assert reply["last_error"] == "RuntimeError" and "secret-value" not in json.dumps(reply)
    assert "secret-value" not in caplog.text
    assert len(rows(idle_settings, "samples")) == 1  # batch 3 did not run before batch 2
    Draft202012Validator(STATUS_SCHEMA).validate(reply)


def test_a_batch_that_fails_once_is_processed_at_the_second_try(idle_client, idle_settings):
    send(idle_client, batch_for(samples=[make_sample()]))
    worker = idle_client.app.state.worker
    break_save(worker, 1, sqlite3.OperationalError("locked"), times=1)
    worker.start()
    settle(idle_settings)
    reply = status(idle_client).json()
    assert (reply["batches_processed"], reply["batches_failed"], reply["last_error"]) == (1, 0, None)


def test_the_next_start_tries_a_failed_batch_again(idle_settings):
    with TestClient(create_app(idle_settings)) as first:
        send(first, batch_for(samples=[make_sample()]))
        send(first, batch_for(samples=[make_sample()]))
        worker = first.app.state.worker
        break_save(worker, 1)
        worker.start()
        settle(idle_settings)
        assert status(first).json()["batches_failed"] == 1
    with TestClient(create_app(replace(idle_settings, start_worker=True))) as second:
        settle(idle_settings)
        reply = status(second).json()
    assert (reply["batches_processed"], reply["batches_failed"], reply["last_error"]) == (2, 0, None)


def test_a_failed_write_leaves_no_part_of_the_batch(idle_client, idle_settings):
    old = make_sample()
    send(idle_client, batch_for(samples=[old]))
    worker = idle_client.app.state.worker
    worker.start()
    settle(idle_settings)
    real = worker._store._db

    class FailOnDelete:
        def __getattr__(self, name):
            return getattr(real, name)

        def executemany(self, sql, args):
            if sql.startswith("DELETE FROM samples"):
                raise sqlite3.OperationalError("disk I/O error")
            return real.executemany(sql, args)

    worker._store._db = FailOnDelete()
    new = make_sample()
    send(idle_client, batch_for(samples=[new], deleted=[{"id": old["id"], "type": "body_mass"}]))
    for _ in range(300):
        if status(idle_client).json()["batches_failed"]:
            break
        threading.Event().wait(0.01)
    assert status(idle_client).json()["last_error"] == "OperationalError"
    assert {row[0] for row in rows(idle_settings, "samples")} == {old["id"]}  # nothing of the new batch


def test_status_and_health_answer_while_a_batch_is_processed(idle_client, idle_settings):
    worker = idle_client.app.state.worker
    entered, release = threading.Event(), threading.Event()
    real = worker._store.save

    def slow(plan, seq=None):
        entered.set()
        assert release.wait(10)
        return real(plan, seq)

    worker._store.save = slow
    send(idle_client, batch_for(samples=[make_sample()]))
    worker.start()
    assert entered.wait(10)
    assert idle_client.get("/health").status_code == 200
    reply = status(idle_client).json()
    assert (reply["batches_stored"], reply["batches_pending"]) == (1, 1)
    assert send(idle_client, batch_for(samples=[make_sample()])).status_code == 200  # POST works too
    release.set()
    settle(idle_settings)
    assert status(idle_client).json()["batches_processed"] == 2


# --- Limit (rule 11) --------------------------------------------------------------------------


def test_full_store_gives_503_with_retry_after_and_stores_nothing(settings):
    first = batch_for(samples=[make_sample() for _ in range(5)])
    size = len(json.dumps(first).encode())
    limited = replace(settings, start_worker=False, max_pending_bytes=size + 10, retry_after_s=7)
    with TestClient(create_app(limited)) as client:
        assert send(client, first).status_code == 200
        second = send(client, batch_for(samples=[make_sample() for _ in range(5)]))
        assert second.status_code == 503
        assert second.headers["retry-after"] == "7"
        assert "too many batches" in second.json()["error"]
        assert len(rows(limited, "batches")) == 1
        assert send(client, first).status_code == 200  # a copy of a stored batch is not "more"
        client.app.state.worker.start()
        settle(limited)
        assert send(client, batch_for(samples=[make_sample()])).status_code == 200  # room again


def test_an_empty_store_takes_a_batch_larger_than_the_limit(settings):
    tiny = replace(settings, start_worker=False, max_pending_bytes=10)
    with TestClient(create_app(tiny)) as client:
        assert send(client, batch_for(samples=[make_sample()])).status_code == 200
        assert send(client, batch_for(samples=[make_sample()])).status_code == 503


def test_only_waiting_batches_count_for_the_limit(settings):
    first = batch_for(samples=[make_sample()])
    limited = replace(settings, max_pending_bytes=len(json.dumps(first).encode()) + 10)
    with TestClient(create_app(limited)) as client:
        for _ in range(10):
            assert send(client, batch_for(samples=[make_sample()])).status_code in (200, 503)
            settle(limited)
        assert send(client, batch_for(samples=[make_sample()])).status_code == 200


# --- Status -----------------------------------------------------------------------------------


def test_status_for_each_run_and_for_the_installation(client, settings):
    run2 = new_id()
    other_installation = new_id()
    send(client, batch_for(RUN, samples=[make_sample(), make_sample(), bad()]))
    send(
        client,
        batch_for(
            RUN, samples=[make_sample(), make_sample(unit="lb")], deleted=[{"id": new_id(), "type": "x"}]
        ),
    )
    send(client, batch_for(run2, samples=[make_sample(), bad(), bad()]))
    send(client, batch_for(RUN, installation=other_installation, samples=[make_sample()]))
    settle(settings)
    validator = Draft202012Validator(STATUS_SCHEMA)

    one = status(client, run=RUN).json()
    validator.validate(one)
    assert one["run_id"] == RUN and one["installation_id"] == INSTALLATION
    assert (one["batches_stored"], one["batches_processed"], one["batches_pending"]) == (2, 2, 0)
    assert (one["samples_saved"], one["deletions_applied"]) == (3, 1)
    assert one["samples_unusable"] == {"end_before_start": 1, "schema:const:unit": 1}

    two = status(client, run=run2).json()
    assert (two["batches_stored"], two["samples_saved"], two["samples_unusable"]) == (
        1,
        1,
        {"end_before_start": 2},
    )

    total = status(client).json()
    validator.validate(total)
    assert total["run_id"] is None
    assert (total["batches_stored"], total["samples_saved"], total["deletions_applied"]) == (3, 4, 1)
    assert total["samples_unusable"] == {"end_before_start": 3, "schema:const:unit": 1}
    assert total["last_processed_at"] >= one["last_processed_at"]

    assert status(client, installation=other_installation).json()["samples_saved"] == 1
    assert status(client, installation=other_installation, run=run2).json()["batches_stored"] == 0


def test_status_for_unknown_ids_is_all_zero(client):
    for run in (None, new_id()):
        reply = status(client, installation=new_id(), run=run).json()
        Draft202012Validator(STATUS_SCHEMA).validate(reply)
        assert reply["run_id"] == run
        assert [reply[k] for k in reply if k.startswith(("batches_", "samples_saved", "deletions"))] == [
            0
        ] * 6
        assert reply["samples_unusable"] == {} and reply["last_processed_at"] is None
        assert reply["last_error"] is None


def test_status_has_the_fields_of_the_example(client):
    example = json.loads((ROOT / "examples/status.json").read_text())
    assert set(status(client).json()) == set(example)


@pytest.mark.parametrize(
    "headers",
    [{}, {"Authorization": "Bearer wrong"}, {"Authorization": "Basic " + "t" * 32}],
)
def test_status_needs_the_token(client, headers):
    response = status(client, headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert "installation_id" not in response.text


def test_the_token_is_checked_before_the_query(client):
    assert client.get("/ingest").status_code == 401
    assert client.get("/ingest", headers=AUTH).status_code == 400


@pytest.mark.parametrize(
    "query",
    [
        "",
        "run_id=" + RUN,
        "installation_id=",
        "installation_id=abc",
        "installation_id=" + INSTALLATION.upper(),
        "installation_id=" + INSTALLATION + "&run_id=",
        "installation_id=" + INSTALLATION + "&run_id=x",
        "installation_id=" + INSTALLATION + "&run_id=" + RUN + "&run_id=" + RUN,
        "installation_id=" + INSTALLATION + "&installation_id=" + INSTALLATION,
    ],
)
def test_a_bad_query_gives_400(client, query):
    response = client.get("/ingest?" + query, headers=AUTH)
    assert response.status_code == 400
    assert "UUID" in response.json()["error"]


def test_status_error_text_in_german(client):
    response = client.get("/ingest", headers=AUTH | {"Accept-Language": "de"})
    assert response.status_code == 400 and "Kleinbuchstaben" in response.json()["error"]


def test_status_shows_no_health_values(client, settings):
    send(
        client,
        batch_for(samples=[make_sample(value=987.654321, source={"name": "Marker Name", "bundle_id": "m"})]),
    )
    settle(settings)
    text = status(client).text
    assert "987.654321" not in text and "Marker Name" not in text


def test_status_gives_503_with_retry_after_if_the_database_fails(app, client):
    class Broken:
        def execute(self, *args):
            raise sqlite3.OperationalError("disk I/O error")

        def close(self):
            pass

    app.state.store._read = Broken()
    response = status(client)
    assert response.status_code == 503 and response.headers["retry-after"] == "60"


# --- Old database -----------------------------------------------------------------------------

OLD_SCHEMA = """
CREATE TABLE samples (
    id TEXT PRIMARY KEY, type TEXT NOT NULL, start TEXT NOT NULL, "end" TEXT NOT NULL,
    sample TEXT NOT NULL, received_at TEXT NOT NULL
);
CREATE INDEX samples_type_start ON samples (type, start);
CREATE TABLE rejected_samples (
    key TEXT PRIMARY KEY, id TEXT, reason TEXT NOT NULL, sample TEXT NOT NULL, received_at TEXT NOT NULL
);
CREATE INDEX rejected_samples_id ON rejected_samples (id);
"""


def test_a_database_of_the_previous_version_keeps_its_data(settings):
    old_sample = make_sample()
    db = sqlite3.connect(settings.db_path)
    db.executescript(OLD_SCHEMA)
    db.execute(
        "INSERT INTO samples VALUES (?, ?, ?, ?, ?, ?)",
        (
            old_sample["id"],
            "body_mass",
            old_sample["start"],
            old_sample["end"],
            json.dumps(old_sample),
            "2029-01-01T00:00:00.000Z",
        ),
    )
    db.execute("INSERT INTO rejected_samples VALUES ('k', NULL, 'no_id', '{}', '2029-01-01T00:00:00.000Z')")
    db.commit()
    db.close()
    before = (rows(settings, "samples"), rows(settings, "rejected_samples"))

    with TestClient(create_app(settings)) as client:
        assert (rows(settings, "samples"), rows(settings, "rejected_samples")) == before
        assert status(client).json()["batches_stored"] == 0
        new = make_sample()
        assert send(client, batch_for(samples=[new])).status_code == 200
        settle(settings)
        assert status(client).json()["samples_saved"] == 1
    assert {row[0] for row in rows(settings, "samples")} == {old_sample["id"], new["id"]}
    assert rows(settings, "rejected_samples")[0][0] == "k"
    tables = {r[0] for r in rows_of(settings, "SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {"batches", "batch_unusable", "samples", "rejected_samples"} <= tables


def rows_of(settings, sql):
    db = sqlite3.connect(settings.db_path)
    try:
        return db.execute(sql).fetchall()
    finally:
        db.close()
