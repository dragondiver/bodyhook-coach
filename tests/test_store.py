"""The database: many writers at the same time."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor

from conftest import rows

from bodyhook_coach.ingest import Plan, Usable
from bodyhook_coach.store import Store


def plan(prefix: int, count: int, shared: int) -> Plan:
    def usable(n: int) -> Usable:
        sample_id = f"{n:08x}-0000-4000-8000-000000000000"
        return Usable(sample_id, "body_mass", "2030-01-01T00:00:00.000Z", "2030-01-01T00:00:00.000Z", "{}")

    return Plan(
        usable=[usable(1_000_000 * prefix + n) for n in range(count)] + [usable(n) for n in range(shared)]
    )


def test_parallel_writes_on_one_store_lose_nothing(settings):
    store = Store(settings.db_path)
    with ThreadPoolExecutor(16) as pool:
        list(pool.map(lambda n: store.save(plan(n + 1, 50, 20)), range(32)))
    assert len(rows(settings, "samples")) == 32 * 50 + 20


def test_parallel_writes_from_two_stores_lose_nothing(settings):
    # Two connections to one file, as with two processes. SQLite makes them wait for each other.
    stores = [Store(settings.db_path), Store(settings.db_path)]
    with ThreadPoolExecutor(16) as pool:
        list(pool.map(lambda n: stores[n % 2].save(plan(n + 1, 50, 20)), range(32)))
    assert len(rows(settings, "samples")) == 32 * 50 + 20
    db = sqlite3.connect(settings.db_path)
    assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    db.close()


def test_database_uses_wal_and_full_synchronous(settings):
    store = Store(settings.db_path)
    assert store._db.execute("PRAGMA journal_mode").fetchone() == ("wal",)
    assert store._db.execute("PRAGMA synchronous").fetchone() == (2,)  # FULL
