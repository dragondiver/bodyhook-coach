"""The strain score. Pure functions: no database, no clock.

Rules: docs/scores/strain.md, steps 1 to 6 and the table "Missing data". The reader (reader.py)
loads the samples. This module only calculates.

Marks as in the document. Source: the formula of the training impulse (TRIMP) of Banister as
printed in Ulmer 2019, Desgorces 2020 and Crawford 2018 (men), Legall 2024 (women), and the
estimate of the maximum heart rate of Tanaka 2001. Convention: the cap of 5 minutes, the rule for
the resting heart rate, the strain of a day and the curve of the number. The references are in
docs/scores/strain.md.
"""

import math
import statistics
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from .day import workout_day
from .recovery import NightData, baseline_heart_rate
from .sleep import Source

STRAIN_FORMULA_VERSION = "strain-3"

# Step 1. Source: Tanaka 2001.
TANAKA_INTERCEPT = 208.0
TANAKA_SLOPE = 0.7
# Step 3. Source for the coefficients. Convention for the cap of the time of one sample.
MAX_SAMPLE_TIME = timedelta(minutes=5)
MEN = (0.64, 1.92)  # factor and exponent: 0.64 * e^(1.92 * fraction)
WOMEN = (0.86, 1.67)  # 0.86 * e^(1.67 * fraction)
# Step 5. Convention. The comparison only describes the load.
CONTEXT_DAYS = 28
WEEK_DAYS = 7
# Step 6. Convention.
CURVE_DIVISOR = 100.0

# Limits: a watch on the wrist is less accurate during resistance exercise (Zhang 2020). These
# activity names of docs/format.md get a hint. The list is proposed.
STRENGTH_ACTIVITIES = frozenset({"traditional_strength_training", "functional_strength_training"})
STRENGTH_HINT = "strength_workout_heart_rate"  # proposed code of the hint

# Reason codes. The first three are in docs/scores/strain.md. The last two are proposed there.
WORKOUT_WITHOUT_HEART_RATE = "workout_without_heart_rate"
NO_MAX_HEART_RATE = "no_max_heart_rate"
NO_RESTING_HEART_RATE = "no_resting_heart_rate"
NO_SEX = "no_sex"
HEART_RATE_RANGE_INVALID = "heart_rate_range_invalid"  # the resting heart rate is not below the maximum

RESTING_FROM_BASELINE, RESTING_FROM_PROFILE = "baseline", "profile"


@dataclass(frozen=True)
class Workout:
    start: datetime  # with time zone
    end: datetime
    activity: str
    time_zone: str | None = None
    # Workouts of the same source never replace each other. `None` is its own source. The reader
    # always sets a `Source`.
    source: Source | None = None


@dataclass(frozen=True)
class HeartRateSample:
    """One `heart_rate` sample. `value` is the average. `points`: (offset in seconds after `start`,
    value) of each measurement, if the sample has them (docs/format.md, section "Measurements").
    """

    start: datetime
    end: datetime
    value: float
    points: tuple[tuple[float, float], ...] = ()


@dataclass(frozen=True)
class WorkoutData:
    workout: Workout
    heart_rates: Sequence[HeartRateSample] = ()  # all sources; the calculation keeps the workout


@dataclass(frozen=True)
class MaxHeartRate:
    value: float
    estimated: bool  # from the age, not from the profile


@dataclass(frozen=True)
class WorkoutLoad:
    start: datetime
    end: datetime
    activity: str
    trimp: float | None  # None: no heart rate in the workout, or no result for the day
    heart_rate_values: int  # values of the heart rate inside the workout
    strength_hint: bool


@dataclass(frozen=True)
class LoadContext:
    """Step 5: the load of the last 28 days, described and not rated. A day without a workout has
    strain 0. A day without a result (see `days_without_value`) is not in the numbers.
    """

    days_with_value: int  # of the 28 days, the day included
    days_without_value: int
    mean_day: float | None  # mean strain of a day over the days with a value
    sum_7: float  # strain of the last 7 days, the day included
    mean_week: float | None  # the sum of the 28 days divided by 4


