"""The strain score, steps 1 to 6 of docs/scores/strain.md. The data is invented.

Numbers are worked out by hand. With resting 60 and maximum 160, a heart rate of 120 is the
fraction 0.6 of the reserve. One hour at that fraction gives, for men,
60 x 0.6 x 0.64 x e^(1.92 x 0.6) = 23.04 x e^1.152 = 72.9 and, for women,
60 x 0.6 x 0.86 x e^(1.67 x 0.6) = 30.96 x e^1.002 = 84.3.
"""

import math
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta

import pytest

from bodyhook_coach.scores.recovery import ALL_SOURCES, NightData, Reading
from bodyhook_coach.scores.sleep import Source
from bodyhook_coach.scores.strain import (
    STRAIN_FORMULA_VERSION,
    HeartRateSample,
    Workout,
    WorkoutData,
    heart_rate_values,
    max_heart_rate,
    number_from,
    resting_heart_rate,
    sex_coefficients,
    strain,
    trimp,
)

DAY = date(2030, 3, 15)
T0 = datetime(2030, 3, 15, 10, 0, tzinfo=UTC)
PROFILE = {"max_heart_rate": 160, "resting_heart_rate": 60, "sex": "male"}


def workout(start: datetime = T0, minutes: int = 60, activity: str = "running", zone: str | None = None):
    return Workout(start, start + timedelta(minutes=minutes), activity, zone)


