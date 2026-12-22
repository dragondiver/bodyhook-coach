"""The recovery score, steps 1 to 8 of docs/scores/recovery.md. The data is invented.

Numbers are worked out by hand in the tests. The helpers build samples whose result is known:
a series with intervals that alternate between 800 ms and 800 ms + x has RMSSD x.
"""

import math
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta

import pytest

from bodyhook_coach.scores.recovery import (
    ALL_SOURCES,
    RECOVERY_FORMULA_VERSION,
    HeartbeatSeries,
    NightData,
    Reading,
    _AllSources,
    _has_no_value,
    measure,
    night_heart_rate,
    night_hrv,
    number_from,
    recovery,
    rmssd,
)
from bodyhook_coach.scores.sleep import Source

DAY = date(2030, 3, 31)
T0 = datetime(2030, 3, 30, 22, 0, tzinfo=UTC)


def beats_from(intervals_ms: list[float]) -> tuple[float, ...]:
    beats = [0.0]
    for interval in intervals_ms:
        beats.append(beats[-1] + interval / 1000.0)
    return tuple(beats)


def series(intervals_ms: list[float], gaps: tuple[int, ...] = (), start: datetime = T0) -> HeartbeatSeries:
    return HeartbeatSeries(start, beats_from(intervals_ms), gaps)


def alternating(x: float, pairs: int = 20) -> list[float]:
    """Intervals 800, 800 + x, 800, ...: each difference is x, so RMSSD is x."""
    return [800.0, 800.0 + x] * pairs


def night(
    day: date,
    ln_rmssd: float | None = None,
    heart_rate: float | None = None,
    respiratory: float | None = None,
    temperature: float | None = None,
) -> NightData:
    """A night that ends on `day`, from 21:00 to 05:00 UTC. Night values as given (None: no samples)."""
    start = datetime.combine(day - timedelta(days=1), time(21, 0), tzinfo=UTC)
    end = datetime.combine(day, time(5, 0), tzinfo=UTC)
    two = (
        [series(alternating(math.exp(ln_rmssd)), start=start + timedelta(hours=h)) for h in (1, 3)]
        if ln_rmssd is not None
        else []
    )
    hr = (
        [
            Reading(start + timedelta(minutes=10 * i), start + timedelta(minutes=10 * i), heart_rate)
            for i in range(30)
        ]
        if heart_rate is not None
        else []
    )
    resp = [Reading(start + timedelta(hours=1), end, respiratory)] if respiratory is not None else []
    temp = [Reading(start, end, temperature)] if temperature is not None else []
    return NightData(start, end, two, hr, resp, temp, source=ALL_SOURCES)


# Deviations of the 28 baseline nights: six at +d, six at -d, sixteen at 0. Mean 0. The sum of
# squares is 12 d^2, so the sample standard deviation is d * sqrt(12 / 27) = 2d / 3.
PATTERN = [1] * 6 + [-1] * 6 + [0] * 16


def baseline_days(day: date) -> list[date]:
    return [day - timedelta(days=7 + n) for n in range(28)]


def week_days(day: date) -> list[date]:
    return [day - timedelta(days=n) for n in range(7)]


def values(day: date, base: float, d: float, week: float | None, week_nights: int = 7, base_nights: int = 28):
    """Night values by day. Baseline: base + pattern * d, SD = 2d/3. Week: all `week`."""
    result: dict[date, float | None] = {}
    for deviation, when in list(zip(PATTERN, baseline_days(day), strict=True))[:base_nights]:
        result[when] = base + deviation * d
    for when in week_days(day)[:week_nights]:
        result[when] = week
    return result


# --- Step 1 --------------------------------------------------------------------------------------


def test_rmssd_by_hand():
    # Intervals 800, 810, 790, 800 ms. Differences 10, -20, 10. Squares 100, 400, 100. Mean 200.
    assert rmssd(series([800, 810, 790, 800])) == pytest.approx(math.sqrt(200))


def test_rmssd_has_no_interval_across_a_gap():
    # Beats 0, .8, 1.62 | gap | 2.52, 3.31, 4.11. Intervals 800, 820, (900 across the gap), 790, 800.
    # Pairs without the gap: (800, 820) -> 400 and (790, 800) -> 100. Mean 250.
    # The interval of 900 ms is in range and within 20 % of 820, so only the gap removes it.
    s = HeartbeatSeries(T0, (0.0, 0.8, 1.62, 2.52, 3.31, 4.11), (3,))
    assert rmssd(s) == pytest.approx(math.sqrt(250))
    # The same beats without the gap use the 900 ms interval: pairs 400, 6400, 12100, 100.
    assert rmssd(HeartbeatSeries(T0, s.beats, ())) == pytest.approx(math.sqrt((400 + 6400 + 12100 + 100) / 4))


