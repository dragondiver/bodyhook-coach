"""The typed results of the MCP tools, made from the results of the scores.

The names and descriptions are model input: they are English and are not translated. This module
calculates nothing. It changes units for display and rounds.
"""

from datetime import date, datetime
from typing import Literal, cast
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field

from .profile import Profile
from .reasons import reason_text
from .scores import recovery, sleep_score, strain
from .scores.day import DAY_NOT_COMPLETE, day_bounds
from .scores.reader import DayScores, parse_time

Measured = Literal["hrv", "sleeping_heart_rate"]
# The values that the calculations give as `str`. `cast` only tells the type checker.
HintKind = Literal["respiratory_rate", "wrist_temperature"]
Direction = Literal["above", "below"]
RestingSource = Literal["baseline", "profile"]
# The reasons of a number that name one measurement.
MEASUREMENT_OF_CODE: dict[str, Measured] = {
    recovery.NO_HEARTBEAT_SERIES: "hrv",
    recovery.NO_SLEEPING_HEART_RATE: "sleeping_heart_rate",
}


def _round(value: float | None, digits: int = 1) -> float | None:
    return None if value is None else round(value, digits)


class Reason(BaseModel):
    code: str
    text: str = Field(description="The reason in the language of the user. Tell the user.")
    measurement: Measured | None = Field(
        default=None,
        description=(
            "Recovery only: the measurement that the reason is about. That measurement is not in the "
            "number, so a number can come from one measurement only. Days with different measurements "
            "behind the number are not directly comparable. null: about the whole score or day."
        ),
    )


NUMBER = "0 to 100. null: there is no number, see the reasons. Do not estimate it."
VERSION = "Compare numbers only if they have the same formula_version."


class Score(BaseModel):
    number: float | None = Field(description=NUMBER)
    formula_version: str = Field(description=VERSION)
    reasons: list[Reason] = Field(description="Why a number or a measurement is missing or limited.")


class Measurement(BaseModel):
    """One measurement of the recovery, with the values of the day, the last 7 nights and the
    baseline (the 28 nights before the last 7 nights)."""

    rating: Literal["below", "in", "above"] | None = Field(
        description="The mean of the last 7 nights against the normal range of the user."
    )
    nights_in_week: int = Field(description="Nights with a value among the last 7 nights.")
    week_nights_required: int
    nights_in_baseline: int = Field(description="Nights with a value in the baseline.")
    baseline_nights_required: int
    reason: Reason | None = Field(description="Why this measurement is not in the number.")


class Hrv(Measurement):
    """Heart rate variability. ln_rmssd is the natural logarithm of RMSSD in ms."""

    night_ln_rmssd: float | None
    night_rmssd_ms: float | None = Field(description="The night value in ms (geometric mean).")
    series_in_night: int = Field(description="Heartbeat series of the night that have an RMSSD.")
    week_mean_ln_rmssd: float | None
    baseline_mean_ln_rmssd: float | None
    baseline_sd_ln_rmssd: float | None
    normal_low_ln_rmssd: float | None
    normal_high_ln_rmssd: float | None


class SleepingHeartRate(Measurement):
    """Mean heart rate during the main sleep, in beats per minute."""

    night_bpm: float | None
    samples_in_night: int
    week_mean_bpm: float | None
    baseline_mean_bpm: float | None
    baseline_sd_bpm: float | None
    normal_low_bpm: float | None
    normal_high_bpm: float | None


class Hint(BaseModel):
    """A value of the night that is far from the baseline. It does not change the number."""

    kind: HintKind
    direction: Direction
    value: float
    baseline_mean: float
    baseline_sd: float
    unit: str


class Recovery(Score):
    hrv: Hrv
    sleeping_heart_rate: SleepingHeartRate
    hints: list[Hint]
    skipped_samples: int = Field(description="Damaged samples that the calculation did not use.")


class Nap(BaseModel):
    start: str
    end: str
    asleep_minutes: float


class Stage(BaseModel):
    minutes: float
    percent_of_sleep: float


