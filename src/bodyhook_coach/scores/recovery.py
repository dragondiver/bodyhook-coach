"""The recovery score. Pure functions: no database, no clock.

Rules: docs/scores/recovery.md, steps 1 to 8, and the "Baseline" rule in docs/scores/README.md.
The reader (reader.py) loads the samples. This module only calculates.
"""

import math
import statistics
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from itertools import pairwise

from .sleep import Source

RECOVERY_FORMULA_VERSION = "recovery-4"

# Step 1. Mark: Convention.
MIN_INTERVAL_MS = 300.0
MAX_INTERVAL_MS = 2000.0
MAX_CHANGE = 0.20  # an interval that differs more than 20 % from the interval before is removed
# Steps 2 to 5.
MIN_SERIES = 2  # series for a night value of RMSSD
MIN_HEART_RATE_SAMPLES = 30  # samples for the sleeping heart rate of a night
WEEK_NIGHTS = 7
MIN_WEEK_NIGHTS = 5
BASELINE_NIGHTS = 28
MIN_BASELINE_NIGHTS = 14
RANGE_SD = 0.5  # normal range: mean plus and minus 0.5 standard deviations
# Step 7.
Z_SCALE = 50.0
# Step 8.
HINT_SD = 2.0

# Reason codes. The first four are in docs/scores/recovery.md. The last two are proposed there.
NO_BASELINE = "no_baseline"
TOO_FEW_NIGHTS = "too_few_nights"
NO_HEARTBEAT_SERIES = "no_heartbeat_series"
NO_SLEEP = "no_sleep"
NO_HEART_RATE = "no_heart_rate"  # proposed: the mirror of `no_heartbeat_series`
NO_BASELINE_VARIATION = "no_baseline_variation"  # proposed: the standard deviation of the baseline is 0

BELOW, IN_RANGE, ABOVE = "below", "in", "above"


@dataclass(frozen=True)
class HeartbeatSeries:
    start: datetime
    beats: tuple[float, ...]  # seconds after `start`
    gaps: tuple[int, ...] = ()  # index of each beat that comes after a gap
    source: Source | None = None


@dataclass(frozen=True)
class Reading:
    """One value of `heart_rate`, `respiratory_rate` or `sleeping_wrist_temperature`."""

    start: datetime
    end: datetime
    value: float
    source: Source | None = None


class _AllSources:
    def __repr__(self) -> str:
        return "ALL_SOURCES"


ALL_SOURCES = _AllSources()  # `NightData.source`: no filter, the samples of all sources count


@dataclass(frozen=True)
class NightData:
    """The samples around the main sleep of one day. The lists can hold more than the sleep:
    the calculation keeps what belongs to the night.
    """

    start: datetime  # of the main sleep
    end: datetime
    series: Sequence[HeartbeatSeries] = ()
    heart_rates: Sequence[Reading] = ()
    respiratory_rates: Sequence[Reading] = ()
    wrist_temperatures: Sequence[Reading] = ()
    # The source of the main sleep. Only samples of this source count for the night (series, heart
    # rate, respiratory rate, wrist temperature). No default: a caller that wants no filter passes
    # `ALL_SOURCES`.
    source: Source | _AllSources = field(kw_only=True)


@dataclass(frozen=True)
class Measurement:
    """One of the two measurements, with its week, its baseline and its rating."""

    night_value: float | None  # of the day
    mean_7: float | None
    nights_7: int  # nights with a value in the last 7 nights
    baseline_mean: float | None
    baseline_sd: float | None
    baseline_nights: int
    low: float | None  # the normal range
    high: float | None
    rating: str | None  # below, in or above the normal range
    z: float | None  # as in step 7, without the change of the sign for the heart rate
    reason: str | None  # why this measurement is not in the number
    night_count: int = 0  # of the day: series with an RMSSD (HRV) or heart rate samples (heart rate)
    # Of the day, HRV only: exp of the mean of ln RMSSD, so the geometric mean of the RMSSD values.
    night_value_ms: float | None = None


@dataclass(frozen=True)
class Hint:
    kind: str  # `respiratory_rate` or `wrist_temperature`
    direction: str  # above or below the baseline
    value: float  # of the night
    baseline_mean: float
    baseline_sd: float


@dataclass(frozen=True)
class RecoveryResult:
    day: date
    formula_version: str
    number: float | None
    reason: str | None
    hrv: Measurement  # mean of ln RMSSD (RMSSD in ms); `night_value_ms` is in ms
    heart_rate: Measurement  # sleeping heart rate in count/min
    hints: tuple[Hint, ...]
    min_week_nights: int = MIN_WEEK_NIGHTS
    min_baseline_nights: int = MIN_BASELINE_NIGHTS
    skipped_samples: int = (
        0  # rows of heart rate, series, respiratory rate and temperature that the reader could not use
    )


# --- Step 1 --------------------------------------------------------------------------------------