def test_interval_below_300_and_above_2000_is_removed_and_the_limits_stay():
    assert rmssd(series([330, 300])) == pytest.approx(30)  # 300 ms stays: pair (330, 300)
    assert rmssd(series([330, 299])) is None  # 299 ms goes: no pair is left
    assert rmssd(series([1800, 2000])) == pytest.approx(200)  # 2000 ms stays
    assert rmssd(series([1800, 2001])) is None  # 2001 ms goes (and 1800 has no neighbor)


def test_interval_more_than_20_percent_different_from_the_interval_before_is_removed():
    assert rmssd(series([1000, 1200])) == pytest.approx(200)  # exactly 20 %: stays
    assert rmssd(series([1000, 1201])) is None  # more than 20 %: goes
    assert rmssd(series([1000, 800])) == pytest.approx(200)  # 20 % of the interval before: stays
    assert rmssd(series([1000, 799])) is None


def test_the_interval_before_is_the_one_as_recorded_even_if_that_was_removed():
    # Intervals 800, 810, 250, 800, 790, 800. 250 is out of range. The 800 after it differs from
    # 250 by far more than 20 %, so it goes too. Left: 800, 810 and 790, 800. Pairs: 100 and 100.
    assert rmssd(series([800, 810, 250, 800, 790, 800])) == pytest.approx(10)


def test_a_difference_across_a_removed_interval_is_not_used():
    # 800, 1000 (25 % from 800: removed), 800 (20 % from 1000: stays), 810. Only (800, 810) is a pair.
    assert rmssd(series([800, 1000, 800, 810])) == pytest.approx(10)


def test_all_intervals_filtered_out_gives_none():
    assert rmssd(series([250, 250, 250])) is None
    assert rmssd(series([])) is None
    assert rmssd(series([800])) is None  # one interval has no difference
    assert rmssd(series([800, 800, 800])) is None  # RMSSD 0 has no logarithm


# --- Steps 2 and 3 -------------------------------------------------------------------------------


def test_night_value_is_the_mean_of_the_natural_logarithms():
    # RMSSD 10 and 100: (ln 10 + ln 100) / 2 = 1.5 ln 10 = 3.4538776
    n = NightData(
        T0,
        T0 + timedelta(hours=8),
        [
            series(alternating(10), start=T0 + timedelta(hours=1)),
            series(alternating(100), start=T0 + timedelta(hours=2)),
        ],
        source=ALL_SOURCES,
    )
    assert night_hrv(n) == pytest.approx(1.5 * math.log(10))


def test_a_night_with_one_series_has_no_value():
    n = NightData(
        T0,
        T0 + timedelta(hours=8),
        [series(alternating(10), start=T0 + timedelta(hours=1))],
        source=ALL_SOURCES,
    )
    assert night_hrv(n) is None
    # A second series without a result does not count as a series.
    junk = series([250, 250, 250], start=T0 + timedelta(hours=2))
    assert night_hrv(NightData(n.start, n.end, [*n.series, junk], source=ALL_SOURCES)) is None


def test_series_outside_the_main_sleep_do_not_count():
    two = [
        series(alternating(10), start=T0 + timedelta(hours=1)),
        series(alternating(10), start=T0 - timedelta(minutes=1)),
    ]
    assert night_hrv(NightData(T0, T0 + timedelta(hours=8), two, source=ALL_SOURCES)) is None
    assert (
        night_hrv(NightData(T0 - timedelta(minutes=1), T0 + timedelta(hours=8), two, source=ALL_SOURCES))
        is not None
    )