@dataclass(frozen=True)
class StrainResult:
    day: date
    formula_version: str
    number: float | None
    strain: float | None  # sum of the TRIMP of the workouts that start on the day
    reasons: tuple[str, ...]  # why there is no number, or what the day is without
    workouts: tuple[WorkoutLoad, ...]
    max_heart_rate: float | None
    max_heart_rate_estimated: bool
    resting_heart_rate: float | None
    resting_source: str | None  # `baseline` or `profile`
    hints: tuple[str, ...]
    context: LoadContext | None
    skipped_samples: int = 0  # rows that the reader could not use
    duplicates_ignored: int = 0  # workouts that start on the day and lost against an overlapping workout


# --- Steps 1 and 2 -------------------------------------------------------------------------------


def max_heart_rate(profile_max: float | None, year_of_birth: int | None, day: date) -> MaxHeartRate | None:
    """Step 1. The value of the profile, else 208 - 0.7 x age (an estimate), else None.

    Convention (docs/scores/strain.md, step 1): the age is the year of `day` minus the year of birth. The data holds no date of
    birth. The value never rises from a workout.
    """
    if profile_max is not None:
        return MaxHeartRate(float(profile_max), estimated=False)
    if year_of_birth is None or day.year < year_of_birth:
        return None
    return MaxHeartRate(TANAKA_INTERCEPT - TANAKA_SLOPE * (day.year - year_of_birth), estimated=True)


def resting_heart_rate(
    nights: Mapping[date, NightData | None], day: date, profile_resting: float | None
) -> tuple[float, str] | None:
    """Step 2. The mean sleeping heart rate of the baseline (the same baseline as the recovery:
    14 nights or more), else the value of the profile, else None. Returns the value and its source.
    """
    mean, _ = baseline_heart_rate(nights, day)
    if mean is not None:
        return mean, RESTING_FROM_BASELINE
    if profile_resting is not None:
        return float(profile_resting), RESTING_FROM_PROFILE
    return None


# --- Step 3 --------------------------------------------------------------------------------------


def sex_coefficients(sex: str | None) -> tuple[float, float] | None:
    """The factor and the exponent of the formula for the sex of the profile.

    Convention (docs/scores/strain.md, step 3): without a sex the coach gives no strain number
    and the reason `no_sex`: the coach does not assume a sex. If the decision changes, it changes
    here and nowhere else.
    """
    if sex == "male":
        return MEN
    if sex == "female":
        return WOMEN
    return None


def heart_rate_values(samples: Sequence[HeartRateSample], workout: Workout) -> list[tuple[datetime, float]]:
    """The heart rate values inside the workout, in time order. A sample with `points` gives one
    value for each point, at `start` + offset. A sample without points gives its value at `start`.
    A value counts if it is not before the start and before the end of the workout.
    """
    values = []
    for sample in samples:
        if sample.points:
            values += [(sample.start + timedelta(seconds=offset), value) for offset, value in sample.points]
        else:
            values.append((sample.start, sample.value))
    return sorted((t, v) for t, v in values if workout.start <= t < workout.end)


def trimp(
    values: Sequence[tuple[datetime, float]],
    workout_end: datetime,
    resting: float,
    maximum: float,
    coefficients: tuple[float, float],
) -> float:
    """The TRIMP of one workout. `values` come from `heart_rate_values`.

    The time of a value is the time to the next value, at most 5 minutes. The last value runs to
    the end of the workout (convention, docs/scores/strain.md, step 3). The fraction of the heart rate
    reserve has a minimum of 0 and a maximum of 1.
    """
    factor, exponent = coefficients
    total = 0.0
    for i, (moment, rate) in enumerate(values):
        following = values[i + 1][0] if i + 1 < len(values) else workout_end
        minutes = min(following - moment, MAX_SAMPLE_TIME).total_seconds() / 60.0
        fraction = min(1.0, max(0.0, (rate - resting) / (maximum - resting)))
        total += minutes * fraction * factor * math.exp(exponent * fraction)
    return total


