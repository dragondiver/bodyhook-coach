"""SQLite storage. One connection, one writer at a time, one transaction for each batch."""

import sqlite3
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from .ingest import Plan

SCHEMA = """
CREATE TABLE IF NOT EXISTS samples (
    id          TEXT PRIMARY KEY,
    type        TEXT NOT NULL,
    start       TEXT NOT NULL,
    "end"       TEXT NOT NULL,
    sample      TEXT NOT NULL,
    received_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS samples_type_start ON samples (type, start);
CREATE TABLE IF NOT EXISTS rejected_samples (
    key         TEXT PRIMARY KEY,
    id          TEXT,
    reason      TEXT NOT NULL,
    sample      TEXT NOT NULL,
    received_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS rejected_samples_id ON rejected_samples (id);
"""

# received_at stays the same if the same content arrives again, so that a second send of a
# batch leaves the database as it is.
UPSERT_SAMPLE = """
INSERT INTO samples (id, type, start, "end", sample, received_at) VALUES (?, ?, ?, ?, ?, ?)
ON CONFLICT (id) DO UPDATE SET
    type = excluded.type, start = excluded.start, "end" = excluded."end", sample = excluded.sample,
    received_at = CASE WHEN samples.sample = excluded.sample
                       THEN samples.received_at ELSE excluded.received_at END
"""
UPSERT_REJECTED = """
INSERT INTO rejected_samples (key, id, reason, sample, received_at) VALUES (?, ?, ?, ?, ?)
ON CONFLICT (key) DO UPDATE SET
    reason = excluded.reason, sample = excluded.sample,
    received_at = CASE WHEN rejected_samples.sample = excluded.sample
                       THEN rejected_samples.received_at ELSE excluded.received_at END
"""


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class Store:
    def __init__(self, path: Path, clock: Callable[[], str] = utc_now):
        self._clock = clock
        # Autocommit mode: the code opens and ends each transaction itself.
        self._db = sqlite3.connect(path, isolation_level=None, check_same_thread=False, timeout=5)
        # `200` promises that the batch is on the disk, so every commit waits for the disk.
        self._db.execute("PRAGMA journal_mode = WAL")
        self._db.execute("PRAGMA synchronous = FULL")
        self._db.executescript(SCHEMA)
        # Requests run in threads. One lock lets one batch write at a time.
        self._lock = threading.Lock()

    def save(self, plan: Plan) -> None:
        """Writes samples first, then deletions, in one transaction. Raises sqlite3.Error."""
        now = self._clock()
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                for s in plan.usable:
                    self._db.execute(UPSERT_SAMPLE, (s.id, s.type, s.start, s.end, s.raw, now))
                    self._db.execute("DELETE FROM rejected_samples WHERE id = ?", (s.id,))
                for u in plan.unusable:
                    self._db.execute(UPSERT_REJECTED, (u.key, u.id, u.reason, u.raw, now))
                for sample_id in plan.deleted:
                    self._db.execute("DELETE FROM samples WHERE id = ?", (sample_id,))
                    self._db.execute("DELETE FROM rejected_samples WHERE id = ?", (sample_id,))
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise

    def ping(self) -> None:
        with self._lock:
            self._db.execute("SELECT 1 FROM samples LIMIT 1").fetchall()

    def close(self) -> None:
        with self._lock:
            self._db.close()