class MainSleep(BaseModel):
    start: str
    end: str
    onset: str
    time_zone: str
    duration_minutes: float
    awake_after_onset_minutes: float
    efficiency_percent: float | None = Field(description="null: the source cannot record the time awake.")
    long_awakenings: int = Field(description="Times awake for more than 5 minutes after the onset.")
    has_awake_samples: bool
    can_measure_awake: bool = Field(
        description="With has_awake_samples false, the efficiency of 100 percent is assumed, not measured."
    )
    stages: dict[str, Stage] = Field(description="Does not change the number.")


class Sleep(Score):
    main_sleep: MainSleep | None
    naps: list[Nap] = Field(description="Naps do not change the number.")
    duration_part: float | None = Field(description="0 to 100.")
    efficiency_part: float | None = Field(description="0 to 100.")
    regularity_part: float | None = Field(description="0 to 100.")
    target_hours: float = Field(description="Sleep duration at which duration_part is 100.")
    onset_sd_minutes: float | None = Field(description="Standard deviation of the sleep onset.")
    regularity_nights: int
    regularity_nights_required: int
    skipped_samples: int


class Workout(BaseModel):
    start: str
    end: str
    activity: str
    trimp: float | None = Field(description="Training impulse of this workout. null: no value.")
    heart_rate_values: int


class Load(BaseModel):
    """The last 28 days, the day included. It describes the load and does not rate it."""

    days_with_value: int
    days_without_value: int
    mean_trimp_per_day: float | None
    trimp_sum_7_days: float
    mean_trimp_per_week: float | None


class Strain(Score):
    trimp: float | None = Field(
        description="Sum of the training impulse (Banister TRIMP) of the workouts that start on the day."
    )
    workouts: list[Workout]
    max_heart_rate_bpm: float | None = Field(
        description="null on a day without a workout, or if the value is not known."
    )
    max_heart_rate_is_estimate: bool = Field(description="True: estimated from the age, not measured.")
    resting_heart_rate_bpm: float | None = Field(
        description="null on a day without a workout, or if the value is not known."
    )
    resting_heart_rate_source: RestingSource | None = Field(
        description="baseline: mean sleeping heart rate of the baseline nights. profile: set by the user."
    )
    load_last_28_days: Load | None
    duplicate_workouts_ignored: int
    skipped_samples: int


RECEIVED = "When the coach last received data from the app, in the time zone of the user. null: never."
DAY_REASONS = "Reasons that hold for the whole day, for example that data can still be missing."


class DayResult(BaseModel):
    date: str
    time_zone: str
    data_received_at: str | None = Field(description=RECEIVED)
    reasons: list[Reason] = Field(description=DAY_REASONS)
    recovery: Recovery
    sleep: Sleep
    strain: Strain


class TrendDay(BaseModel):
    date: str
    reasons: list[Reason] = Field(description=DAY_REASONS)
    recovery: Score
    sleep: Score
    strain: Score


class TrendResult(BaseModel):
    time_zone: str
    data_received_at: str | None = Field(description=RECEIVED)
    days: list[TrendDay] = Field(description="Oldest day first.")


# --- From the scores ------------------------------------------------------------------------------


def _reason(code: str, language: str, measurement: Measured | None = None, **counts: int) -> Reason:
    return Reason(code=code, text=reason_text(code, language, **counts), measurement=measurement)


def _measurement_reason(
    m: recovery.Measurement, name: Measured, result: recovery.RecoveryResult, language: str
) -> Reason | None:
    """The reason of one measurement, with the counts of this measurement."""
    if m.reason is None:
        return None
    if m.reason == recovery.TOO_FEW_NIGHTS:
        return _reason(m.reason, language, name, available=m.nights_7, required=result.min_week_nights)
    return _reason(m.reason, language, name, available=m.baseline_nights, required=result.min_baseline_nights)