def rmssd(series: HeartbeatSeries) -> float | None:
    """RMSSD in ms of one series, or None if no pair of intervals is left.

    Intervals are the differences of adjacent beats. There is none across a gap. A removed interval
    leaves a hole, and the difference of the two intervals around a hole is not a successive
    difference, so it is not used.
    """
    beats = series.beats
    gaps = set(series.gaps)
    # intervals[i] is the interval that ends at beat i + 1, or None for a gap. The rounding to a
    # millionth of a millisecond removes the noise of the float, so that 1200.0 is not 1200.0000000000002.
    intervals: list[float | None] = [
        None if (i + 1) in gaps else round((beats[i + 1] - beats[i]) * 1000.0, 6)
        for i in range(len(beats) - 1)
    ]
    kept: list[float | None] = []
    for i, interval in enumerate(intervals):
        before = intervals[i - 1] if i > 0 else None  # the interval before it, as recorded
        ok = interval is not None and MIN_INTERVAL_MS <= interval <= MAX_INTERVAL_MS
        if ok and before is not None and abs(interval - before) > MAX_CHANGE * before:
            ok = False
        kept.append(interval if ok else None)
    squares = [(b - a) ** 2 for a, b in pairwise(kept) if a is not None and b is not None]
    if not squares:
        return None
    value = math.sqrt(sum(squares) / len(squares))
    return value if value > 0 else None  # the logarithm of 0 does not exist


# --- Steps 2 and 3 -------------------------------------------------------------------------------


def _inside(start: datetime, night: NightData) -> bool:
    return night.start <= start < night.end


def _from_main_source(sample: HeartbeatSeries | Reading, night: NightData) -> bool:
    """Convention (docs/scores/recovery.md): a night uses the source of its main sleep only."""
    return night.source is ALL_SOURCES or sample.source == night.source


def _night_heart_rates(night: NightData) -> list[Reading]:
    return [r for r in night.heart_rates if _inside(r.start, night) and _from_main_source(r, night)]


def _night_ln_rmssd(night: NightData) -> list[float]:
    return [
        math.log(r)
        for s in night.series
        if _inside(s.start, night) and _from_main_source(s, night) and (r := rmssd(s)) is not None
    ]


def night_hrv(night: NightData) -> float | None:
    """Step 2: the mean of ln RMSSD of the series in the main sleep. At least 2 series."""
    values = _night_ln_rmssd(night)
    return statistics.fmean(values) if len(values) >= MIN_SERIES else None


def night_heart_rate(night: NightData) -> float | None:
    """Step 3: the mean of the `heart_rate` samples in the main sleep. At least 30 samples."""
    values = [r.value for r in _night_heart_rates(night)]
    return statistics.fmean(values) if len(values) >= MIN_HEART_RATE_SAMPLES else None


def _overlapping_mean(readings: Sequence[Reading], night: NightData) -> float | None:
    """A reading of the hints counts for the night if it overlaps the main sleep. A temperature
    sample covers the whole night and can start before the first sleep sample.
    """
    values = [
        r.value
        for r in readings
        if r.start < night.end
        and (r.end > night.start or r.start >= night.start)
        and _from_main_source(r, night)
    ]
    return statistics.fmean(values) if values else None


def night_respiratory_rate(night: NightData) -> float | None:
    return _overlapping_mean(night.respiratory_rates, night)


def night_wrist_temperature(night: NightData) -> float | None:
    return _overlapping_mean(night.wrist_temperatures, night)


# --- Steps 4 to 7 --------------------------------------------------------------------------------


def _split(values: Mapping[date, float | None], day: date) -> tuple[list[float], list[float]]:
    """The values of the last 7 nights and of the 28 nights before them."""
    week = [values.get(day - timedelta(days=n)) for n in range(WEEK_NIGHTS)]
    baseline = [values.get(day - timedelta(days=WEEK_NIGHTS + n)) for n in range(BASELINE_NIGHTS)]
    return [v for v in week if v is not None], [v for v in baseline if v is not None]


def measure(values: Mapping[date, float | None], day: date) -> Measurement:
    """Steps 4 to 6 and the z value of step 7 for one measurement. `values`: night value by day."""
    week, baseline = _split(values, day)
    night_value = values.get(day)
    mean_7 = statistics.fmean(week) if len(week) >= MIN_WEEK_NIGHTS else None
    if len(baseline) < MIN_BASELINE_NIGHTS:
        return Measurement(
            night_value, mean_7, len(week), None, None, len(baseline), None, None, None, None, NO_BASELINE
        )
    mean = statistics.fmean(baseline)
    sd = statistics.stdev(baseline)
    low, high = mean - RANGE_SD * sd, mean + RANGE_SD * sd
    if mean_7 is None:
        return Measurement(
            night_value, None, len(week), mean, sd, len(baseline), low, high, None, None, TOO_FEW_NIGHTS
        )
    rating = BELOW if mean_7 < low else ABOVE if mean_7 > high else IN_RANGE
    if sd == 0:
        return Measurement(
            night_value,
            mean_7,
            len(week),
            mean,
            sd,
            len(baseline),
            low,
            high,
            rating,
            None,
            NO_BASELINE_VARIATION,
        )
    z = (mean_7 - mean) / sd
    return Measurement(night_value, mean_7, len(week), mean, sd, len(baseline), low, high, rating, z, None)


