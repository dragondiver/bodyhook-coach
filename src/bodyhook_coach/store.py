"""SQLite storage.

Two groups of tables:

- `samples` and `rejected_samples` hold the result of the processing. They exist since the first
  version of the receiver and keep their layout.
- `batches` and `batch_unusable` hold the queue. A batch is stored with its raw body, and it
  stays in the queue until the worker processes it. The row of a processed batch stays, with its
  counts. Its body does not.

A `Store` has two connections: one for writing and one for reading. The status and `/health`
use the reading connection, so they answer while a write waits for another writer.
"""

import sqlite3
import threading
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import Enum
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
CREATE TABLE IF NOT EXISTS batches (
    seq               INTEGER PRIMARY KEY AUTOINCREMENT,  -- the order of arrival
    installation_id   TEXT NOT NULL,
    batch_id          TEXT NOT NULL,
    run_id            TEXT NOT NULL,
    received_at       TEXT NOT NULL,
    size              INTEGER NOT NULL,
    body              BLOB,                               -- NULL after processing
    state             INTEGER NOT NULL DEFAULT 0,         -- 0 stored, 1 processed
    tries             INTEGER NOT NULL DEFAULT 0,
    failed            INTEGER NOT NULL DEFAULT 0,         -- 1: gave up, the queue is stopped
    last_error        TEXT,
    processed_at      TEXT,
    samples_saved     INTEGER NOT NULL DEFAULT 0,
    deletions_applied INTEGER NOT NULL DEFAULT 0,
    UNIQUE (installation_id, batch_id)
);
CREATE INDEX IF NOT EXISTS batches_run ON batches (installation_id, run_id);
CREATE INDEX IF NOT EXISTS batches_pending ON batches (seq) WHERE state = 0;
CREATE TABLE IF NOT EXISTS batch_unusable (
    seq    INTEGER NOT NULL REFERENCES batches (seq),
    reason TEXT NOT NULL,
    n      INTEGER NOT NULL,
    PRIMARY KEY (seq, reason)
) WITHOUT ROWID;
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


def connect(path: Path, cache_mb: int = 2) -> sqlite3.Connection:
    # Autocommit mode: the code opens and ends each transaction itself.
    db = sqlite3.connect(path, isolation_level=None, check_same_thread=False, timeout=30)
    # `200` promises that the batch is on the disk, so every commit waits for the disk.
    db.execute("PRAGMA journal_mode = WAL")
    db.execute("PRAGMA synchronous = FULL")
    # A checkpoint copies the log into the database file and waits for the disk. The default
    # checkpoint every 4 MB made the processing about half as fast. 80 MB of log is a small price.
    db.execute("PRAGMA wal_autocheckpoint = 20000")
    # The ids of the samples are random, so each insert touches pages all over the index.
    db.execute(f"PRAGMA cache_size = {-cache_mb * 1024}")
    return db


class Enqueued(Enum):
    STORED = "stored"
    DUPLICATE = "duplicate"  # the receiver has this batch_id of this installation already
    FULL = "full"  # the stored batches reach the limit


@dataclass(frozen=True)
class Pending:
    seq: int
    batch_id: str
    body: bytes
    tries: int
    failed: bool


def _overlapping(
    db: sqlite3.Connection, sample_type: str, start: str, end: str, start_floor: str
) -> list[tuple[str, str, str]]:
    """`start`, `end` and JSON of each sample of a type that overlaps the span from `start` to `end`.

    The end of the span is exclusive. A sample that ends at `start` is outside. A sample of length 0
    at `start` is inside: no sample ends before it starts, so `start >= ?` finds it.

    `start_floor`: no sample of this type starts before it. It lets the index skip older rows.
    The times are strings in the format of docs/format.md, which sort in time order.
    """
    return db.execute(
        'SELECT start, "end", sample FROM samples'
        ' WHERE type = ? AND start > ? AND start < ? AND ("end" > ? OR start >= ?) ORDER BY start',
        (sample_type, start_floor, end, start, start),
    ).fetchall()