def rates(w: Workout, value: float, every_minutes: int = 5) -> list[HeartRateSample]:
    """One sample at the start of each interval, from the start of the workout up to its end."""
    count = int((w.end - w.start).total_seconds() // 60 // every_minutes)
    return [
        HeartRateSample(
            w.start + timedelta(minutes=every_minutes * i),
            w.start + timedelta(minutes=every_minutes * i),
            value,
        )
        for i in range(count)
    ]


def hour(value: float = 120.0, start: datetime = T0, **kwargs) -> WorkoutData:
    w = workout(start, **kwargs)
    return WorkoutData(w, rates(w, value))


def run(workouts, nights=None, day: date = DAY, **profile):
    return strain(day, workouts, nights or {}, default_time_zone="UTC", **(PROFILE | profile))


def night(day: date, heart_rate: float) -> NightData:
    start = datetime.combine(day - timedelta(days=1), time(21, 0), tzinfo=UTC)
    readings = [
        Reading(start + timedelta(minutes=10 * i), start + timedelta(minutes=10 * i), heart_rate)
        for i in range(30)
    ]
    return NightData(start, start + timedelta(hours=8), heart_rates=readings, source=ALL_SOURCES)


def baseline_nights(day: date, heart_rate: float, count: int = 28) -> dict[date, NightData]:
    """Nights of the baseline of `day`: from 7 days before it, going back."""
    return {day - timedelta(days=7 + n): night(day - timedelta(days=7 + n), heart_rate) for n in range(count)}


# --- Step 3 --------------------------------------------------------------------------------------


def test_one_hour_at_a_fraction_of_0_6_for_men_by_hand():
    result = run([hour()])
    assert result.strain == pytest.approx(72.91, abs=0.01)
    assert result.formula_version == STRAIN_FORMULA_VERSION
    assert result.reasons == ()
    assert [w.heart_rate_values for w in result.workouts] == [12]


def test_the_same_hour_for_women_by_hand():
    assert run([hour()], sex="female").strain == pytest.approx(84.33, abs=0.01)


def test_the_sex_coefficients():
    assert sex_coefficients("male") == (0.64, 1.92)
    assert sex_coefficients("female") == (0.86, 1.67)
    assert sex_coefficients(None) is None


def test_the_time_of_a_value_is_the_time_to_the_next_value_with_a_cap_of_5_minutes():
    w = workout(minutes=60)
    # Values at minute 0, 2 and 30. Times: 2 minutes, 5 minutes (28 is capped), 5 minutes (30 to the end is capped).
    values = [(T0, 120.0), (T0 + timedelta(minutes=2), 120.0), (T0 + timedelta(minutes=30), 120.0)]
    one_minute = 0.6 * 0.64 * math.exp(1.92 * 0.6)
    assert trimp(values, w.end, 60, 160, (0.64, 1.92)) == pytest.approx((2 + 5 + 5) * one_minute)


def test_the_last_value_runs_to_the_end_of_the_workout():
    w = workout(minutes=3)
    one_minute = 0.6 * 0.64 * math.exp(1.92 * 0.6)
    assert trimp([(T0, 120.0)], w.end, 60, 160, (0.64, 1.92)) == pytest.approx(3 * one_minute)


def test_a_fraction_above_1_and_below_0_is_cut():
    above, below = 200.0, 40.0  # the maximum is 160, the resting heart rate is 60
    full = trimp([(T0, above)], workout(minutes=5).end, 60, 160, (0.64, 1.92))
    assert full == pytest.approx(5 * 1.0 * 0.64 * math.exp(1.92))
    assert trimp([(T0, below)], workout(minutes=5).end, 60, 160, (0.64, 1.92)) == 0.0
    # The maximum never rises from the workout: the 200 is used as 1.
    assert run([hour(200.0)]).max_heart_rate == 160.0


def test_values_are_only_those_inside_the_workout():
    w = workout(minutes=10)
    samples = [
        HeartRateSample(T0 - timedelta(minutes=1), T0 - timedelta(minutes=1), 100.0),  # before
        HeartRateSample(T0, T0, 101.0),  # the first moment: counts
        HeartRateSample(w.end - timedelta(seconds=1), w.end, 102.0),
        HeartRateSample(w.end, w.end, 103.0),  # the end: does not count
    ]
    assert [v for _, v in heart_rate_values(samples, w)] == [101.0, 102.0]


def test_a_sample_with_points_gives_one_value_for_each_point():
    w = workout(minutes=10)
    sample = HeartRateSample(T0, T0 + timedelta(seconds=15), 101.0, ((0, 96.0), (5, 101.0), (10, 106.0)))
    assert heart_rate_values([sample], w) == [
        (T0, 96.0),
        (T0 + timedelta(seconds=5), 101.0),
        (T0 + timedelta(seconds=10), 106.0),
    ]


def test_values_of_two_sources_are_ordered_together():
    w = workout(minutes=10)
    a = HeartRateSample(T0 + timedelta(minutes=1), T0 + timedelta(minutes=1), 100.0)
    b = HeartRateSample(T0, T0, 90.0)
    assert [v for _, v in heart_rate_values([a, b], w)] == [90.0, 100.0]


# --- Step 1 --------------------------------------------------------------------------------------


def test_maximum_heart_rate_from_the_profile_is_not_an_estimate():
    assert max_heart_rate(185, 1990, DAY) == (max_heart_rate(185, None, DAY))
    assert max_heart_rate(185, 1990, DAY).value == 185.0
    assert max_heart_rate(185, 1990, DAY).estimated is False


def test_maximum_heart_rate_from_the_age():
    # 2030 - 1990 = 40. 208 - 0.7 x 40 = 180.
    value = max_heart_rate(None, 1990, DAY)
    assert (value.value, value.estimated) == (pytest.approx(180.0), True)
    assert max_heart_rate(None, 1990, date(2031, 1, 1)).value == pytest.approx(179.3)  # the age is the year


def test_the_age_in_the_year_of_birth_is_0():
    assert max_heart_rate(None, 2030, DAY).value == pytest.approx(208.0)


def test_no_maximum_heart_rate_without_profile_value_and_year_of_birth():
    assert max_heart_rate(None, None, DAY) is None
    assert max_heart_rate(None, 2031, DAY) is None  # born after the day


def test_the_result_says_that_the_maximum_is_an_estimate():
    result = run([hour()], max_heart_rate=None, year_of_birth=1990)
    assert (result.max_heart_rate, result.max_heart_rate_estimated) == (pytest.approx(180.0), True)
    # (120 - 60) / (180 - 60) = 0.5
    assert result.strain == pytest.approx(60 * 0.5 * 0.64 * math.exp(0.96))
    assert run([hour()]).max_heart_rate_estimated is False


def test_no_maximum_heart_rate_gives_no_result():
    result = run([hour()], max_heart_rate=None)
    assert (result.number, result.strain, result.reasons) == (None, None, ("no_max_heart_rate",))


# --- Step 2 --------------------------------------------------------------------------------------


def test_resting_heart_rate_from_the_baseline_comes_before_the_profile():
    nights = baseline_nights(DAY, 50.0)
    assert resting_heart_rate(nights, DAY, 60) == (50.0, "baseline")
    result = run([hour()], nights)
    # (120 - 50) / (160 - 50) = 0.636...
    f = 70 / 110
    assert (result.resting_heart_rate, result.resting_source) == (50.0, "baseline")
    assert result.strain == pytest.approx(60 * f * 0.64 * math.exp(1.92 * f))


def test_the_baseline_needs_14_nights_and_does_not_use_the_week():
    assert resting_heart_rate(baseline_nights(DAY, 50.0, 14), DAY, 60) == (50.0, "baseline")
    assert resting_heart_rate(baseline_nights(DAY, 50.0, 13), DAY, 60) == (60.0, "profile")
    week = {DAY - timedelta(days=n): night(DAY - timedelta(days=n), 50.0) for n in range(7)}
    assert resting_heart_rate(week, DAY, 60) == (60.0, "profile")  # the last 7 nights are not the baseline


def test_resting_heart_rate_from_the_profile_and_none():
    assert resting_heart_rate({}, DAY, 62) == (62.0, "profile")
    assert resting_heart_rate({}, DAY, None) is None
    result = run([hour()], resting_heart_rate=None)
    assert (result.number, result.reasons) == (None, ("no_resting_heart_rate",))


def test_a_night_with_fewer_than_30_heart_rate_samples_is_not_in_the_baseline():
    nights = baseline_nights(DAY, 50.0, 14)
    thin = night(DAY - timedelta(days=7), 50.0)
    nights[DAY - timedelta(days=7)] = NightData(
        thin.start, thin.end, heart_rates=thin.heart_rates[:29], source=ALL_SOURCES
    )
    assert resting_heart_rate(nights, DAY, 60) == (60.0, "profile")


def test_the_resting_heart_rate_must_be_below_the_maximum():
    result = run([hour()], resting_heart_rate=160)
    assert (result.number, result.reasons) == (None, ("heart_rate_range_invalid",))


# --- Missing data --------------------------------------------------------------------------------


def test_no_sex_gives_no_number_and_the_reason():
    result = run([hour()], sex=None)
    assert (result.number, result.strain, result.reasons) == (None, None, ("no_sex",))
    assert [w.trimp for w in result.workouts] == [None]


def test_all_reasons_are_named_together():
    result = run([hour()], sex=None, max_heart_rate=None, resting_heart_rate=None)
    assert result.reasons == ("no_max_heart_rate", "no_resting_heart_rate", "no_sex")


def test_a_day_without_a_workout_has_strain_0_and_needs_no_profile_value():
    result = run([], sex=None, max_heart_rate=None, resting_heart_rate=None)
    assert (result.strain, result.number, result.reasons) == (0.0, 0.0, ())
    assert result.workouts == ()


def test_a_workout_without_heart_rate_is_marked_and_the_other_workouts_count():
    w = workout(T0 - timedelta(hours=4), minutes=30)
    result = run([WorkoutData(w, []), hour()])
    assert result.reasons == ("workout_without_heart_rate",)
    assert result.strain == pytest.approx(72.91, abs=0.01)
    assert result.number == pytest.approx(number_from(result.strain))
    assert [load.trimp is None for load in result.workouts] == [True, False]


def test_a_day_with_workouts_but_none_with_heart_rate_has_no_value_and_not_0():
    result = run([WorkoutData(workout(), [])])
    assert (result.number, result.strain, result.reasons) == (None, None, ("workout_without_heart_rate",))


# --- Step 4 --------------------------------------------------------------------------------------


def test_two_workouts_on_one_day_add_up():
    one = hour(120.0, T0 - timedelta(hours=5), minutes=30)
    two = hour(140.0, T0)
    f1, f2 = 0.6, 0.8
    expected = 30 * f1 * 0.64 * math.exp(1.92 * f1) + 60 * f2 * 0.64 * math.exp(1.92 * f2)
    assert run([one, two]).strain == pytest.approx(expected)


def test_a_workout_that_crosses_midnight_belongs_to_the_day_it_starts():
    start = datetime(2030, 3, 15, 22, 30, tzinfo=UTC)  # 23:30 in Berlin, the day ends at 00:00
    crossing = hour(120.0, start)
    for day, expected in ((DAY, 72.91), (DAY + timedelta(days=1), 0.0)):
        result = strain(
            day,
            [crossing],
            {},
            default_time_zone="Europe/Berlin",
            **PROFILE,
        )
        assert result.strain == pytest.approx(expected, abs=0.01)


def test_the_day_follows_the_time_zone_of_the_workout():
    # 23:30 UTC is already the next day in Berlin (winter time in March 2030 before the 31st).
    start = datetime(2030, 3, 15, 23, 30, tzinfo=UTC)
    w = workout(start, 60, zone="Europe/Berlin")
    data = WorkoutData(w, rates(w, 120.0))
    assert strain(DAY, [data], {}, default_time_zone="UTC", **PROFILE).strain == 0.0
    assert strain(DAY + timedelta(days=1), [data], {}, default_time_zone="UTC", **PROFILE).strain > 70


def test_workouts_of_other_days_do_not_count_for_the_day():
    other = hour(120.0, T0 - timedelta(days=1))
    result = run([other, hour(140.0)])
    assert len(result.workouts) == 1


# --- Step 6 --------------------------------------------------------------------------------------


@pytest.mark.parametrize("value, expected", [(17, 16), (73, 52), (167, 81), (300, 95), (0, 0)])
def test_the_curve_table_of_the_document(value, expected):
    assert round(number_from(value)) == expected


def test_the_number_of_the_day():
    result = run([hour()])
    assert result.number == pytest.approx(100 * (1 - math.exp(-result.strain / 100)))
    assert round(result.number) == 52


# --- Limits --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "activity, hint",
    [
        ("traditional_strength_training", True),
        ("functional_strength_training", True),
        ("running", False),
        ("cycling", False),
    ],
)
def test_a_strength_workout_has_a_hint(activity, hint):
    result = run([hour(activity=activity)])
    assert result.workouts[0].strength_hint is hint
    assert result.hints == (("strength_workout_heart_rate",) if hint else ())


