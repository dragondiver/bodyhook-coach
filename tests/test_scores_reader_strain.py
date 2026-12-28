"""Strain from a real store. The data is invented."""

import json
import math
from datetime import datetime, timedelta

import pytest
from test_scores_reader_recovery import BERLIN, DAY, Spy, at, insert_raw, night_samples, usable

from bodyhook_coach.ingest import Plan, Usable
from bodyhook_coach.profile import Profile
from bodyhook_coach.scores.reader import read_strain
from bodyhook_coach.store import Store

PROFILE = Profile(time_zone=BERLIN, sex="male", max_heart_rate=160)


def workout(start: datetime, minutes: int = 60) -> Usable:
    return usable(
        "workout",
        start,
        start + timedelta(minutes=minutes),
        activity="running",
        activity_code=37,
        duration_s=minutes * 60,
        time_zone=BERLIN,
    )


def heart_rates(start: datetime, minutes: int = 60, value: float = 120.0) -> list[Usable]:
    return [
        usable(
            "heart_rate",
            start + timedelta(minutes=m),
            start + timedelta(minutes=m),
            value=value,
            unit="count/min",
        )
        for m in range(0, minutes, 5)
    ]


def baseline(store: Store, heart_rate: float = 50.0) -> None:
    """The nights from 34 to 7 days before DAY. Each has a sleeping heart rate of `heart_rate`."""
    plan: list[Usable] = []
    for n in range(7, 35):
        plan += night_samples(DAY - timedelta(days=n), 4.6, heart_rate)
    store.save(Plan(usable=plan))


def hour_at_0_6(resting: float) -> float:
    f = (120 - resting) / (160 - resting)
    return 60 * f * 0.64 * math.exp(1.92 * f)


def test_strain_from_the_store_with_the_resting_heart_rate_of_the_baseline(settings):
    store = Store(settings.db_path)
    baseline(store)
    start = at(DAY, 10)
    store.save(Plan(usable=[workout(start), *heart_rates(start), workout(at(DAY - timedelta(days=3), 10))]))
    store.save(Plan(usable=heart_rates(at(DAY - timedelta(days=3), 10))))
    result = read_strain(store, DAY, PROFILE)
    assert result.reasons == ()
    assert (result.resting_heart_rate, result.resting_source) == (50.0, "baseline")
    assert result.strain == pytest.approx(hour_at_0_6(50.0))
    assert result.context.sum_7 == pytest.approx(2 * hour_at_0_6(50.0))
    assert result.skipped_samples == 0


def test_a_day_costs_one_query_for_the_workouts_and_one_for_each_workout_and_night(settings):
    store = Store(settings.db_path)
    baseline(store)
    start = at(DAY, 10)
    store.save(Plan(usable=[workout(start), *heart_rates(start), workout(at(DAY - timedelta(days=3), 10))]))
    spy = Spy(store)
    read_strain(store, DAY, PROFILE)
    # 1 workouts + 2 heart rate queries for the workouts + 1 sleep + 28 nights with a main sleep.
    assert len(spy.calls) == 1 + 2 + 1 + 28
    assert len(spy.of("workout")) == 1 and len(spy.of("sleep")) == 1
    assert len(spy.of("heart_rate")) == 2 + 28
    # Heart rate is read only inside a workout (1 hour) or a sleep (7 hours).
    for _, begin, end, _ in spy.of("heart_rate"):
        assert datetime.fromisoformat(end) - datetime.fromisoformat(begin) <= timedelta(
            hours=7, milliseconds=1
        )


def test_a_day_without_a_workout_costs_one_query(settings):
    store = Store(settings.db_path)
    baseline(store)
    spy = Spy(store)
    result = read_strain(store, DAY, PROFILE)
    assert len(spy.calls) == 1
    assert (result.strain, result.number, result.reasons) == (0.0, 0.0, ())


def test_the_profile_gives_the_resting_heart_rate_and_the_maximum_without_a_baseline(settings):
    store = Store(settings.db_path)
    start = at(DAY, 10)
    store.save(Plan(usable=[workout(start), *heart_rates(start)]))
    profile = Profile(time_zone=BERLIN, sex="male", year_of_birth=1990, resting_heart_rate=60)
    result = read_strain(store, DAY, profile)
    # Age 40: maximum 180. Fraction (120 - 60) / (180 - 60) = 0.5.
    assert (result.max_heart_rate, result.max_heart_rate_estimated) == (pytest.approx(180.0), True)
    assert result.resting_source == "profile"
    assert result.strain == pytest.approx(60 * 0.5 * 0.64 * math.exp(0.96))
    assert read_strain(store, DAY, Profile(time_zone=BERLIN)).reasons == (
        "no_max_heart_rate",
        "no_resting_heart_rate",
        "no_sex",
    )


def test_a_workout_over_midnight_in_the_zone_of_the_profile_belongs_to_its_start_day(settings):
    store = Store(settings.db_path)
    start = at(DAY, 22) + timedelta(minutes=30)  # 23:30 in Berlin (winter time), until 00:30
    profile = Profile(time_zone=BERLIN, sex="male", max_heart_rate=160, resting_heart_rate=60)
    store.save(Plan(usable=[workout(start), *heart_rates(start)]))
    assert read_strain(store, DAY, profile).strain == pytest.approx(hour_at_0_6(60.0))
    assert read_strain(store, DAY + timedelta(days=1), profile).strain == 0.0