def test_sleeping_heart_rate_needs_30_samples_inside_the_sleep():
    def readings(n: int, value: float = 60.0, shift: timedelta = timedelta(0)):
        return [
            Reading(T0 + shift + timedelta(minutes=i), T0 + shift + timedelta(minutes=i), value)
            for i in range(n)
        ]

    end = T0 + timedelta(hours=8)
    assert night_heart_rate(NightData(T0, end, heart_rates=readings(29), source=ALL_SOURCES)) is None
    assert night_heart_rate(NightData(T0, end, heart_rates=readings(30), source=ALL_SOURCES)) == 60.0
    # 20 samples of 50 and 10 of 80 inside, and a sample of 200 before the sleep that does not count.
    mixed = (
        readings(20, 50.0)
        + readings(10, 80.0, timedelta(minutes=30))
        + [Reading(T0 - timedelta(minutes=1), T0, 200.0)]
    )
    assert night_heart_rate(NightData(T0, end, heart_rates=mixed, source=ALL_SOURCES)) == pytest.approx(
        (20 * 50 + 10 * 80) / 30
    )


def test_a_series_at_the_end_of_the_main_sleep_does_not_belong_to_it():
    end = T0 + timedelta(hours=8)
    two = [series(alternating(10), start=T0), series(alternating(10), start=end)]
    assert (
        night_hrv(NightData(T0, end, two, source=ALL_SOURCES)) is None
    )  # the second one starts when the sleep ends
    assert night_hrv(NightData(T0, end + timedelta(milliseconds=1), two, source=ALL_SOURCES)) is not None


# --- Steps 4 to 6 --------------------------------------------------------------------------------


def test_baseline_and_normal_range_by_hand():
    # Baseline 50 +- 3 (six and six) and sixteen at 50: sum of squares 12 * 9 = 108, / 27 = 4, SD 2.
    # Normal range 50 +- 1 = 49 to 51. The week has 7 nights at 50.5.
    m = measure(values(DAY, 50.0, 3.0, 50.5), DAY)
    assert m.baseline_mean == pytest.approx(50.0)
    assert m.baseline_sd == pytest.approx(2.0)
    assert (m.low, m.high) == (pytest.approx(49.0), pytest.approx(51.0))
    assert m.mean_7 == pytest.approx(50.5)
    assert m.rating == "in"
    assert m.reason is None
    assert (m.nights_7, m.baseline_nights) == (7, 28)


def test_rating_below_in_above_with_the_limits_in():
    assert measure(values(DAY, 50.0, 3.0, 51.0), DAY).rating == "in"  # on the upper limit
    assert measure(values(DAY, 50.0, 3.0, 49.0), DAY).rating == "in"  # on the lower limit
    assert measure(values(DAY, 50.0, 3.0, 51.5), DAY).rating == "above"
    assert measure(values(DAY, 50.0, 3.0, 48.5), DAY).rating == "below"


def test_mean_of_the_week_needs_5_nights():
    four = measure(values(DAY, 50.0, 3.0, 52.0, week_nights=4), DAY)
    assert (four.nights_7, four.mean_7, four.rating, four.z, four.reason) == (
        4,
        None,
        None,
        None,
        "too_few_nights",
    )
    five = measure(values(DAY, 50.0, 3.0, 52.0, week_nights=5), DAY)
    assert (five.nights_7, five.mean_7) == (5, 52.0)
    assert five.rating == "above"


def test_the_week_and_the_baseline_do_not_overlap():
    # The night of day - 7 is the first baseline night, the night of day - 6 the first of the week.
    v = {DAY - timedelta(days=6): 100.0}
    assert measure(v, DAY).nights_7 == 1 and measure(v, DAY).baseline_nights == 0
    v = {DAY - timedelta(days=7): 100.0}
    assert measure(v, DAY).nights_7 == 0 and measure(v, DAY).baseline_nights == 1
    v = {DAY - timedelta(days=34): 100.0}  # the last night of the baseline
    assert measure(v, DAY).baseline_nights == 1
    v = {DAY - timedelta(days=35): 100.0}  # too old
    assert measure(v, DAY).baseline_nights == 0
    assert measure({DAY + timedelta(days=1): 100.0}, DAY).nights_7 == 0  # later than the day


def test_baseline_needs_14_nights():
    thirteen = measure(values(DAY, 50.0, 3.0, 50.0, base_nights=13), DAY)
    assert (thirteen.baseline_nights, thirteen.rating, thirteen.z, thirteen.reason) == (
        13,
        None,
        None,
        "no_baseline",
    )
    assert thirteen.mean_7 == 50.0  # the measurement stays
    fourteen = measure(values(DAY, 50.0, 3.0, 50.0, base_nights=14), DAY)
    assert fourteen.baseline_nights == 14
    assert fourteen.reason is None