# --- Step 5 --------------------------------------------------------------------------------------


def test_the_context_describes_the_last_28_days_without_a_ratio():
    # Two hours-at-0.6 (72.9 each) on the day and on 3 days before, one on day 20 before.
    workouts = [hour(120.0, T0 - timedelta(days=n)) for n in (0, 3, 20)]
    ctx = run(workouts).context
    each = 72.91
    assert ctx.days_with_value == 28 and ctx.days_without_value == 0
    assert ctx.mean_day == pytest.approx(3 * each / 28, abs=0.01)
    assert ctx.sum_7 == pytest.approx(2 * each, abs=0.02)
    assert ctx.mean_week == pytest.approx(3 * each / 4, abs=0.02)  # the mean week of the 28 days
    assert not hasattr(ctx, "ratio")


def test_a_day_without_a_result_is_not_in_the_context():
    broken = WorkoutData(workout(T0 - timedelta(days=2)), [])  # a workout without heart rate: no value
    ctx = run([hour(), broken]).context
    assert (ctx.days_with_value, ctx.days_without_value) == (27, 1)


def test_the_context_uses_the_baseline_of_each_day():
    # `nights` holds the nights from 34 to 7 days before the day (resting 50). The baseline of a
    # day 10 days earlier has 18 of its nights there (from 34 to 17 days before the day), so it
    # uses 50 as well. The baseline of a day 20 days earlier has 8 nights, so that day falls back
    # to the resting heart rate of the profile (60).
    nights = baseline_nights(DAY, 50.0)
    ten, twenty = T0 - timedelta(days=10), T0 - timedelta(days=20)
    result = run([hour(), hour(120.0, ten), hour(120.0, twenty)], nights)
    at_50 = 60 * (70 / 110) * 0.64 * math.exp(1.92 * 70 / 110)
    at_60 = 60 * 0.6 * 0.64 * math.exp(1.92 * 0.6)
    assert result.resting_heart_rate == 50.0
    assert result.context.sum_7 == pytest.approx(at_50)
    assert result.context.mean_day == pytest.approx((2 * at_50 + at_60) / 28)


