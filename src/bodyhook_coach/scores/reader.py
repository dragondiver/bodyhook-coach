"""Reads samples from the store, read-only, and hands them to the pure functions.

`read_day` reads the three scores of one day. `read_trend` reads a period: it uses the same
functions for each day, but its `PeriodSamples` loads and parses each row one time.
"""

import json
import math
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from typing import Protocol

from ..profile import Profile
from .day import day_bounds
from .recovery import (
    BASELINE_NIGHTS,
    WEEK_NIGHTS,
    HeartbeatSeries,
    NightData,
    Reading,
    RecoveryResult,
    recovery,
)
from .sleep import SleepDay, SleepSample, Source, sleep_days
from .sleep_score import DEFAULT_TARGET_HOURS, REGULARITY_NIGHTS, SleepScore, sleep_score
from .strain import (
    CONTEXT_DAYS,
    HeartRateSample,
    StrainResult,
    Workout,
    WorkoutData,
    strain,
)

# A day in a zone other than the default starts up to 26 hours away from the default day. The
# pure functions decide the day exactly, so the reader loads more than needed.
MARGIN = timedelta(hours=26)
# No sleep sample is longer than this. It gives the query a lower bound on `start`, so that the
# index does not read each earlier sample of the type.
MAX_SAMPLE_LENGTH = timedelta(hours=48)
# The same for the types of the recovery. Heart rate samples and heartbeat series are short. A
# smaller floor keeps the query for each night from reading a day of heart rate before it.
MAX_VITAL_SAMPLE_LENGTH = timedelta(hours=24)
# The query starts one millisecond before the span. A sample with `points` that ends at the start of
# the span does not overlap it, but its last point can lie at the start, and that point counts.
# The calculation drops the values that are before the span.
QUERY_SLACK = timedelta(milliseconds=1)


class Samples(Protocol):
    """What the readers of one day need: a `Store`, a `Reader` or a `PeriodSamples`."""

    def samples_overlapping(self, sample_type: str, start: str, end: str, start_floor: str) -> list[str]: ...


class SampleRows(Samples, Protocol):
    """What a period loads from: a `Store` or a `Reader`."""

    def rows_overlapping(
        self, sample_type: str, start: str, end: str, start_floor: str
    ) -> list[tuple[str, str, str]]: ...


def parse_time(text: str) -> datetime:
    """A time of the data format. The format has a `Z` suffix; Python 3.11+ reads it. A time
    without a zone is not valid: the calculation would compare it with times that have one."""
    instant = datetime.fromisoformat(text)
    if instant.tzinfo is None:
        raise ValueError("time has no time zone")
    return instant


def format_time(instant: datetime) -> str:
    return instant.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def parse_source(data: dict) -> Source:
    """The source identity of a sample: `bundle_id` and `product_type`, the same for each type."""
    source = data.get("source") or {}
    return Source(source.get("bundle_id", ""), source.get("product_type"))


def to_sample(raw: str) -> SleepSample | None:
    data = json.loads(raw)
    source = parse_source(data)  # first: a row that is not an object raises here and is skipped
    if "stage" not in data:
        return None
    return SleepSample(
        start=parse_time(data["start"]),
        end=parse_time(data["end"]),
        stage=data["stage"],
        source=source,
        time_zone=data.get("time_zone"),
    )


# What a row of the store can do wrong: not JSON, a field missing, a field of the wrong type, a
# time without a zone or with a number that is too large. JSONDecodeError is a ValueError.
UNUSABLE_ROW = (ValueError, TypeError, KeyError, AttributeError, OverflowError)


def read_sleep_samples(
    store: Samples,
    first_day: date,
    last_day: date,
    default_time_zone: str,
    skipped: list[int] | None = None,
) -> list[SleepSample]:
    """The sleep samples that can belong to a night that ends from `first_day` to `last_day`.

    A row that cannot be parsed is skipped. `skipped[0]` counts such rows, if the caller gives it.
    """
    skipped = [0] if skipped is None else skipped
    return _load(
        store,
        "sleep",
        window_start(first_day, default_time_zone),
        day_bounds(last_day, default_time_zone)[1] + MARGIN,
        to_sample,
        MAX_SAMPLE_LENGTH,
        skipped,
        slack=timedelta(0),
    )