# --- Step 7 --------------------------------------------------------------------------------------


def test_z_by_hand():
    # (53 - 50) / 2 = 1.5
    assert measure(values(DAY, 50.0, 3.0, 53.0), DAY).z == pytest.approx(1.5)


def test_number_is_50_plus_50_z_with_a_clamp():
    assert number_from([0.0]) == 50.0
    assert number_from([0.5]) == 75.0
    assert number_from([0.5, 1.5]) == 100.0  # mean 1.0: 100 exactly
    assert number_from([1.5]) == 100.0  # 125 clamped
    assert number_from([-1.0]) == 0.0  # exactly 0
    assert number_from([-2.0]) == 0.0  # -50 clamped
    assert number_from([1.0, -0.5]) == pytest.approx(62.5)  # mean 0.25


def both(day: date, hrv_week: float = 4.65, hr_week: float = 58.5) -> dict[date, NightData | None]:
    """HRV: baseline ln RMSSD 4.6 +- 0.3, SD 0.2. Sleeping heart rate: baseline 60 +- 3, SD 2."""
    hrv_v = values(day, 4.6, 0.3, hrv_week)
    hr_v = values(day, 60.0, 3.0, hr_week)
    return {d: night(d, ln_rmssd=hrv_v[d], heart_rate=hr_v[d]) for d in hrv_v}


def test_recovery_with_both_measurements():
    result = recovery(DAY, both(DAY))
    # HRV: z = (4.65 - 4.6) / 0.2 = 0.25. Heart rate: z = (58.5 - 60) / 2 = -0.75, sign changed: 0.75.
    # Mean z = 0.5. Number = 75.
    assert result.number == pytest.approx(75.0)
    assert result.reason is None
    assert result.formula_version == RECOVERY_FORMULA_VERSION
    assert result.hrv.z == pytest.approx(0.25)
    assert result.heart_rate.z == pytest.approx(-0.75)
    assert result.hrv.rating == "in"  # range 4.5 to 4.7
    assert result.heart_rate.rating == "below"  # range 59 to 61
    assert result.hrv.night_value == pytest.approx(4.65)
    assert result.heart_rate.night_value == pytest.approx(58.5)


def test_a_higher_sleeping_heart_rate_gives_a_lower_number():
    low = recovery(DAY, both(DAY, hr_week=58.5)).number
    high = recovery(DAY, both(DAY, hr_week=61.5)).number
    # z of the heart rate +0.75, sign changed: -0.75. Mean z of 0.25 and -0.75 = -0.25. Number 37.5.
    assert high == pytest.approx(37.5)
    assert low > high


def test_number_is_clamped_in_recovery():
    assert recovery(DAY, both(DAY, hrv_week=5.5, hr_week=50.0)).number == 100.0
    assert recovery(DAY, both(DAY, hrv_week=3.0, hr_week=70.0)).number == 0.0


def test_only_the_heart_rate_is_available():
    nights = {d: night(d, heart_rate=h) for d, h in values(DAY, 60.0, 3.0, 58.5).items()}
    result = recovery(DAY, nights)
    assert result.number == pytest.approx(50 + 50 * 0.75)  # z -0.75, sign changed
    assert result.reason == "no_heartbeat_series"
    assert result.hrv.nights_7 == 0 and result.hrv.reason == "no_baseline"
    assert result.heart_rate.rating == "below"


def test_only_the_hrv_is_available():
    nights = {d: night(d, ln_rmssd=v) for d, v in values(DAY, 4.6, 0.3, 4.65).items()}
    result = recovery(DAY, nights)
    assert result.number == pytest.approx(62.5)  # z 0.25
    assert result.reason == "no_sleeping_heart_rate"


def test_no_baseline_gives_the_measurements_and_the_nights_but_no_number():
    nights = both(DAY)
    for d in baseline_days(DAY)[13:]:  # 13 nights of the baseline are left
        del nights[d]
    result = recovery(DAY, nights)
    assert (result.number, result.reason) == (None, "no_baseline")
    assert result.hrv.baseline_nights == 13 and result.heart_rate.baseline_nights == 13
    assert result.hrv.mean_7 == pytest.approx(4.65) and result.heart_rate.mean_7 == pytest.approx(58.5)
    assert result.hrv.rating is None and result.heart_rate.rating is None
    assert result.min_baseline_nights == 14


