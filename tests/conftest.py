import copy
import json
import socket
import sqlite3
import threading
import time
import uuid
from pathlib import Path

import pytest
import uvicorn
from babel.messages.mofile import write_mo
from babel.messages.pofile import read_po
from fastapi.testclient import TestClient

from bodyhook_coach.app import create_app
from bodyhook_coach.i18n import LOCALE_DIR
from bodyhook_coach.settings import Settings

ROOT = Path(__file__).parent.parent
EXAMPLE = json.loads((ROOT / "examples/batch.json").read_text())
TOKEN = "t" * 32
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture(scope="session", autouse=True)
def compiled_catalogs():
    """The .mo files are built, not committed. Build them for the tests."""
    for po in LOCALE_DIR.glob("*/LC_MESSAGES/messages.po"):
        with po.open("rb") as source:
            catalog = read_po(source)
        with po.with_suffix(".mo").open("wb") as target:
            write_mo(target, catalog)


@pytest.fixture
def batch() -> dict:
    return copy.deepcopy(EXAMPLE)


@pytest.fixture
def settings(tmp_path, request) -> Settings:
    """Mark a test with `body_timeout(seconds)` to shorten the time limit for reading a body."""
    marker = request.node.get_closest_marker("body_timeout")
    extra = {"body_timeout_s": marker.args[0]} if marker else {}
    return Settings(
        token=TOKEN,
        db_path=tmp_path / "test.sqlite3",
        max_body_bytes=1024 * 1024,
        retry_delay_s=0.0,
        **extra,
    )


@pytest.fixture
def app(settings):
    return create_app(settings)


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def live_server(settings):
    """The app on a real port, for chunked bodies and for parallel requests."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(create_app(settings), host="127.0.0.1", port=port, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.01)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(5)


def rows(settings: Settings, table: str) -> list[tuple]:
    """All rows of a table, read through a second connection."""
    db = sqlite3.connect(settings.db_path)
    try:
        return db.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()
    finally:
        db.close()


def settle(settings: Settings, timeout: float = 20.0) -> None:
    """Waits until the worker has processed each batch, or a failed batch has stopped the queue."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        db = sqlite3.connect(settings.db_path)
        try:
            (open_batches,) = db.execute(
                "SELECT COUNT(*) FROM batches WHERE state = 0"
                " AND NOT EXISTS (SELECT 1 FROM batches WHERE failed = 1 AND state = 0)"
            ).fetchone()
        finally:
            db.close()
        if open_batches == 0:
            return
        time.sleep(0.01)
    raise AssertionError("the worker did not finish")


def make_sample(**changes) -> dict:
    """A valid body_mass sample with a new id."""
    sample = {
        "id": str(uuid.uuid4()),
        "type": "body_mass",
        "start": "2030-01-15T06:00:00.000Z",
        "end": "2030-01-15T06:00:00.000Z",
        "source": {"name": "Example Scale", "bundle_id": "com.example.scale"},
        "value": 70.5,
        "unit": "kg",
    }
    return sample | changes


def make_batch(samples=(), deleted=(), **changes) -> dict:
    """A batch with a new batch_id. The run and the installation stay the same as in the example."""
    batch = EXAMPLE | {"batch_id": str(uuid.uuid4()), "samples": list(samples), "deleted": list(deleted)}
    return batch | changes