def test_the_resting_heart_rate_of_the_baseline_uses_only_the_source_of_the_main_sleep():
    # Each night: 30 samples of 50 from the watch (main sleep) and 30 of 80 from the phone. Over both
    # sources the mean would be 65 and the night would count 60 samples.
    watch, phone = Source("com.example.watch", "Watch0,0"), Source("com.example.phone", "iPhone0,0")
    nights = {}
    for d, n in baseline_nights(DAY, 50.0).items():
        mine = [replace(r, source=watch) for r in n.heart_rates]
        other = [replace(r, value=80.0, source=phone) for r in n.heart_rates]
        nights[d] = NightData(n.start, n.end, heart_rates=[*mine, *other], source=watch)
    assert resting_heart_rate(nights, DAY, 60) == (50.0, "baseline")
    # The main sleep source has no heart rate: the night has no value, no fall back to the phone.
    silent = {
        d: replace(n, heart_rates=[r for r in n.heart_rates if r.source == phone]) for d, n in nights.items()
    }
    assert resting_heart_rate(silent, DAY, 60) == (60.0, "profile")


# --- Workouts that overlap (docs/scores/strain.md, step 4) ---------------------------------------

APP_A, APP_B, APP_C = Source("com.example.a"), Source("com.example.b"), Source("com.example.c")


