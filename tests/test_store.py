"""The database: many writers at the same time."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

from conftest import rows
from test_scores_reader_recovery import BERLIN, at, night_samples, usable

from bodyhook_coach.ingest import Plan, Usable
from bodyhook_coach.profile import Profile
from bodyhook_coach.scores.reader import (
    MAX_VITAL_SAMPLE_LENGTH,
    PeriodSamples,
    _load,
    format_time,
    parse_reading,
    read_day,
    window_start,
)
from bodyhook_coach.store import Reader, Store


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


MILLISECOND = timedelta(milliseconds=1)


def span_of(store, sample_type: str, start: datetime, end: datetime) -> list[tuple[str, str]]:
    floor = format_time(start - timedelta(hours=24))
    rows_found = store.rows_overlapping(sample_type, format_time(start), format_time(end), floor)
    return [(row[0], row[1]) for row in rows_found]


def test_a_sample_of_length_0_at_the_start_of_the_span_is_returned(settings):
    start, end = at(date(2030, 1, 15), 10), at(date(2030, 1, 15), 11)
    before = start - timedelta(minutes=5)
    store = Store(settings.db_path)
    store.save(
        Plan(
            usable=[
                usable("heart_rate", start, start, value=60),  # length 0 at the start: in the span
                usable("heart_rate", before, start, value=61),  # ends at the start: not in the span
                usable("heart_rate", start - MILLISECOND, start - MILLISECOND, value=62),
                usable("heart_rate", end, end, value=63),  # the end of the span is exclusive
            ]
        )
    )
    expected = [(format_time(start), format_time(start))]
    reader = Reader(settings.db_path)
    try:
        assert span_of(store, "heart_rate", start, end) == expected
        assert span_of(reader, "heart_rate", start, end) == expected
    finally:
        reader.close()


def test_a_period_returns_the_same_edge_samples_as_the_store(settings):
    day = date(2030, 1, 15)
    start, end = at(day, 10), at(day, 11)
    store = Store(settings.db_path)
    store.save(
        Plan(
            usable=[
                usable("sleep", start, start, stage="asleep_core"),
                usable("sleep", start - timedelta(minutes=5), start, stage="asleep_core"),
            ]
        )
    )
    period = PeriodSamples(store, day, day, BERLIN)
    args = ("sleep", format_time(start), format_time(end), format_time(start - timedelta(hours=24)))
    assert period.samples_overlapping(*args) == store.samples_overlapping(*args)
    assert len(store.samples_overlapping(*args)) == 1


def test_a_reader_gets_a_sample_of_length_0_one_millisecond_before_the_span(settings):
    """The readers start each query 1 ms earlier. So they get this sample now."""
    start, end = at(date(2030, 1, 15), 10), at(date(2030, 1, 15), 11)
    store = Store(settings.db_path)
    store.save(
        Plan(
            usable=[
                usable("heart_rate", start - MILLISECOND, start - MILLISECOND, value=60),
                usable("heart_rate", start - 2 * MILLISECOND, start - 2 * MILLISECOND, value=61),
            ]
        )
    )
    found = _load(store, "heart_rate", start, end, parse_reading, MAX_VITAL_SAMPLE_LENGTH, [0])
    assert [r.value for r in found] == [60]


def test_the_scores_do_not_use_the_sample_before_the_span(settings):
    day = date(2030, 3, 20)
    profile = Profile(time_zone=BERLIN, sex="female", year_of_birth=1990)
    plan = []
    for n in range(30):
        night = day - timedelta(days=n)
        plan += night_samples(night, 4.5 + n % 3 * 0.1, 55 + n % 4)
    workout_start, workout_end = at(day, 16), at(day, 17)
    plan.append(usable("workout", workout_start, workout_end, activity="running", time_zone=BERLIN))
    plan += [usable("heart_rate", at(day, 16, m), at(day, 16, m), value=150) for m in range(0, 60, 5)]
    store = Store(settings.db_path)
    store.save(Plan(usable=plan))
    expected = read_day(store, day, profile)
    assert expected.recovery.number is not None and expected.strain.strain

    # Extreme values just before each span that a reader asks for.
    spans = [at(night - timedelta(days=1), 22) for night in (day - timedelta(days=n) for n in range(30))]
    edge = [
        usable(kind, moment - MILLISECOND, moment - MILLISECOND, value=200)
        for kind in ("heart_rate", "respiratory_rate", "sleeping_wrist_temperature")
        for moment in [*spans, workout_start]
    ]
    first_sleep = window_start(day - timedelta(days=6), BERLIN)
    edge.append(usable("sleep", first_sleep, first_sleep, stage="asleep_core"))
    store.save(Plan(usable=edge))
    assert read_day(store, day, profile) == expected
