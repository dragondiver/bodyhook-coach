"""The sleep score, steps 1 to 5 of docs/scores/sleep.md. The data is invented.

Numbers are worked out by hand in the tests.
"""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from bodyhook_coach.scores.sleep import MainSleep, SleepDay, Source
from bodyhook_coach.scores.sleep_score import (
    SLEEP_SCORE_FORMULA_VERSION,
    clock_minutes,
    duration_part,
    efficiency_part,
    number_without_awake_samples,
    onset_sd_minutes,
    regularity_part,
    sleep_score,
)

BERLIN = "Europe/Berlin"
SOURCE = Source("com.example.watch", "Watch0,0")
DAY = date(2030, 1, 20)
H = 3600.0


def local(day: date, hour: int, minute: int = 0, zone: str = BERLIN) -> datetime:
    return datetime.combine(day, time(hour, minute), tzinfo=ZoneInfo(zone)).astimezone(UTC)


def main(
    onset: datetime,
    hours: float = 8.0,
    efficiency: float | None = 0.9,
    has_awake: bool = True,
    can_measure_awake: bool | None = None,
    truncated: bool = False,
    stages: dict[str, float] | None = None,
) -> MainSleep:
    duration = hours * H
    stages_s = stages or {
        "asleep_unspecified": 0.0,
        "asleep_core": duration,
        "asleep_deep": 0.0,
        "asleep_rem": 0.0,
    }
    return MainSleep(
        source=SOURCE,
        start=onset,
        end=onset + timedelta(seconds=duration),
        onset=onset,
        duration_s=duration,
        awake_after_onset_s=0.0,
        efficiency=efficiency,
        has_awake_samples=has_awake,
        can_measure_awake=has_awake if can_measure_awake is None else can_measure_awake,
        time_zone=BERLIN,
        truncated=truncated,
        long_awakenings=0,
        stages_s=stages_s,
    )


def sleep_day(day: date, sleep: MainSleep | None) -> SleepDay:
    return SleepDay(day, "sleep-measurements-4", sleep, (), None if sleep else "no_sleep")


def week(onsets: dict[int, tuple[int, int]], **kwargs) -> list[SleepDay]:
    """The last 7 days up to DAY. `onsets`: days back from DAY -> local clock time of the onset.
    The onset of a night that ends on day D is on the evening before: the hour is a clock time,
    and the date is the day before for hours from 12 and the day itself for earlier hours.
    """
    days = []
    for back in range(6, -1, -1):
        d = DAY - timedelta(days=back)
        if back in onsets:
            hour, minute = onsets[back]
            onset_day = d - timedelta(days=1) if hour >= 12 else d
            days.append(sleep_day(d, main(local(onset_day, hour, minute), **kwargs)))
        else:
            days.append(sleep_day(d, None))
    return days


# --- Parts ---------------------------------------------------------------------------------------


def test_duration_part():
    assert duration_part(6 * H, 7.0) == pytest.approx(600 / 7)  # 85.714
    assert duration_part(7 * H, 7.0) == 100.0
    assert duration_part(9.5 * H, 7.0) == 100.0  # more than the target does not lower the part
    assert duration_part(3.5 * H, 7.0) == 50.0
    assert duration_part(6 * H, 8.0) == 75.0  # another target, from the argument


def test_efficiency_part_thresholds():
    assert efficiency_part(0.85) == 100.0
    assert efficiency_part(0.99) == 100.0
    assert efficiency_part(0.74) == 0.0
    assert efficiency_part(0.5) == 0.0
    assert efficiency_part(0.795) == pytest.approx(50.0)  # (0.795 - 0.74) / 0.11
    assert efficiency_part(0.8) == pytest.approx(100 * 0.06 / 0.11)
    assert efficiency_part(0.7401) > 0.0
    assert efficiency_part(0.8499) < 100.0