def tagged(source: Source, start: datetime = T0, minutes: int = 60, value: float | None = 120.0):
    """A workout of `source`, with a heart rate every 5 minutes (or none if `value` is None)."""
    w = replace(workout(start, minutes=minutes), source=source)
    return WorkoutData(w, rates(w, value) if value is not None else [])


ONE_HOUR = 60 * 0.6 * 0.64 * math.exp(1.92 * 0.6)  # 72.9, worked out at the top of this file


def test_two_sources_with_the_same_ride_count_one_time():
    result = run([tagged(APP_A), tagged(APP_B)])
    assert result.strain == pytest.approx(ONE_HOUR)
    assert result.strain == pytest.approx(run([hour()]).strain)  # the value of the single workout
    assert len(result.workouts) == 1 and result.duplicates_ignored == 1


def test_the_workout_with_heart_rate_counts_and_the_one_without_is_ignored():
    for pair in ([tagged(APP_A, value=None), tagged(APP_B)], [tagged(APP_B), tagged(APP_A, value=None)]):
        result = run(pair)
        assert result.strain == pytest.approx(ONE_HOUR)
        assert result.reasons == ()  # the dropped workout is not "a workout without heart rate"
        assert result.duplicates_ignored == 1


def test_a_workout_with_heart_rate_wins_even_if_the_other_is_longer():
    short = tagged(APP_A, minutes=30)
    long_without = tagged(APP_B, minutes=90, value=None)
    result = run([long_without, short])
    assert [w.end - w.start for w in result.workouts] == [timedelta(minutes=30)]


def test_if_both_have_heart_rate_the_longer_workout_counts():
    short, long = tagged(APP_A, minutes=30), tagged(APP_B, minutes=60)
    result = run([short, long])
    assert [w.end - w.start for w in result.workouts] == [timedelta(minutes=60)]
    assert result.strain == pytest.approx(ONE_HOUR)


def test_if_both_are_equal_the_name_of_the_source_decides_and_the_input_order_does_not():
    a, b = tagged(APP_A), tagged(APP_B)
    first, second = run([a, b]), run([b, a])
    assert first.strain == second.strain == pytest.approx(ONE_HOUR)
    # Heart rate values tell which one was kept: give each source a different value.
    low, high = tagged(APP_A, value=100.0), tagged(APP_B, value=140.0)
    assert run([low, high]).strain == run([high, low]).strain == pytest.approx(run([low]).strain)


def test_two_workouts_of_the_same_source_both_count_also_if_they_overlap():
    first = tagged(APP_A)
    second = tagged(APP_A, start=T0 + timedelta(minutes=30))
    result = run([first, second])
    assert len(result.workouts) == 2 and result.duplicates_ignored == 0
    assert result.strain == pytest.approx(2 * ONE_HOUR)


def test_workouts_without_a_source_count_as_one_source():
    result = run([hour(), hour(start=T0 + timedelta(minutes=30))])
    assert len(result.workouts) == 2 and result.duplicates_ignored == 0