class Reader:
    """A connection that only reads, with one snapshot: what it reads does not change while it is
    open. The calculation of the scores uses its own reader, so that it does not hold the
    connections of the requests."""

    def __init__(self, path: Path):
        self._db = connect(path)
        self._db.execute("PRAGMA query_only = ON")
        self._db.execute("BEGIN")

    def samples_overlapping(self, sample_type: str, start: str, end: str, start_floor: str) -> list[str]:
        return [row[2] for row in self.rows_overlapping(sample_type, start, end, start_floor)]

    def rows_overlapping(
        self, sample_type: str, start: str, end: str, start_floor: str
    ) -> list[tuple[str, str, str]]:
        return _overlapping(self._db, sample_type, start, end, start_floor)

    def last_received_at(self) -> str | None:
        """The time of receipt of the newest batch that is processed. A batch that waits in the
        queue does not count, because its data is not in `samples` yet."""
        (value,) = self._db.execute("SELECT MAX(received_at) FROM batches WHERE state = 1").fetchone()
        return value

    def has_waiting_batches(self) -> bool:
        """True if a batch waits for processing, also a failed one that stops the queue."""
        return self._db.execute("SELECT 1 FROM batches WHERE state = 0 LIMIT 1").fetchone() is not None

    def close(self) -> None:
        self._db.close()  # ends the transaction