def test_regularity_part_thresholds():
    assert regularity_part(30.0) == 100.0
    assert regularity_part(10.0) == 100.0
    assert regularity_part(90.0) == 0.0
    assert regularity_part(120.0) == 0.0
    assert regularity_part(60.0) == pytest.approx(50.0)
    assert regularity_part(45.0) == pytest.approx(75.0)
    assert regularity_part(30.01) < 100.0
    assert regularity_part(89.99) > 0.0


def test_clock_time_is_in_the_zone_of_the_night():
    sleep = main(datetime(2030, 1, 19, 22, 30, tzinfo=UTC))  # 23:30 in Berlin (UTC+1)
    assert clock_minutes(sleep) == 23 * 60 + 30
    # The same instant in summer would be 00:30. The zone of the night decides, not UTC.
    summer = main(datetime(2030, 7, 19, 22, 30, tzinfo=UTC))
    assert clock_minutes(summer) == 30


def test_onset_standard_deviation_across_midnight():
    # 23:30 and 00:30 are 60 minutes apart: deviations -30 and +30, sample SD sqrt(1800) = 42.426.
    assert onset_sd_minutes([23 * 60 + 30, 30]) == pytest.approx(1800**0.5)
    # Five nights: two at 23:30, two at 00:30, one at 00:00. Deviations -30, -30, 30, 30, 0.
    # Sum of squares 3600, / 4 = 900, SD 30.
    assert onset_sd_minutes([1410, 1410, 30, 30, 0]) == pytest.approx(30.0)
    assert onset_sd_minutes([60, 60, 60]) == pytest.approx(0.0, abs=1e-9)
    # Without midnight handling the first example would give 1380 / sqrt(2) = 976 minutes.


# --- Regularity ----------------------------------------------------------------------------------


def test_regularity_needs_5_of_7_nights():
    four = sleep_score(week({0: (23, 0), 1: (23, 0), 2: (23, 0), 3: (23, 0)}), DAY)
    assert four.regularity_nights == 4 and four.regularity_part is None and four.regularity_sd_min is None
    assert "no_regularity" in four.reasons
    five = sleep_score(week({0: (23, 0), 1: (23, 0), 2: (23, 0), 3: (23, 0), 4: (23, 0)}), DAY)
    assert (
        five.regularity_nights == 5
        and five.regularity_part == 100.0
        and five.regularity_sd_min == pytest.approx(0, abs=1e-9)
    )
    assert "no_regularity" not in five.reasons


def test_regularity_uses_only_the_last_7_nights():
    days = week({n: (23, 0) for n in range(4)})  # 4 nights in the window
    old = sleep_day(DAY - timedelta(days=7), main(local(DAY - timedelta(days=8), 23, 0)))
    assert sleep_score([old, *days], DAY).regularity_nights == 4


def test_regularity_window_is_7_nights_including_the_day():
    # The night of day - 6 is the first of the 7 nights, the night of day - 7 is not.
    days = week({n: (23, 0) for n in range(2, 7)})  # nights 2 to 6 days back: 5 nights
    assert sleep_score(days, DAY).regularity_nights == 0  # the day itself has no sleep
    days[-1] = sleep_day(DAY, main(local(DAY - timedelta(days=1), 23, 0)))
    assert sleep_score(days, DAY).regularity_nights == 6
    days = week({n: (23, 0) for n in (0, 1, 2, 3, 6)})
    assert sleep_score(days, DAY).regularity_nights == 5


def test_regularity_across_midnight_from_nights():
    # Onsets 23:00, 23:00, 01:00, 01:00, 00:00 (local): deviations -60, -60, 60, 60, 0.
    # Sum of squares 14400, / 4 = 3600, SD 60 minutes, part 50.
    score = sleep_score(week({0: (23, 0), 1: (23, 0), 2: (1, 0), 3: (1, 0), 4: (0, 0)}), DAY)
    assert score.regularity_sd_min == pytest.approx(60.0)
    assert score.regularity_part == pytest.approx(50.0)