def window_start(first_day: date, default_time_zone: str) -> datetime:
    return day_bounds(first_day, default_time_zone)[0] - MARGIN


def read_sleep_days(
    store: Samples,
    first_day: date,
    last_day: date,
    default_time_zone: str,
    skipped: list[int] | None = None,
) -> list[SleepDay]:
    samples = read_sleep_samples(store, first_day, last_day, default_time_zone, skipped)
    return sleep_days(
        samples, first_day, last_day, default_time_zone, window_start(first_day, default_time_zone)
    )


def _number(value) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


def parse_series(raw: str) -> HeartbeatSeries | None:
    data = json.loads(raw)
    if "beats" not in data:
        return None
    beats, gaps = data["beats"], data.get("gaps", [])
    if not all(_number(b) for b in beats) or not all(isinstance(g, int) for g in gaps):
        raise ValueError("beats or gaps are not usable")
    return HeartbeatSeries(parse_time(data["start"]), tuple(beats), tuple(gaps), parse_source(data))


def parse_reading(raw: str) -> Reading | None:
    data = json.loads(raw)
    if "value" not in data:
        return None
    if not _number(data["value"]):  # also NaN and infinity
        raise ValueError("value is not a finite number")
    return Reading(parse_time(data["start"]), parse_time(data["end"]), data["value"], parse_source(data))


UNREADABLE = object()  # the result of a row that cannot be parsed


def _parse(parse, raw: str):
    try:
        return parse(raw)
    except UNUSABLE_ROW:
        return UNREADABLE


def _load(
    store: Samples,
    sample_type: str,
    start: datetime,
    end: datetime,
    parse,
    floor: timedelta,
    skipped: list[int],
    slack: timedelta = QUERY_SLACK,
) -> list:
    """The parsed samples. A row that cannot be parsed is skipped and counted in `skipped[0]`. The
    count has no content of the row. `store` is a `Store`, a `Reader` or a `PeriodSamples`."""
    start = start - slack
    rows = store.samples_overlapping(
        sample_type, format_time(start), format_time(end), format_time(start - floor)
    )
    parse_row = getattr(store, "parse", _parse)
    result = []
    for raw in rows:
        sample = parse_row(parse, raw)
        if sample is UNREADABLE:
            skipped[0] += 1
        elif sample is not None:
            result.append(sample)
    return result


def read_recovery(store: Samples, day: date, default_time_zone: str) -> RecoveryResult:
    """The recovery of `day`. One query for the sleep, two for each night with a main sleep (heart
    rate and heartbeat series, only the span of that sleep), and one each for the respiratory rate
    and the wrist temperature over all nights. A day costs at most 1 + 2 * 35 + 2 = 73 queries.
    """
    first = day - timedelta(days=WEEK_NIGHTS + BASELINE_NIGHTS - 1)
    skipped = [0]  # rows that could not be read
    sleeps = {
        d.day: d.main_sleep
        for d in read_sleep_days(store, first, day, default_time_zone, skipped)
        if d.main_sleep
    }
    if not sleeps:
        return replace(recovery(day, {}), skipped_samples=skipped[0])
    # Both types are small: a few values for each night, so one query covers all nights.
    span_start = min(s.start for s in sleeps.values())
    span_end = max(s.end for s in sleeps.values())
    respiratory = _load(
        store, "respiratory_rate", span_start, span_end, parse_reading, MAX_SAMPLE_LENGTH, skipped
    )
    temperature = _load(
        store, "sleeping_wrist_temperature", span_start, span_end, parse_reading, MAX_SAMPLE_LENGTH, skipped
    )
    nights = {}
    for d, sleep in sleeps.items():
        nights[d] = NightData(
            start=sleep.start,
            end=sleep.end,
            source=sleep.source,
            series=_load(
                store,
                "heartbeat_series",
                sleep.start,
                sleep.end,
                parse_series,
                MAX_VITAL_SAMPLE_LENGTH,
                skipped,
            ),
            heart_rates=_load(
                store, "heart_rate", sleep.start, sleep.end, parse_reading, MAX_VITAL_SAMPLE_LENGTH, skipped
            ),
            respiratory_rates=[r for r in respiratory if r.start < sleep.end and r.end >= sleep.start],
            wrist_temperatures=[r for r in temperature if r.start < sleep.end and r.end >= sleep.start],
        )
    return replace(recovery(day, nights), skipped_samples=skipped[0])