def number_from(z_values: Sequence[float]) -> float:
    """Step 7, items 3 and 4: the mean of the z values, then 50 + 50 z, from 0 to 100."""
    z = statistics.fmean(z_values)
    return min(100.0, max(0.0, 50.0 + Z_SCALE * z))


# --- Step 8 --------------------------------------------------------------------------------------


def _hint(kind: str, values: Mapping[date, float | None], day: date) -> Hint | None:
    value = values.get(day)
    _, baseline = _split(values, day)
    if value is None or len(baseline) < MIN_BASELINE_NIGHTS:
        return None
    mean, sd = statistics.fmean(baseline), statistics.stdev(baseline)
    if sd > 0 and abs(value - mean) > HINT_SD * sd:
        return Hint(kind, "above" if value > mean else "below", value, mean, sd)
    return None


# --- The score -----------------------------------------------------------------------------------


def _by_day(
    nights: Mapping[date, NightData | None],
    days: Sequence[date],
    night_value: Callable[[NightData], float | None],
) -> dict[date, float | None]:
    return {d: night_value(n) for d in days if (n := nights.get(d)) is not None}


def recovery(day: date, nights: Mapping[date, NightData | None]) -> RecoveryResult:
    """The recovery of one day.

    `nights`: the data of each day from 34 days before `day` up to `day`. A day without a main
    sleep is missing or None. The last 7 nights are the nights of the days `day - 6` to `day`.
    The 28 nights of the baseline are the nights of the days `day - 34` to `day - 7`.
    """
    days = [day - timedelta(days=n) for n in range(WEEK_NIGHTS + BASELINE_NIGHTS)]
    hrv = measure(_by_day(nights, days, night_hrv), day)
    heart_rate = measure(_by_day(nights, days, night_heart_rate), day)
    today = nights.get(day)

    if today is None:
        return RecoveryResult(day, RECOVERY_FORMULA_VERSION, None, NO_SLEEP, hrv, heart_rate, ())

    hrv = replace(
        hrv,
        night_count=len(_night_ln_rmssd(today)),
        night_value_ms=math.exp(hrv.night_value) if hrv.night_value is not None else None,
    )
    heart_rate = replace(heart_rate, night_count=len(_night_heart_rates(today)))
    hints = tuple(
        h
        for h in (
            _hint("respiratory_rate", _by_day(nights, days, night_respiratory_rate), day),
            _hint("wrist_temperature", _by_day(nights, days, night_wrist_temperature), day),
        )
        if h is not None
    )

    parts = [(hrv, 1.0), (heart_rate, -1.0)]  # a lower sleeping heart rate gives a higher number
    z_values = [m.z * sign for m, sign in parts if m.z is not None]
    if not z_values:
        return RecoveryResult(
            day, RECOVERY_FORMULA_VERSION, None, _no_number_reason(hrv, heart_rate), hrv, heart_rate, hints
        )
    # The result has a reason only if a measurement does not exist at all: no night in 35 days has
    # a value. If a measurement exists and is out for another cause, its own `reason` says why.
    reason = None
    if hrv.z is None and _has_no_value(hrv):
        reason = NO_HEARTBEAT_SERIES
    elif heart_rate.z is None and _has_no_value(heart_rate):
        reason = NO_HEART_RATE
    return RecoveryResult(
        day, RECOVERY_FORMULA_VERSION, number_from(z_values), reason, hrv, heart_rate, hints
    )


def baseline_heart_rate(nights: Mapping[date, NightData | None], day: date) -> tuple[float | None, int]:
    """The mean sleeping heart rate of the baseline of `day` (the 28 nights before the last 7
    nights) and the number of nights in it. The mean is None with fewer than 14 nights. Strain
    uses it as the resting heart rate (docs/scores/strain.md, step 2).
    """
    days = [day - timedelta(days=n) for n in range(WEEK_NIGHTS + BASELINE_NIGHTS)]
    m = measure(_by_day(nights, days, night_heart_rate), day)
    return m.baseline_mean, m.baseline_nights


def _has_no_value(m: Measurement) -> bool:
    return m.nights_7 + m.baseline_nights == 0


def _no_number_reason(a: Measurement, b: Measurement) -> str:
    """Both measurements are out. The reasons come in the order of the table in the document."""
    reasons = {a.reason, b.reason}
    if NO_BASELINE in reasons and not any(m.baseline_nights >= MIN_BASELINE_NIGHTS for m in (a, b)):
        return NO_BASELINE
    if TOO_FEW_NIGHTS in reasons:
        return TOO_FEW_NIGHTS
    return NO_BASELINE_VARIATION  # the only cause left: a measurement with a baseline but SD 0