def test_a_truncated_night_does_not_count_for_the_regularity():
    days = week({n: (23, 0) for n in range(5)})
    days[-2] = sleep_day(days[-2].day, main(local(days[-2].day - timedelta(days=1), 23, 0), truncated=True))
    assert sleep_score(days, DAY).regularity_nights == 4


# --- Number --------------------------------------------------------------------------------------


def with_numbers(**kwargs) -> list[SleepDay]:
    """6 hours (part 600/7), efficiency 0.795 (part 50), regularity SD 60 (part 50)."""
    return week(
        {0: (23, 0), 1: (23, 0), 2: (1, 0), 3: (1, 0), 4: (0, 0)}, hours=6.0, efficiency=0.795, **kwargs
    )


def test_number_with_regularity():
    # 0.5 * 600/7 + 0.3 * 50 + 0.2 * 50 = 42.857 + 15 + 10 = 67.857
    score = sleep_score(with_numbers(), DAY)
    assert score.number == pytest.approx(300 / 7 + 25)
    assert score.formula_version == SLEEP_SCORE_FORMULA_VERSION
    assert (score.duration_part, score.efficiency_part) == (pytest.approx(600 / 7), pytest.approx(50.0))
    assert score.reasons == ()


def test_number_without_regularity():
    # 0.625 * 600/7 + 0.375 * 50 = 53.571 + 18.75 = 72.321
    days = with_numbers()[-4:]  # 4 nights: no regularity
    score = sleep_score([d for d in days], DAY)
    assert score.number == pytest.approx(375 / 7 + 18.75)
    assert score.reasons == ("no_regularity",)


def test_the_weights_add_up_to_100():
    full = sleep_score(week({n: (23, 0) for n in range(7)}, hours=8.0, efficiency=0.9), DAY)
    assert full.number == pytest.approx(100.0)
    zero = sleep_score(week({n: (23, 0) for n in range(7)}, hours=0.0001, efficiency=0.5), DAY)
    assert zero.number == pytest.approx(
        0.5 * 100 * 0.0001 / 7 + 0.2 * 100, abs=1e-6
    )  # only the regularity is left
    short = sleep_score(week({0: (23, 0)}, hours=8.0, efficiency=0.9), DAY)
    assert short.number == pytest.approx(100.0)  # 0.625 * 100 + 0.375 * 100


def test_duration_below_target_lowers_the_number():
    days = week({0: (23, 0)}, hours=5.25, efficiency=0.85)  # part 75, efficiency part 100
    assert sleep_score(days, DAY).number == pytest.approx(0.625 * 75 + 0.375 * 100)
    # With a target of 6 hours the same night is above the target.
    assert sleep_score(days, DAY, target_hours=5.25).number == pytest.approx(100.0)


# --- Missing data --------------------------------------------------------------------------------


def test_a_night_from_a_source_that_cannot_find_the_time_awake_has_no_number():
    days = week({n: (23, 0) for n in range(7)}, efficiency=None, has_awake=False, can_measure_awake=False)
    score = sleep_score(days, DAY)
    assert score.number is None
    assert "no_awake_samples" in score.reasons
    assert score.efficiency_part is None
    assert score.duration_part == 100.0  # duration only
    assert score.regularity_part == 100.0


def test_the_rule_for_a_source_without_awake_samples_is_in_one_place():
    cannot = main(local(DAY, 0), efficiency=None, has_awake=False, can_measure_awake=False)
    assert number_without_awake_samples(cannot) == "no_awake_samples"
    assert number_without_awake_samples(main(local(DAY, 0))) is None
    # Stages without `awake` samples: the source can find the time awake.
    with_stages = main(local(DAY, 0), efficiency=1.0, has_awake=False, can_measure_awake=True)
    assert number_without_awake_samples(with_stages) is None