def test_too_few_nights_in_the_week():
    nights = both(DAY)
    for d in week_days(DAY)[4:]:  # 4 nights of the week are left
        del nights[d]
    result = recovery(DAY, nights)
    assert (result.number, result.reason) == (None, "too_few_nights")
    assert result.hrv.nights_7 == 4 and result.hrv.mean_7 is None
    assert result.hrv.baseline_nights == 28
    assert result.min_week_nights == 5


def test_a_day_without_a_main_sleep_has_no_result():
    nights = both(DAY)
    del nights[DAY]
    result = recovery(DAY, nights)
    assert (result.number, result.reason, result.hints) == (None, "no_sleep", ())
    nights[DAY] = None
    assert recovery(DAY, nights).reason == "no_sleep"


def test_a_baseline_without_variation_gives_no_z():
    # SD 0: z does not exist. The heart rate carries the number, the HRV is out.
    hrv_v = values(DAY, 4.6, 0.0, 4.65)
    hr_v = values(DAY, 60.0, 3.0, 58.5)
    result = recovery(DAY, {d: night(d, ln_rmssd=hrv_v[d], heart_rate=hr_v[d]) for d in hrv_v})
    assert result.hrv.baseline_sd == pytest.approx(0.0, abs=1e-9)
    assert result.hrv.z is None and result.hrv.reason == "no_baseline_variation"
    assert result.hrv.rating == "above"  # the range is one point
    assert result.number == pytest.approx(87.5)
    assert result.reason is None  # the HRV exists, its own reason says why it is out
    # Both without variation: no number.
    flat = values(DAY, 60.0, 0.0, 58.5)
    both_flat = recovery(DAY, {d: night(d, ln_rmssd=hrv_v[d], heart_rate=flat[d]) for d in hrv_v})
    assert (both_flat.number, both_flat.reason) == (None, "no_baseline_variation")


# --- Step 8 --------------------------------------------------------------------------------------


def hint_nights(
    day: date, respiratory: float | None = None, temperature: float | None = None, base_nights: int = 28
):
    """Baseline 15 +- 0.75 (SD 0.5) for the respiratory rate, 36 +- 0.3 (SD 0.2) for the wrist temperature."""
    hrv_v = values(day, 4.6, 0.3, 4.65)
    hr_v = values(day, 60.0, 3.0, 58.5)
    resp_v = values(day, 15.0, 0.75, 15.0, base_nights=base_nights)
    temp_v = values(day, 36.0, 0.3, 36.0, base_nights=base_nights)
    nights = {}
    for d in hrv_v:
        r = respiratory if d == day and respiratory is not None else resp_v.get(d)
        t = temperature if d == day and temperature is not None else temp_v.get(d)
        nights[d] = night(d, ln_rmssd=hrv_v[d], heart_rate=hr_v[d], respiratory=r, temperature=t)
    return nights


def test_hint_for_a_respiratory_rate_more_than_2_sd_from_the_baseline():
    # Baseline mean 15, SD 0.5: the limit is 1.0.
    assert recovery(DAY, hint_nights(DAY, respiratory=16.1)).hints[0].kind == "respiratory_rate"
    hint = recovery(DAY, hint_nights(DAY, respiratory=16.1)).hints[0]
    assert (hint.direction, hint.value) == ("above", 16.1)
    assert (hint.baseline_mean, hint.baseline_sd) == (pytest.approx(15.0), pytest.approx(0.5))
    assert recovery(DAY, hint_nights(DAY, respiratory=13.9)).hints[0].direction == "below"
    assert recovery(DAY, hint_nights(DAY, respiratory=16.0)).hints == ()  # exactly 2 SD: no hint
    assert len(recovery(DAY, hint_nights(DAY, respiratory=16.04)).hints) == 1  # 2.08 SD
    assert recovery(DAY, hint_nights(DAY, respiratory=15.9)).hints == ()


def test_hint_for_the_wrist_temperature():
    # Baseline mean 36, SD 0.2: the limit is 0.4.
    hint = recovery(DAY, hint_nights(DAY, temperature=36.5)).hints[0]
    assert (hint.kind, hint.direction) == ("wrist_temperature", "above")
    assert recovery(DAY, hint_nights(DAY, temperature=36.39)).hints == ()
    both_hints = recovery(DAY, hint_nights(DAY, respiratory=13.0, temperature=35.0)).hints
    assert [h.kind for h in both_hints] == ["respiratory_rate", "wrist_temperature"]


