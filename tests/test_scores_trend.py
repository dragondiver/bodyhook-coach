"""The trend reads a period from samples that are loaded one time. It gives the same results as
the readers of one day. The data is invented."""

import random
from collections import Counter
from datetime import date, timedelta

import pytest
from test_scores_reader_recovery import BERLIN, at, insert_raw, night_samples, usable

from bodyhook_coach.ingest import Plan
from bodyhook_coach.profile import Profile
from bodyhook_coach.scores.reader import read_day, read_trend
from bodyhook_coach.store import Reader, Store

LAST = date(2030, 4, 12)  # the clock in Berlin changes on 31 March
FIRST = LAST - timedelta(days=27)
PROFILE = Profile(time_zone=BERLIN, sex="female", year_of_birth=1990)
PHONE = {"name": "Phone", "bundle_id": "com.example.phone", "product_type": "iPhone0,0"}
APP = {"name": "App", "bundle_id": "com.example.app", "product_type": "iPhone0,0"}


def fill(store: Store) -> None:
    """110 days with gaps, naps, sleep of two sources and overlapping workouts."""
    rng = random.Random(14)
    plan = []
    for n in range(110):
        day = LAST - timedelta(days=n)
        if n % 9 != 4:  # a gap: a day without a night
            plan += night_samples(day, 4.4 + rng.random() * 0.4, 52 + rng.random() * 10)
        if n % 5 == 0:  # a nap
            plan.append(usable("sleep", at(day, 13), at(day, 13, 40), stage="asleep_core"))
        if n % 6 == 0:  # the phone records a longer block over the night of the watch
            plan.append(
                usable(
                    "sleep",
                    at(day - timedelta(days=1), 20),
                    at(day, 8),
                    stage="asleep_unspecified",
                    source=PHONE,
                )
            )
        if n % 2 == 0:
            start = at(day, 16)
            end = start + timedelta(minutes=45)
            plan.append(usable("workout", start, end, activity="running", time_zone=BERLIN))
            if n % 8 != 0:  # else: a workout without a heart rate
                for minute in range(0, 45, 3):
                    moment = start + timedelta(minutes=minute)
                    value = 110 + rng.random() * 60
                    plan.append(usable("heart_rate", moment, moment, value=value))
        if n % 4 == 0:  # another app records the same workout, longer
            plan.append(usable("workout", at(day, 16, 5), at(day, 17, 5), activity="running", source=APP))
        if n % 3 != 0:
            span = at(day - timedelta(days=1), 23), at(day, 3)
            plan.append(usable("respiratory_rate", *span, value=14 + rng.random() * 4))
            plan.append(usable("sleeping_wrist_temperature", *span, value=35 + rng.random()))
    store.save(Plan(usable=plan))
    # Damaged rows count as skipped on both paths.
    day = LAST - timedelta(days=3)
    for sample_type in ("sleep", "workout", "respiratory_rate", "heart_rate"):
        insert_raw(store, sample_type, at(day, 0), at(day, 1), "{not json")


@pytest.fixture
def store(settings):
    store = Store(settings.db_path)
    fill(store)
    return store


def test_the_trend_gives_the_same_results_as_the_reader_of_one_day(store):
    trend = read_trend(store, FIRST, LAST, PROFILE)
    assert [d.day for d in trend] == [FIRST + timedelta(days=n) for n in range(28)]
    for scores in trend:
        assert scores == read_day(store, scores.day, PROFILE), scores.day
    # The data reaches the cases that the test is for.
    assert any(d.recovery.number is not None for d in trend)
    assert any(d.sleep.naps for d in trend)
    assert any(d.strain.duplicates_ignored for d in trend)
    assert any("workout_without_heart_rate" in d.strain.reasons for d in trend)
    assert any("no_sleep" in d.sleep.reasons for d in trend)
    assert any(d.strain.skipped_samples for d in trend)


@pytest.mark.parametrize("zone", ["Pacific/Kiritimati", "Pacific/Pago_Pago"])
def test_the_trend_is_the_same_far_from_utc(store, zone):
    profile = Profile(time_zone=zone, sex="male", year_of_birth=1980)
    for scores in read_trend(store, LAST - timedelta(days=9), LAST, profile):
        assert scores == read_day(store, scores.day, profile), scores.day


def test_the_trend_loads_each_row_one_time(store, settings):
    reader = Reader(settings.db_path)
    calls = []
    original = reader.rows_overlapping

    def spy(*args):
        calls.append(args)
        return original(*args)

    reader.rows_overlapping = spy
    read_trend(reader, FIRST, LAST, PROFILE)
    reader.close()
    types = Counter(c[0] for c in calls)
    for sample_type in ("sleep", "workout", "respiratory_rate", "sleeping_wrist_temperature"):
        assert types[sample_type] == 1, sample_type
    assert len(set(calls)) == len(calls)  # no span two times
    # One span for each night (89 days before and in the period) and for each workout.
    nights, workouts = 90, 70
    assert types["heartbeat_series"] <= nights
    assert types["heart_rate"] <= nights + workouts
    assert len(calls) <= 4 + 2 * nights + workouts


def test_a_reader_sees_one_state_of_the_database(store, settings):
    def add_a_batch():
        store._db.execute(
            "INSERT INTO batches (installation_id, batch_id, run_id, received_at, size, state)"
            " VALUES ('i', 'new', 'r', '2031-01-01T00:00:00.000Z', 0, 0)"
        )

    reader = Reader(settings.db_path)
    try:
        before = reader.last_received_at(), reader.has_waiting_batches()  # the first read
        add_a_batch()
        assert (reader.last_received_at(), reader.has_waiting_batches()) == before
    finally:
        reader.close()
    later = Reader(settings.db_path)
    assert later.has_waiting_batches()
    later.close()