def nights_from_samples(core_minutes: int, stage: str, awake_minutes: int = 0) -> list:
    from bodyhook_coach.scores.sleep import SleepSample, sleep_days

    samples = []
    for back in range(7):
        start = local(DAY - timedelta(days=back + 1), 23)  # the same onset each night: regularity 0
        samples.append(SleepSample(start, start + timedelta(minutes=core_minutes), stage, SOURCE))
        if awake_minutes:
            end = start + timedelta(minutes=core_minutes)
            samples.append(SleepSample(end, end + timedelta(minutes=awake_minutes), "awake", SOURCE))
    return sleep_days(samples, DAY - timedelta(days=6), DAY, BERLIN)


def test_a_night_with_stages_and_no_awake_sample_gets_its_number_from_the_samples():
    # 6 h core, no awake sample: duration part 100 * 6 / 7, efficiency 1.0 so part 100, regularity SD 0
    # so part 100. Number = 0.5 * 600 / 7 + 0.3 * 100 + 0.2 * 100.
    score = sleep_score(nights_from_samples(360, "asleep_core"), DAY)
    assert score.number == pytest.approx(0.5 * 600 / 7 + 30 + 20)
    assert score.efficiency_part == 100.0
    assert "no_awake_samples" not in score.reasons


def test_a_night_with_only_unspecified_and_no_awake_sample_has_no_number_from_the_samples():
    score = sleep_score(nights_from_samples(360, "asleep_unspecified"), DAY)
    assert score.number is None
    assert "no_awake_samples" in score.reasons
    assert score.efficiency_part is None
    assert score.duration_part == pytest.approx(600 / 7)
    assert score.regularity_part == 100.0


def test_a_night_with_awake_samples_is_unchanged():
    # 6 h core + 40 min awake after onset: efficiency 360 / 400 = 0.9, part 100 (85 % or more).
    score = sleep_score(nights_from_samples(360, "asleep_core", awake_minutes=40), DAY)
    assert score.main_sleep.efficiency == pytest.approx(0.9)
    assert score.number == pytest.approx(0.5 * 600 / 7 + 30 + 20)


def test_a_day_without_sleep_has_no_result():
    score = sleep_score(week({1: (23, 0)}), DAY)
    assert (score.number, score.reasons, score.main_sleep) == (None, ("no_sleep",), None)


def test_a_truncated_sleep_has_no_number():
    days = week({n: (23, 0) for n in range(7)})
    days[-1] = sleep_day(DAY, main(local(DAY - timedelta(days=1), 23, 0), truncated=True))
    score = sleep_score(days, DAY)
    assert score.number is None and "sleep_truncated" in score.reasons
    assert score.duration_part == 100.0


def test_stages_are_reported_and_do_not_change_the_number():
    stages = {"asleep_unspecified": 0.0, "asleep_core": 4 * H, "asleep_deep": 1 * H, "asleep_rem": 2 * H}
    with_stages = sleep_score(week({0: (23, 0)}, hours=7.0, stages=stages), DAY)
    assert with_stages.stages["asleep_core"].minutes == 240.0
    assert with_stages.stages["asleep_core"].share == pytest.approx(4 / 7)
    assert with_stages.stages["asleep_deep"].share == pytest.approx(1 / 7)
    assert with_stages.stages["asleep_rem"].minutes == 120.0
    assert "no_stages" not in with_stages.reasons
    unspecified = sleep_score(week({0: (23, 0)}, hours=7.0), DAY)  # all asleep_core: stages exist
    assert unspecified.number == with_stages.number
    only = {"asleep_unspecified": 7 * H, "asleep_core": 0.0, "asleep_deep": 0.0, "asleep_rem": 0.0}
    without = sleep_score(week({0: (23, 0)}, hours=7.0, stages=only), DAY)
    assert "no_stages" in without.reasons
    assert without.number == with_stages.number  # the number stays