def test_hints_do_not_change_the_number():
    plain = recovery(DAY, hint_nights(DAY))
    ill = recovery(DAY, hint_nights(DAY, respiratory=18.0, temperature=37.5))
    assert plain.hints == () and len(ill.hints) == 2
    assert ill.number == plain.number == pytest.approx(75.0)


def test_no_hint_without_a_baseline_of_14_nights():
    assert recovery(DAY, hint_nights(DAY, respiratory=18.0, base_nights=13)).hints == ()
    assert len(recovery(DAY, hint_nights(DAY, respiratory=18.0, base_nights=14)).hints) == 1


def test_the_result_reason_names_a_missing_measurement_only_if_it_does_not_exist():
    # HRV: 13 baseline nights, so it is out. It exists, so the result has no reason of its own.
    hrv_v = values(DAY, 4.6, 0.3, 4.65, base_nights=13)
    hr_v = values(DAY, 60.0, 3.0, 58.5)
    result = recovery(DAY, {d: night(d, ln_rmssd=hrv_v.get(d), heart_rate=hr_v[d]) for d in hr_v})
    assert result.number == pytest.approx(87.5)
    assert (result.reason, result.hrv.reason) == (None, "no_baseline")
    # The same with the heart rate: only 4 nights in the week.
    hr_v = values(DAY, 60.0, 3.0, 58.5, week_nights=4)
    hrv_v = values(DAY, 4.6, 0.3, 4.65)
    result = recovery(DAY, {d: night(d, ln_rmssd=hrv_v[d], heart_rate=hr_v.get(d)) for d in hrv_v})
    assert result.number == pytest.approx(62.5)
    assert (result.reason, result.heart_rate.reason) == (None, "too_few_nights")
    # No series in 35 days: the HRV does not exist.
    nights = {d: night(d, heart_rate=h) for d, h in values(DAY, 60.0, 3.0, 58.5).items()}
    assert recovery(DAY, nights).reason == "no_heartbeat_series"
    # No heart rate in 35 days.
    nights = {d: night(d, ln_rmssd=v) for d, v in values(DAY, 4.6, 0.3, 4.65).items()}
    assert recovery(DAY, nights).reason == "no_sleeping_heart_rate"


def test_both_out_reasons():
    # One measurement has a baseline but SD 0, the other has no baseline: the cause that is left
    # is the SD.
    hrv_v = values(DAY, 4.6, 0.0, 4.65)
    hr_v = values(DAY, 60.0, 3.0, 58.5, base_nights=13)
    result = recovery(DAY, {d: night(d, ln_rmssd=hrv_v[d], heart_rate=hr_v.get(d)) for d in hrv_v})
    assert (result.number, result.reason) == (None, "no_baseline_variation")


def test_the_night_of_the_day_gives_counts_and_rmssd_in_ms():
    # Two series with RMSSD 10 and 100: ln mean 1.5 ln 10, exp = sqrt(1000) = 31.62 ms (geometric mean).
    n = night(DAY, heart_rate=60.0)
    two = NightData(
        n.start,
        n.end,
        [
            series(alternating(10), start=n.start + timedelta(hours=1)),
            series(alternating(100), start=n.start + timedelta(hours=2)),
        ],
        n.heart_rates,
        source=ALL_SOURCES,
    )
    nights = {d: night(d, ln_rmssd=4.6, heart_rate=60.0) for d in week_days(DAY)[1:]} | {DAY: two}
    result = recovery(DAY, nights)
    assert result.hrv.night_count == 2
    assert result.hrv.night_value_ms == pytest.approx(1000**0.5)
    assert result.heart_rate.night_count == 30
    assert result.heart_rate.night_value_ms is None