def read_sleep_score(
    store: Samples, day: date, default_time_zone: str, target_hours: float = DEFAULT_TARGET_HOURS
) -> SleepScore:
    """The sleep score of `day`. One query: the sleep samples of the last 7 nights. A row that cannot
    be read is skipped and counted in `skipped_samples`."""
    first = day - timedelta(days=REGULARITY_NIGHTS - 1)
    skipped = [0]
    days = read_sleep_days(store, first, day, default_time_zone, skipped)
    return replace(sleep_score(days, day, target_hours), skipped_samples=skipped[0])


def parse_workout(raw: str) -> Workout | None:
    data = json.loads(raw)
    if "activity" not in data:
        return None
    activity = data["activity"]
    if not isinstance(activity, str):
        raise TypeError("activity is not a text")
    time_zone = data.get("time_zone")
    if time_zone is not None and not isinstance(time_zone, str):
        raise TypeError("time_zone is not a text")
    return Workout(
        parse_time(data["start"]), parse_time(data["end"]), activity, time_zone, parse_source(data)
    )


def parse_heart_rate_sample(raw: str) -> HeartRateSample | None:
    data = json.loads(raw)
    if "value" not in data:
        return None
    if not _number(data["value"]):
        raise ValueError("value is not a finite number")
    points = tuple((p["offset_s"], p["value"]) for p in data.get("points", []))
    if not all(_number(offset) and offset >= 0 and _number(value) for offset, value in points):
        raise ValueError("points are not usable")
    return HeartRateSample(parse_time(data["start"]), parse_time(data["end"]), data["value"], points)


def read_strain(store: Samples, day: date, profile: Profile) -> StrainResult:
    """The strain of `day`. Queries, all read-only:

    - 1 for the workouts of the last 28 days,
    - 1 for each of those workouts for the heart rate, only inside the workout (W queries),
    - if there is a workout: 1 for the sleep and 1 for each night from 61 to 7 days before `day`
      that has a main sleep, for the heart rate inside that sleep (at most 55 queries).

    A day without a workout in 28 days costs 1 query. A day with 10 workouts and 55 nights costs
    1 + 10 + 1 + 55 = 67. The nights for the resting heart rate go back 61 days, because the
    comparison of step 5 needs the baseline of each of the 28 days. A row that cannot be read is
    skipped and counted in `skipped_samples`.
    """
    zone = profile.time_zone
    first = day - timedelta(days=CONTEXT_DAYS - 1)
    skipped = [0]
    begin = window_start(first, zone)  # a workout can start up to 26 hours from its day
    end = day_bounds(day, zone)[1] + MARGIN
    workouts = _load(store, "workout", begin, end, parse_workout, MAX_SAMPLE_LENGTH, skipped)
    loaded = [
        WorkoutData(
            w,
            _load(
                store, "heart_rate", w.start, w.end, parse_heart_rate_sample, MAX_VITAL_SAMPLE_LENGTH, skipped
            ),
        )
        for w in workouts
    ]
    nights: dict[date, NightData] = {}
    if loaded:
        sleep_first, sleep_last = (
            first - timedelta(days=WEEK_NIGHTS + BASELINE_NIGHTS - 1),
            day - timedelta(days=WEEK_NIGHTS),
        )
        for d in read_sleep_days(store, sleep_first, sleep_last, zone, skipped):
            if d.main_sleep:
                start, finish = d.main_sleep.start, d.main_sleep.end
                nights[d.day] = NightData(
                    start,
                    finish,
                    source=d.main_sleep.source,
                    heart_rates=_load(
                        store, "heart_rate", start, finish, parse_reading, MAX_VITAL_SAMPLE_LENGTH, skipped
                    ),
                )
    result = strain(
        day,
        loaded,
        nights,
        default_time_zone=zone,
        sex=profile.sex,
        max_heart_rate=profile.max_heart_rate,
        year_of_birth=profile.year_of_birth,
        resting_heart_rate=profile.resting_heart_rate,
    )
    return replace(result, skipped_samples=skipped[0])