# --- Step 4: workouts that overlap ---------------------------------------------------------------


def workouts_overlap(a: Workout, b: Workout) -> bool:
    """Two workouts overlap if they share time. Workouts that only touch do not overlap."""
    return a.start < b.end and b.start < a.end


def _priority(data: WorkoutData) -> tuple:
    """The order in which overlapping workouts of different sources are tried. Convention: first
    a workout with heart rate values that the strain can use (`heart_rate_values`), then the
    longer workout, then the earlier start, then the names of the source. The last two make the
    order stable."""
    w = data.workout
    source = w.source or Source("")
    return (
        not heart_rate_values(data.heart_rates, w),
        -(w.end - w.start),
        w.start,
        source.bundle_id,
        source.product_type or "",
        w.end,
        w.activity,
    )


def drop_duplicate_workouts(workouts: Sequence[WorkoutData]) -> tuple[list[WorkoutData], list[WorkoutData]]:
    """Two apps can record the same workout. Convention (docs/scores/strain.md, step 4): if two
    workouts of different sources overlap, only one counts. Workouts of the same source all count,
    also if they overlap.

    The workouts are tried in the order of `_priority`. A workout is dropped if it overlaps a
    workout that is already kept and has a different source. A dropped workout does not drop
    another workout. This also settles a chain A-B-C: B is dropped by A and does not drop C.
    Returns the kept workouts and the dropped workouts, each in time order.
    """
    kept: list[WorkoutData] = []
    dropped: list[WorkoutData] = []
    for data in sorted(workouts, key=_priority):
        loses = any(
            other.workout.source != data.workout.source and workouts_overlap(other.workout, data.workout)
            for other in kept
        )
        (dropped if loses else kept).append(data)
    by_time = lambda d: (d.workout.start, d.workout.end)
    return sorted(kept, key=by_time), sorted(dropped, key=by_time)


# --- Steps 4 to 6 --------------------------------------------------------------------------------


def number_from(strain: float) -> float:
    """Step 6: 100 x (1 - e^(-strain / 100))."""
    return 100.0 * (1.0 - math.exp(-strain / CURVE_DIVISOR))


@dataclass(frozen=True)
class _Day:
    strain: float | None
    reasons: tuple[str, ...]
    workouts: tuple[WorkoutLoad, ...]
    maximum: MaxHeartRate | None
    resting: tuple[float, str] | None


def _day(
    day: date,
    workouts: Sequence[WorkoutData],
    nights: Mapping[date, NightData | None],
    default_time_zone: str,
    sex: str | None,
    profile_max: float | None,
    year_of_birth: int | None,
    profile_resting: float | None,
) -> _Day:
    """Steps 1 to 4 for one day. Only the workouts that start on `day` count (step 4)."""
    today = sorted(
        (w for w in workouts if workout_day(w.workout.start, w.workout.time_zone, default_time_zone) == day),
        key=lambda w: w.workout.start,
    )
    if not today:  # Convention (docs/scores/strain.md, step 4): a day without a workout needs no profile value. Strain is 0.
        return _Day(0.0, (), (), None, None)
    maximum = max_heart_rate(profile_max, year_of_birth, day)
    resting = resting_heart_rate(nights, day, profile_resting)
    coefficients = sex_coefficients(sex)
    reasons = []
    if maximum is None:
        reasons.append(NO_MAX_HEART_RATE)
    if resting is None:
        reasons.append(NO_RESTING_HEART_RATE)
    if coefficients is None:
        reasons.append(NO_SEX)
    if maximum is not None and resting is not None and resting[0] >= maximum.value:
        reasons.append(HEART_RATE_RANGE_INVALID)  # the fraction would divide by 0 or by a negative number
    ready = maximum is not None and resting is not None and coefficients is not None and not reasons
    loads, total, with_heart_rate = [], 0.0, 0
    for w in today:
        values = heart_rate_values(w.heart_rates, w.workout)
        trimp_value = None
        if ready and values:
            trimp_value = trimp(values, w.workout.end, resting[0], maximum.value, coefficients)  # type: ignore[index, union-attr, arg-type]
            total += trimp_value
            with_heart_rate += 1
        loads.append(
            WorkoutLoad(
                w.workout.start,
                w.workout.end,
                w.workout.activity,
                trimp_value,
                len(values),
                w.workout.activity in STRENGTH_ACTIVITIES,
            )
        )
    if ready and any(load.heart_rate_values == 0 for load in loads):
        reasons.append(WORKOUT_WITHOUT_HEART_RATE)  # the day is incomplete; the number stays
    # Convention (docs/scores/strain.md, step 4): if no workout of the day has a heart rate, there is no value, not a 0.
    value = total if ready and with_heart_rate else None
    return _Day(value, tuple(reasons), tuple(loads), maximum, resting)