def test_a_measurement_with_nights_exists_even_if_it_is_out():
    # The heart rate is out in the first three cases and exists in each of them. The result has no
    # reason of its own. Only with no night at all in 35 days does it say `no_sleeping_heart_rate`.
    hrv_v = values(DAY, 4.6, 0.3, 4.65)
    cases = [
        ("only week nights", {"week_nights": 7, "base_nights": 0}, "no_baseline"),
        ("only baseline nights", {"week_nights": 0, "base_nights": 28}, "too_few_nights"),
        ("exactly one night", {"week_nights": 1, "base_nights": 0}, "no_baseline"),
    ]
    for label, kwargs, reason in cases:
        hr_v = values(DAY, 60.0, 3.0, 58.5, **kwargs)
        result = recovery(DAY, {d: night(d, ln_rmssd=hrv_v[d], heart_rate=hr_v.get(d)) for d in hrv_v})
        assert (result.heart_rate.reason, result.reason) == (reason, None), label
        assert not _has_no_value(result.heart_rate), label
        assert result.number is not None, label  # the HRV alone gives the number
    # Zero nights.
    result = recovery(DAY, {d: night(d, ln_rmssd=v) for d, v in hrv_v.items()})
    assert result.reason == "no_sleeping_heart_rate"
    assert _has_no_value(result.heart_rate)
    assert result.heart_rate.nights_7 == result.heart_rate.baseline_nights == 0


def test_has_no_value_counts_nights_of_the_week_and_of_the_baseline():
    values_7 = values(DAY, 60.0, 3.0, 58.5)
    assert not _has_no_value(measure({DAY: 60.0}, DAY))  # one night in the week
    assert not _has_no_value(measure({DAY - timedelta(days=7): 60.0}, DAY))  # one night in the baseline
    assert not _has_no_value(measure(values_7, DAY))
    assert _has_no_value(measure({}, DAY))
    assert _has_no_value(measure({DAY: None}, DAY))  # a night without a value is not a value
    # A night 35 days back is in neither period.
    assert _has_no_value(measure({DAY - timedelta(days=35): 60.0}, DAY))


def test_the_heart_rate_count_of_the_night_counts_only_samples_inside_the_sleep():
    base = night(DAY, heart_rate=60.0)
    outside = [
        Reading(base.start - timedelta(minutes=m), base.start - timedelta(minutes=m), 90.0) for m in (1, 60)
    ] + [Reading(base.end, base.end, 90.0), Reading(base.end + timedelta(hours=1), base.end, 90.0)]
    padded = NightData(base.start, base.end, base.series, [*base.heart_rates, *outside], source=ALL_SOURCES)
    result = recovery(DAY, {DAY: padded})
    assert result.heart_rate.night_count == 30
    assert result.heart_rate.night_value == pytest.approx(60.0)  # the 90s are not in the mean either


# --- The source of the main sleep ----------------------------------------------------------------

WATCH = Source("com.example.watch", "Watch0,0")
PHONE = Source("com.example.phone", "iPhone0,0")
WATCH_OTHER_MODEL = Source("com.example.watch", "Watch9,9")


def tag(n: NightData, source: Source, main: Source | _AllSources = ALL_SOURCES) -> NightData:
    """The same night with every sample from `source`. `main`: the source of the main sleep."""
    return NightData(
        n.start,
        n.end,
        [replace(s, source=source) for s in n.series],
        [replace(r, source=source) for r in n.heart_rates],
        [replace(r, source=source) for r in n.respiratory_rates],
        [replace(r, source=source) for r in n.wrist_temperatures],
        source=main,
    )


def merge(main: NightData, other: NightData) -> NightData:
    """One night with the samples of both. The source of the main sleep is the one of `main`."""
    return NightData(
        main.start,
        main.end,
        [*main.series, *other.series],
        [*main.heart_rates, *other.heart_rates],
        [*main.respiratory_rates, *other.respiratory_rates],
        [*main.wrist_temperatures, *other.wrist_temperatures],
        source=main.source,
    )


def two_devices(day: date, watch_hr: float, phone_hr: float, **kwargs) -> NightData:
    watch = tag(night(day, ln_rmssd=4.6, heart_rate=watch_hr, **kwargs), WATCH, WATCH)
    phone = tag(night(day, ln_rmssd=6.0, heart_rate=phone_hr), PHONE, WATCH)
    return merge(watch, phone)


def test_a_night_uses_only_the_samples_of_the_source_of_its_main_sleep():
    # Watch: 30 samples of 60. Phone: 30 samples of 90. Over both sources the mean would be 75 and
    # the count 60. The phone has 2 series of ln RMSSD 6.0; over both sources the mean would be 5.3.
    n = two_devices(DAY, 60.0, 90.0)
    assert night_heart_rate(n) == pytest.approx(60.0)
    assert night_hrv(n) == pytest.approx(4.6)
    result = recovery(DAY, {DAY: n})
    assert result.heart_rate.night_count == 30
    assert result.heart_rate.night_value == pytest.approx(60.0)
    assert result.hrv.night_count == 2