class Store:
    def __init__(self, path: Path, clock: Callable[[], str] = utc_now, cache_mb: int = 2):
        self._clock = clock
        self._db = connect(path, cache_mb)
        self._db.executescript(SCHEMA)
        self._read = connect(path)
        self._read.execute("PRAGMA query_only = ON")  # this connection never writes
        # Requests run in threads. One lock for each connection.
        self._lock = threading.Lock()
        self._read_lock = threading.Lock()

    # --- The side of the requests -------------------------------------------------------------

    def enqueue(self, installation_id: str, batch_id: str, run_id: str, body: bytes, limit: int) -> Enqueued:
        """Stores the raw batch. The batch is on the disk when this returns. Raises sqlite3.Error."""
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                known = self._db.execute(
                    "SELECT 1 FROM batches WHERE installation_id = ? AND batch_id = ?",
                    (installation_id, batch_id),
                ).fetchone()
                if known:
                    result = Enqueued.DUPLICATE
                else:
                    (pending,) = self._db.execute(
                        "SELECT COALESCE(SUM(size), 0) FROM batches WHERE state = 0"
                    ).fetchone()
                    # An empty queue takes each batch that passed the size limit.
                    if pending and pending + len(body) > limit:
                        result = Enqueued.FULL
                    else:
                        self._db.execute(
                            "INSERT INTO batches (installation_id, batch_id, run_id, received_at, size, body)"
                            " VALUES (?, ?, ?, ?, ?, ?)",
                            (installation_id, batch_id, run_id, self._clock(), len(body), body),
                        )
                        result = Enqueued.STORED
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
        return result

    def status(self, installation_id: str, run_id: str | None) -> dict:
        """The status reply of docs/format.md. It reads only counts."""
        where, args = "b.installation_id = ?", [installation_id]
        if run_id is not None:
            where, args = where + " AND b.run_id = ?", [installation_id, run_id]
        with self._read_lock:
            self._read.execute("BEGIN")  # one snapshot for all queries
            try:
                stored, processed, saved, deleted, last = self._read.execute(
                    "SELECT COUNT(*), COALESCE(SUM(b.state), 0), COALESCE(SUM(b.samples_saved), 0),"
                    f" COALESCE(SUM(b.deletions_applied), 0), MAX(b.processed_at) FROM batches b WHERE {where}",
                    args,
                ).fetchone()
                unusable = dict(
                    self._read.execute(
                        "SELECT u.reason, SUM(u.n) FROM batch_unusable u JOIN batches b ON b.seq = u.seq"
                        f" WHERE {where} GROUP BY u.reason ORDER BY u.reason",
                        args,
                    ).fetchall()
                )
                failed = self._read.execute(
                    "SELECT last_error FROM batches WHERE failed = 1 AND state = 0 ORDER BY seq LIMIT 1"
                ).fetchone()
            finally:
                self._read.execute("COMMIT")
        return {
            "format": "bodyhook-status",
            "version": 1,
            "installation_id": installation_id,
            "run_id": run_id,
            "batches_stored": stored,
            "batches_processed": processed,
            "batches_pending": stored - processed,
            "batches_failed": 1 if failed else 0,
            "samples_saved": saved,
            "deletions_applied": deleted,
            "samples_unusable": unusable,
            "last_processed_at": last,
            "last_error": failed[0] if failed else None,
        }

    def ping(self) -> None:
        with self._read_lock:
            self._read.execute("SELECT 1 FROM samples LIMIT 1").fetchall()

    def samples_overlapping(self, sample_type: str, start: str, end: str, start_floor: str) -> list[str]:
        """See `_overlapping`. Only the JSON of each sample."""
        return [row[2] for row in self.rows_overlapping(sample_type, start, end, start_floor)]

    def rows_overlapping(
        self, sample_type: str, start: str, end: str, start_floor: str
    ) -> list[tuple[str, str, str]]:
        with self._read_lock:
            return _overlapping(self._read, sample_type, start, end, start_floor)

    # --- The side of the worker ---------------------------------------------------------------

    def reset_failed(self) -> None:
        """At a start, the receiver tries a failed batch again."""
        with self._lock:
            self._db.execute("UPDATE batches SET failed = 0, tries = 0, last_error = NULL WHERE failed = 1")

    def next_pending(self) -> Pending | None:
        """The first batch that is not processed, also if it failed."""
        with self._lock:
            row = self._db.execute(
                "SELECT seq, batch_id, body, tries, failed FROM batches WHERE state = 0 ORDER BY seq LIMIT 1"
            ).fetchone()
        return Pending(row[0], row[1], row[2], row[3], bool(row[4])) if row else None

    def save(self, plan: Plan, seq: int | None = None) -> None:
        """Writes samples first, then deletions, in one transaction. Raises sqlite3.Error.

        With `seq`, the same transaction marks the batch as processed and deletes its raw body.
        """
        now = self._clock()
        with self._lock:
            db = self._db
            db.execute("BEGIN IMMEDIATE")
            try:
                if plan.usable:
                    # Most databases have no rejected samples. Then there is nothing to remove.
                    if db.execute("SELECT 1 FROM rejected_samples LIMIT 1").fetchone():
                        db.executemany(
                            "DELETE FROM rejected_samples WHERE id = ?", [(s.id,) for s in plan.usable]
                        )
                    db.executemany(
                        UPSERT_SAMPLE, [(s.id, s.type, s.start, s.end, s.raw, now) for s in plan.usable]
                    )
                if plan.unusable:
                    db.executemany(
                        UPSERT_REJECTED, [(u.key, u.id, u.reason, u.raw, now) for u in plan.unusable]
                    )
                if plan.deleted:
                    db.executemany("DELETE FROM samples WHERE id = ?", [(i,) for i in plan.deleted])
                    db.executemany("DELETE FROM rejected_samples WHERE id = ?", [(i,) for i in plan.deleted])
                if seq is not None:
                    reasons = Counter(u.reason for u in plan.unusable)
                    db.executemany(
                        "INSERT OR REPLACE INTO batch_unusable (seq, reason, n) VALUES (?, ?, ?)",
                        [(seq, reason, n) for reason, n in reasons.items()],
                    )
                    db.execute(
                        "UPDATE batches SET state = 1, body = NULL, processed_at = ?, samples_saved = ?,"
                        " deletions_applied = ?, failed = 0, last_error = NULL WHERE seq = ?",
                        (now, len(plan.usable), len(plan.deleted), seq),
                    )
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise

    def record_failure(self, seq: int, code: str, give_up: bool) -> None:
        """Counts a failed try. After the last try, the batch stops the queue."""
        with self._lock:
            self._db.execute(
                "UPDATE batches SET tries = tries + 1, last_error = ?, failed = ? WHERE seq = ?",
                (code, int(give_up), seq),
            )

    def close(self) -> None:
        with self._lock, self._read_lock:
            self._db.close()
            self._read.close()