def _recovery_reasons(result: recovery.RecoveryResult, language: str) -> list[Reason]:
    """The reason of each measurement, and the reason of the number if no measurement has it.
    The reasons with the code of the number come first."""
    both: tuple[tuple[Measured, recovery.Measurement], ...] = (
        ("hrv", result.hrv),
        ("sleeping_heart_rate", result.heart_rate),
    )
    reasons = [r for name, m in both if (r := _measurement_reason(m, name, result, language))]
    if result.reason is not None and all(r.code != result.reason for r in reasons):
        reasons.append(_reason(result.reason, language, MEASUREMENT_OF_CODE.get(result.reason)))
    return sorted(reasons, key=lambda r: r.code != result.reason)


def _score(number: float | None, version: str, reasons: list[Reason]) -> dict:
    return {"number": _round(number), "formula_version": version, "reasons": reasons}


def _scores(scores: DayScores, language: str) -> tuple[dict, dict, dict]:
    r, s, t = scores.recovery, scores.sleep, scores.strain
    return (
        _score(r.number, r.formula_version, _recovery_reasons(r, language)),
        _score(s.number, s.formula_version, [_reason(code, language) for code in s.reasons]),
        _score(t.number, t.formula_version, [_reason(code, language) for code in t.reasons]),
    )


def _counts(m: recovery.Measurement, name: Measured, result: recovery.RecoveryResult, language: str) -> dict:
    return {
        "rating": m.rating,
        "nights_in_week": m.nights_7,
        "week_nights_required": result.min_week_nights,
        "nights_in_baseline": m.baseline_nights,
        "baseline_nights_required": result.min_baseline_nights,
        "reason": _measurement_reason(m, name, result, language),
    }


HINT_UNITS = {"respiratory_rate": "breaths per minute", "wrist_temperature": "degrees Celsius"}


def _recovery(result: recovery.RecoveryResult, common: dict, language: str) -> Recovery:
    hrv, hr = result.hrv, result.heart_rate
    return Recovery(
        **common,
        hrv=Hrv(
            **_counts(hrv, "hrv", result, language),
            night_ln_rmssd=_round(hrv.night_value, 3),
            night_rmssd_ms=_round(hrv.night_value_ms),
            series_in_night=hrv.night_count,
            week_mean_ln_rmssd=_round(hrv.mean_7, 3),
            baseline_mean_ln_rmssd=_round(hrv.baseline_mean, 3),
            baseline_sd_ln_rmssd=_round(hrv.baseline_sd, 3),
            normal_low_ln_rmssd=_round(hrv.low, 3),
            normal_high_ln_rmssd=_round(hrv.high, 3),
        ),
        sleeping_heart_rate=SleepingHeartRate(
            **_counts(hr, "sleeping_heart_rate", result, language),
            night_bpm=_round(hr.night_value),
            samples_in_night=hr.night_count,
            week_mean_bpm=_round(hr.mean_7),
            baseline_mean_bpm=_round(hr.baseline_mean),
            baseline_sd_bpm=_round(hr.baseline_sd),
            normal_low_bpm=_round(hr.low),
            normal_high_bpm=_round(hr.high),
        ),
        hints=[
            Hint(
                kind=cast(HintKind, h.kind),
                direction=cast(Direction, h.direction),
                value=round(h.value, 2),
                baseline_mean=round(h.baseline_mean, 2),
                baseline_sd=round(h.baseline_sd, 2),
                unit=HINT_UNITS[h.kind],
            )
            for h in result.hints
        ],
        skipped_samples=result.skipped_samples,
    )


def _local(instant: datetime, zone: str) -> str:
    return instant.astimezone(ZoneInfo(zone)).isoformat(timespec="seconds")