def test_a_chain_of_three_a_dropped_workout_does_not_drop_the_next_one():
    # A 10:00-11:00 (source A), B 10:30-11:30 (source B), C 11:15-12:15 (source C). All equal in
    # length and with heart rate. A is first by start. B overlaps A and is dropped. C overlaps
    # only B, which is dropped, so C stays.
    a = tagged(APP_A)
    b = tagged(APP_B, start=T0 + timedelta(minutes=30))
    c = tagged(APP_C, start=T0 + timedelta(minutes=75))
    for order in ([a, b, c], [c, b, a], [b, c, a]):
        result = run(order)
        assert [w.start for w in result.workouts] == [T0, T0 + timedelta(minutes=75)]
        assert result.duplicates_ignored == 1
        assert result.strain == pytest.approx(2 * ONE_HOUR)


def test_a_chain_where_the_middle_workout_is_the_longest_keeps_only_the_middle():
    a = tagged(APP_A, minutes=30)  # 10:00-10:30
    b = tagged(APP_B, start=T0 + timedelta(minutes=20), minutes=120)  # 10:20-12:20
    c = tagged(APP_C, start=T0 + timedelta(minutes=110), minutes=30)  # 11:50-12:20
    result = run([a, b, c])
    assert [w.start for w in result.workouts] == [T0 + timedelta(minutes=20)]
    assert result.duplicates_ignored == 2


def test_workouts_that_only_touch_do_not_overlap():
    first = tagged(APP_A)
    second = tagged(APP_B, start=T0 + timedelta(minutes=60))
    result = run([first, second])
    assert len(result.workouts) == 2 and result.duplicates_ignored == 0
    assert result.strain == pytest.approx(2 * ONE_HOUR)


def test_workouts_that_overlap_across_midnight_use_the_start_of_the_kept_workout():
    late = datetime(2030, 3, 14, 23, 30, tzinfo=UTC)
    first = tagged(APP_A, start=late, minutes=60)  # 23:30 on the 14th to 00:30
    second = tagged(APP_B, start=late + timedelta(minutes=40), minutes=60)  # 00:10 to 01:10 on the 15th
    # Equal length and heart rate: the earlier start (the 14th) is kept.
    on_14th = run([first, second], day=date(2030, 3, 14))
    on_15th = run([first, second], day=DAY)
    assert on_14th.strain == pytest.approx(ONE_HOUR) and on_14th.duplicates_ignored == 0
    assert on_15th.strain == 0.0 and on_15th.duplicates_ignored == 1  # the workout of the 15th lost
    # If the later workout is longer, it wins and the day moves to the 15th.
    longer = tagged(APP_B, start=late + timedelta(minutes=40), minutes=90)
    assert run([first, longer], day=date(2030, 3, 14)).strain == 0.0
    assert run([first, longer], day=date(2030, 3, 14)).duplicates_ignored == 1
    assert run([first, longer], day=DAY).strain > 0


def test_the_context_of_28_days_uses_the_same_rule():
    # On each of the days 3 and 10 before, two sources record the same hour.
    workouts = [tagged(source, T0 - timedelta(days=n)) for n in (3, 10) for source in (APP_A, APP_B)] + [
        tagged(APP_A)
    ]
    result = run(workouts)
    assert result.context.sum_7 == pytest.approx(2 * ONE_HOUR)
    assert result.context.mean_day == pytest.approx(3 * ONE_HOUR / 28)
    assert result.duplicates_ignored == 0  # the day itself has none; the count is for the day


def test_duplicates_ignored_counts_only_the_workouts_of_the_day():
    workouts = [tagged(APP_A, T0 - timedelta(days=2)), tagged(APP_B, T0 - timedelta(days=2)), tagged(APP_A)]
    assert run(workouts).duplicates_ignored == 0
    assert run(workouts, day=DAY - timedelta(days=2)).duplicates_ignored == 1


def test_if_heart_rate_and_length_are_equal_the_earlier_start_decides_before_the_source_name():
    early = tagged(APP_B, value=100.0)  # 10:00, the name sorts last
    late = tagged(APP_A, start=T0 + timedelta(minutes=30), value=140.0)
    expected = run([early]).strain
    assert run([early, late]).strain == run([late, early]).strain == pytest.approx(expected)