def _only_from(source: Source) -> NightData:
    """A night of the main-sleep source WATCH whose samples all come from `source`."""
    n = two_devices(DAY, 60.0, 90.0)
    return NightData(
        n.start,
        n.end,
        [replace(s, source=source) for s in n.series],
        [replace(r, source=source) for r in n.heart_rates],
        source=WATCH,
    )


def test_same_bundle_id_with_another_product_type_is_not_the_main_sleep_source():
    other = _only_from(WATCH_OTHER_MODEL)
    assert night_heart_rate(other) is None and night_hrv(other) is None
    assert night_heart_rate(_only_from(WATCH)) is not None  # control: the same source counts


def test_same_product_type_with_another_bundle_id_is_not_the_main_sleep_source():
    other = _only_from(Source("com.example.other", WATCH.product_type))
    assert night_heart_rate(other) is None and night_hrv(other) is None


def test_the_main_source_without_heart_rate_gives_no_value_and_does_not_fall_back():
    # The watch writes series with a varying HRV. The phone writes 30 heart rate samples each night.
    hrv = values(DAY, 4.6, 0.3, 4.65)
    nights = {}
    for d, v in hrv.items():
        watch = tag(night(d, ln_rmssd=v), WATCH, WATCH)
        nights[d] = merge(watch, tag(night(d, heart_rate=70.0), PHONE, WATCH))
    assert night_heart_rate(nights[DAY]) is None
    result = recovery(DAY, nights)
    assert result.heart_rate.night_count == 0
    assert result.heart_rate.night_value is None
    assert result.reason == "no_sleeping_heart_rate"  # the HRV gives the number, the heart rate has no night
    assert result.number == pytest.approx(62.5)  # HRV z = (4.65 - 4.6) / 0.2 = 0.25: 50 + 50 * 0.25


def test_the_main_source_without_series_gives_no_hrv_and_the_right_reason():
    hr = values(DAY, 60.0, 3.0, 58.5)
    nights = {}
    for d, v in hr.items():
        watch = tag(night(d, heart_rate=v), WATCH, WATCH)
        nights[d] = merge(watch, tag(night(d, ln_rmssd=4.6), PHONE, WATCH))
    assert night_hrv(nights[DAY]) is None
    result = recovery(DAY, nights)
    assert result.hrv.night_count == 0
    assert result.hrv.night_value is None
    assert result.reason == "no_heartbeat_series"
    assert result.number == pytest.approx(87.5)  # heart rate z = (58.5 - 60) / 2 = -0.75: 50 + 50 * 0.75


def test_the_hints_use_only_the_source_of_the_main_sleep():
    # Baseline: respiratory rate 15 +- 0.3 (SD 0.2). The watch reads 15 on the day, the phone 30.
    # Over both sources the mean of the day would be 22.5 and would give a hint.
    resp = values(DAY, 15.0, 0.3, 15.0)
    nights = {}
    for d, v in resp.items():
        watch = tag(night(d, respiratory=v), WATCH, WATCH)
        phone = tag(night(d, respiratory=30.0), PHONE, WATCH) if d == DAY else tag(night(d), PHONE, WATCH)
        nights[d] = merge(watch, phone)
    assert recovery(DAY, nights).hints == ()
    # Control: the same extreme reading from the main source gives the hint.
    nights[DAY] = tag(night(DAY, respiratory=30.0), WATCH, WATCH)
    assert [h.kind for h in recovery(DAY, nights).hints] == ["respiratory_rate"]


def test_the_wrist_temperature_hint_uses_only_the_source_of_the_main_sleep():
    temp = values(DAY, 36.0, 0.3, 36.0)
    nights = {}
    for d, v in temp.items():
        watch = tag(night(d, temperature=v), WATCH, WATCH)
        phone = tag(night(d, temperature=40.0), PHONE, WATCH) if d == DAY else tag(night(d), PHONE, WATCH)
        nights[d] = merge(watch, phone)
    assert recovery(DAY, nights).hints == ()


def test_a_night_with_all_sources_is_not_filtered():
    n = merge(tag(night(DAY, heart_rate=60.0), WATCH), tag(night(DAY, heart_rate=90.0), PHONE))
    assert n.source is ALL_SOURCES
    assert night_heart_rate(
        NightData(n.start, n.end, heart_rates=n.heart_rates, source=ALL_SOURCES)
    ) == pytest.approx(75.0)