def test_heart_rate_points_and_values_of_other_workouts_are_not_mixed(settings):
    store = Store(settings.db_path)
    start = at(DAY, 10)
    profile = Profile(time_zone=BERLIN, sex="male", max_heart_rate=160, resting_heart_rate=60)
    points = [{"offset_s": 60 * m, "value": 120.0} for m in range(0, 60, 5)]
    one = usable(
        "heart_rate", start, start + timedelta(minutes=60), value=120.0, unit="count/min", points=points
    )
    outside = usable(
        "heart_rate",
        start - timedelta(minutes=10),
        start - timedelta(minutes=5),
        value=190.0,
        unit="count/min",
    )
    store.save(Plan(usable=[workout(start), one, outside]))
    result = read_strain(store, DAY, profile)
    assert result.workouts[0].heart_rate_values == 12
    assert result.strain == pytest.approx(hour_at_0_6(60.0))


def test_the_last_point_of_a_sample_that_ends_at_the_start_of_the_workout_counts(settings):
    store = Store(settings.db_path)
    start = at(DAY, 10)
    profile = Profile(time_zone=BERLIN, sex="male", max_heart_rate=160, resting_heart_rate=60)
    before = usable(
        "heart_rate",
        start - timedelta(minutes=5),
        start,
        value=120.0,
        unit="count/min",
        points=[{"offset_s": 0, "value": 190.0}, {"offset_s": 300, "value": 120.0}],
    )
    store.save(Plan(usable=[workout(start), before, *heart_rates(start)[1:]]))
    result = read_strain(store, DAY, profile)
    assert result.workouts[0].heart_rate_values == 12
    assert result.strain == pytest.approx(hour_at_0_6(60.0))


def test_a_bad_row_is_skipped_and_counted(settings):
    store = Store(settings.db_path)
    start = at(DAY, 10)
    profile = Profile(time_zone=BERLIN, sex="male", max_heart_rate=160, resting_heart_rate=60)
    store.save(Plan(usable=[workout(start), *heart_rates(start)]))
    naive = {
        "type": "workout",
        "activity": "running",
        "start": "2030-03-15T10:00:00",
        "end": "2030-03-15T11:00:00",
    }
    insert_raw(store, "workout", start, start + timedelta(hours=1), json.dumps(naive))
    insert_raw(store, "workout", start, start + timedelta(hours=1), "not json")
    insert_raw(
        store,
        "heart_rate",
        start + timedelta(minutes=1),
        start + timedelta(minutes=2),
        json.dumps({"type": "heart_rate", "start": "x", "end": "y", "value": 100}),
    )
    bad_points = {
        "type": "heart_rate",
        "start": "2030-03-15T10:03:00.000Z",
        "end": "2030-03-15T10:04:00.000Z",
    }
    insert_raw(
        store,
        "heart_rate",
        start + timedelta(minutes=3),
        start + timedelta(minutes=4),
        json.dumps(bad_points | {"value": 100, "points": [{"offset_s": -5, "value": 100}]}),
    )
    result = read_strain(store, DAY, profile)
    assert result.skipped_samples == 4
    assert result.strain == pytest.approx(hour_at_0_6(60.0))


def test_the_nights_go_back_61_days_for_the_baseline_of_the_oldest_day_of_the_context(settings):
    store = Store(settings.db_path)
    oldest = DAY - timedelta(days=27)  # its baseline is the nights from 61 to 34 days before DAY
    plan: list[Usable] = []
    for n in range(48, 62):  # 14 nights, from 61 to 48 days before DAY: just enough
        plan += night_samples(DAY - timedelta(days=n), 4.6, 50.0)
    store.save(Plan(usable=plan))
    start = at(oldest, 10)
    store.save(Plan(usable=[workout(start), *heart_rates(start)]))
    profile = Profile(time_zone=BERLIN, sex="male", max_heart_rate=160, resting_heart_rate=60)
    result = read_strain(store, DAY, profile)
    # The day of the result has no workout. The oldest day is in the context with its own baseline:
    # resting 50, not 60 from the profile.
    assert result.context.days_with_value == 28
    assert result.context.mean_day == pytest.approx(hour_at_0_6(50.0) / 28)


def test_the_baseline_resting_heart_rate_uses_the_source_of_the_main_sleep_and_the_workout_uses_all(settings):
    from test_scores_reader_recovery import PHONE, phone_vitals

    store = Store(settings.db_path)
    baseline(store, 50.0)
    # A phone writes heart rate samples of 80 in each night of the baseline. They must not count.
    for n in range(7, 35):
        store.save(Plan(usable=phone_vitals(DAY - timedelta(days=n), 80.0, with_series=False)))
    start = at(DAY, 10)
    # The workout heart rate is written by two sources: the watch for 30 minutes, the phone for 30.
    watch = heart_rates(start, 30)
    phone = [
        usable(
            "heart_rate",
            start + timedelta(minutes=m),
            start + timedelta(minutes=m),
            value=120.0,
            unit="count/min",
            source=PHONE,
        )
        for m in range(30, 60, 5)
    ]
    store.save(Plan(usable=[workout(start), *watch, *phone]))
    result = read_strain(store, DAY, PROFILE)
    assert (result.resting_heart_rate, result.resting_source) == (50.0, "baseline")
    assert result.strain == pytest.approx(hour_at_0_6(50.0))  # the whole hour counts


def test_two_sources_that_record_the_same_workout_count_one_time(settings):
    from test_scores_reader_recovery import PHONE

    store = Store(settings.db_path)
    baseline(store, 50.0)
    start = at(DAY, 10)
    phone_workout = usable(
        "workout",
        start,
        start + timedelta(minutes=60),
        activity="running",
        activity_code=37,
        duration_s=3600,
        time_zone=BERLIN,
        source=PHONE,
    )
    store.save(Plan(usable=[workout(start), phone_workout, *heart_rates(start)]))
    result = read_strain(store, DAY, PROFILE)
    assert result.strain == pytest.approx(hour_at_0_6(50.0))
    assert len(result.workouts) == 1 and result.duplicates_ignored == 1