def _context(day: date, strains: Mapping[date, float | None]) -> LoadContext:
    days = [day - timedelta(days=n) for n in range(CONTEXT_DAYS)]
    known = [strains[d] for d in days if strains.get(d) is not None]
    week = [strains[d] for d in days[:WEEK_DAYS] if strains.get(d) is not None]
    return LoadContext(
        days_with_value=len(known),
        days_without_value=CONTEXT_DAYS - len(known),
        mean_day=statistics.fmean(known) if known else None,  # type: ignore[arg-type]
        sum_7=sum(week),  # type: ignore[arg-type]
        mean_week=sum(known) / (CONTEXT_DAYS / WEEK_DAYS) if known else None,  # type: ignore[arg-type]
    )


def strain(
    day: date,
    workouts: Sequence[WorkoutData],
    nights: Mapping[date, NightData | None],
    *,
    default_time_zone: str,
    sex: str | None = None,
    max_heart_rate: float | None = None,
    year_of_birth: int | None = None,
    resting_heart_rate: float | None = None,
) -> StrainResult:
    """The strain of one day.

    `workouts`: the workouts of the days `day - 27` to `day` with their heart rate samples. The
    result lists the workouts of `day`. The other days give the context of step 5. Workouts that
    overlap are settled first, for all days (`drop_duplicate_workouts`).
    `nights`: the data of each day from `day - 61` to `day - 7`. The baseline of each of the 28
    days is the 28 nights from 34 to 7 days before that day. A day without a main sleep is
    missing or None. The sleeping heart rate needs 30 samples in a night, as in the recovery.
    The last four arguments are the profile: plain values, so that no profile type is needed here.
    """
    profile = {
        "default_time_zone": default_time_zone,
        "sex": sex,
        "profile_max": max_heart_rate,
        "year_of_birth": year_of_birth,
        "profile_resting": resting_heart_rate,
    }
    kept, dropped = drop_duplicate_workouts(workouts)
    days = {d: _day(d, kept, nights, **profile) for d in _context_days(day)}
    today = days[day]
    duplicates = sum(
        1 for w in dropped if workout_day(w.workout.start, w.workout.time_zone, default_time_zone) == day
    )
    hints = (STRENGTH_HINT,) if any(load.strength_hint for load in today.workouts) else ()
    return StrainResult(
        day=day,
        formula_version=STRAIN_FORMULA_VERSION,
        number=number_from(today.strain) if today.strain is not None else None,
        strain=today.strain,
        reasons=today.reasons,
        workouts=today.workouts,
        max_heart_rate=today.maximum.value if today.maximum else None,
        max_heart_rate_estimated=today.maximum.estimated if today.maximum else False,
        resting_heart_rate=today.resting[0] if today.resting else None,
        resting_source=today.resting[1] if today.resting else None,
        hints=hints,
        context=_context(day, {d: v.strain for d, v in days.items()}),
        duplicates_ignored=duplicates,
    )


def _context_days(day: date) -> list[date]:
    return [day - timedelta(days=n) for n in range(CONTEXT_DAYS)]