# --- One day and a period -------------------------------------------------------------------------


@dataclass(frozen=True)
class DayScores:
    day: date
    recovery: RecoveryResult
    sleep: SleepScore
    strain: StrainResult


def read_day(store: Samples, day: date, profile: Profile) -> DayScores:
    """The three scores of one day, each with its own queries."""
    target = profile.sleep_target_hours
    return DayScores(
        day,
        read_recovery(store, day, profile.time_zone),
        read_sleep_score(store, day, profile.time_zone, DEFAULT_TARGET_HOURS if target is None else target),
        read_strain(store, day, profile),
    )


# These types have few rows, and their query span moves from day to day. A period loads them one
# time for all days. The other types are read inside one sleep or one workout, so the span of the
# query is the same for each day that needs it.
PERIOD_TYPES = ("sleep", "workout", "respiratory_rate", "sleeping_wrist_temperature")
# The days that the scores of one day read before it: the strain reads the sleeping heart rate
# baseline of each of the 28 days of its context.
DAYS_BEFORE = CONTEXT_DAYS - 1 + WEEK_NIGHTS + BASELINE_NIGHTS - 1


class PeriodSamples:
    """The samples for the scores of the days `first_day` to `last_day`.

    It answers `samples_overlapping` like the store, with the same rows in the same order, and reads
    each row one time from the store. It also parses each row one time (`parse`). So the reader
    functions make the same results as with the store.
    """

    def __init__(self, store: SampleRows, first_day: date, last_day: date, default_time_zone: str):
        self._store = store
        begin = window_start(first_day - timedelta(days=DAYS_BEFORE), default_time_zone)
        self._begin = format_time(begin - MAX_SAMPLE_LENGTH)
        self._floor = format_time(begin - 2 * MAX_SAMPLE_LENGTH)
        self._end = format_time(day_bounds(last_day, default_time_zone)[1] + MARGIN)
        self._ranges: dict[str, tuple[list[tuple[str, str, str]], list[str]]] = {}
        self._spans: dict[tuple[str, str, str, str], list[str]] = {}
        self._parsed: dict[tuple, object] = {}

    def samples_overlapping(self, sample_type: str, start: str, end: str, start_floor: str) -> list[str]:
        covered = start >= self._begin and end <= self._end and start_floor >= self._floor
        if sample_type not in PERIOD_TYPES or not covered:
            key = (sample_type, start, end, start_floor)
            if key not in self._spans:
                self._spans[key] = self._store.samples_overlapping(*key)
            return self._spans[key]
        if sample_type not in self._ranges:
            # In the order of the store: by start. The times are the columns that the query uses.
            rows = self._store.rows_overlapping(sample_type, self._begin, self._end, self._floor)
            self._ranges[sample_type] = (rows, [row[0] for row in rows])
        rows, starts = self._ranges[sample_type]
        low, high = bisect_right(starts, start_floor), bisect_left(starts, end)
        # The same condition as the query of the store.
        return [raw for begin, sample_end, raw in rows[low:high] if sample_end > start or begin >= start]

    def parse(self, parse, raw: str):
        key = (parse, raw)
        if key not in self._parsed:
            self._parsed[key] = _parse(parse, raw)
        return self._parsed[key]


def read_trend(store: SampleRows, first_day: date, last_day: date, profile: Profile) -> list[DayScores]:
    """`read_day` for each day from `first_day` to `last_day`, both included, from samples that are
    loaded one time."""
    samples = PeriodSamples(store, first_day, last_day, profile.time_zone)
    return [
        read_day(samples, first_day + timedelta(days=n), profile)
        for n in range((last_day - first_day).days + 1)
    ]