def _sleep(result: sleep_score.SleepScore, common: dict, profile: Profile) -> Sleep:
    main = result.main_sleep
    target = profile.sleep_target_hours
    return Sleep(
        **common,
        main_sleep=None
        if main is None
        else MainSleep(
            start=_local(main.start, main.time_zone),
            end=_local(main.end, main.time_zone),
            onset=_local(main.onset, main.time_zone),
            time_zone=main.time_zone,
            duration_minutes=round(main.duration_s / 60, 1),
            awake_after_onset_minutes=round(main.awake_after_onset_s / 60, 1),
            efficiency_percent=None if main.efficiency is None else round(100 * main.efficiency, 1),
            long_awakenings=main.long_awakenings,
            has_awake_samples=main.has_awake_samples,
            can_measure_awake=main.can_measure_awake,
            stages={
                name: Stage(minutes=round(s.minutes, 1), percent_of_sleep=round(100 * s.share, 1))
                for name, s in result.stages.items()
            },
        ),
        naps=[
            Nap(
                start=_local(nap.start, profile.time_zone),
                end=_local(nap.end, profile.time_zone),
                asleep_minutes=round(nap.asleep_s / 60, 1),
            )
            for nap in result.naps
        ],
        duration_part=_round(result.duration_part),
        efficiency_part=_round(result.efficiency_part),
        regularity_part=_round(result.regularity_part),
        target_hours=sleep_score.DEFAULT_TARGET_HOURS if target is None else target,
        onset_sd_minutes=_round(result.regularity_sd_min),
        regularity_nights=result.regularity_nights,
        regularity_nights_required=sleep_score.MIN_REGULARITY_NIGHTS,
        skipped_samples=result.skipped_samples,
    )


def _strain(result: strain.StrainResult, common: dict, profile: Profile) -> Strain:
    context = result.context
    return Strain(
        **common,
        trimp=_round(result.strain),
        workouts=[
            Workout(
                start=_local(w.start, profile.time_zone),
                end=_local(w.end, profile.time_zone),
                activity=w.activity,
                trimp=_round(w.trimp),
                heart_rate_values=w.heart_rate_values,
            )
            for w in result.workouts
        ],
        max_heart_rate_bpm=_round(result.max_heart_rate),
        max_heart_rate_is_estimate=result.max_heart_rate_estimated,
        resting_heart_rate_bpm=_round(result.resting_heart_rate),
        resting_heart_rate_source=cast(RestingSource | None, result.resting_source),
        load_last_28_days=None
        if context is None
        else Load(
            days_with_value=context.days_with_value,
            days_without_value=context.days_without_value,
            mean_trimp_per_day=_round(context.mean_day),
            trimp_sum_7_days=round(context.sum_7, 1),
            mean_trimp_per_week=_round(context.mean_week),
        ),
        duplicate_workouts_ignored=result.duplicates_ignored,
        skipped_samples=result.skipped_samples,
    )


def _day_reasons(day: date, received_at: str | None, waiting: bool, profile: Profile) -> list[Reason]:
    """`day_not_complete` if the coach processed no data that arrived after the end of the day, or
    if a batch waits for processing. A waiting batch can hold samples of any day."""
    end = day_bounds(day, profile.time_zone)[1]
    if not waiting and received_at is not None and parse_time(received_at) >= end:
        return []
    return [_reason(DAY_NOT_COMPLETE, profile.language)]


def _received(received_at: str | None, profile: Profile) -> str | None:
    return None if received_at is None else _local(parse_time(received_at), profile.time_zone)


def day_result(scores: DayScores, received_at: str | None, waiting: bool, profile: Profile) -> DayResult:
    r, s, t = _scores(scores, profile.language)
    return DayResult(
        date=scores.day.isoformat(),
        time_zone=profile.time_zone,
        data_received_at=_received(received_at, profile),
        reasons=_day_reasons(scores.day, received_at, waiting, profile),
        recovery=_recovery(scores.recovery, r, profile.language),
        sleep=_sleep(scores.sleep, s, profile),
        strain=_strain(scores.strain, t, profile),
    )


def trend_result(
    days: list[DayScores], received_at: str | None, waiting: bool, profile: Profile
) -> TrendResult:
    result = []
    for scores in days:
        r, s, t = _scores(scores, profile.language)
        result.append(
            TrendDay(
                date=scores.day.isoformat(),
                reasons=_day_reasons(scores.day, received_at, waiting, profile),
                recovery=Score(**r),
                sleep=Score(**s),
                strain=Score(**t),
            )
        )
    return TrendResult(
        time_zone=profile.time_zone, data_received_at=_received(received_at, profile), days=result
    )
