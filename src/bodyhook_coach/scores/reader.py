"""Reads sleep samples from the store, read-only, and hands them to the pure functions."""

import json
import math
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

from ..store import Store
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

# A day in a zone other than the default starts up to 26 hours away from the default day. The
# pure functions decide the day exactly, so the reader loads more than needed.
MARGIN = timedelta(hours=26)
# No sleep sample is longer than this. It gives the query a lower bound on `start`, so that the
# index does not read each earlier sample of the type.
MAX_SAMPLE_LENGTH = timedelta(hours=48)
# The same for the types of the recovery. Heart rate samples and heartbeat series are short. A
# smaller floor keeps the query for each night from reading a day of heart rate before it.
MAX_VITAL_SAMPLE_LENGTH = timedelta(hours=24)
# The query uses `end > start`. A sample of length 0 at the start of the sleep would not pass, so
# the query starts one millisecond earlier. The calculation drops what starts before the sleep.
QUERY_SLACK = timedelta(milliseconds=1)


def parse_time(text: str) -> datetime:
    return datetime.fromisoformat(text)  # the format has a `Z` suffix; Python 3.11+ reads it


def format_time(instant: datetime) -> str:
    return instant.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def to_sample(raw: str) -> SleepSample | None:
    data = json.loads(raw)
    source = data.get("source") or {}
    if "stage" not in data:
        return None
    return SleepSample(
        start=parse_time(data["start"]),
        end=parse_time(data["end"]),
        stage=data["stage"],
        source=Source(source.get("bundle_id", ""), source.get("product_type")),
        time_zone=data.get("time_zone"),
    )


def read_sleep_samples(
    store: Store, first_day: date, last_day: date, default_time_zone: str
) -> list[SleepSample]:
    """The sleep samples that can belong to a night that ends from `first_day` to `last_day`."""
    begin = window_start(first_day, default_time_zone)
    end = day_bounds(last_day, default_time_zone)[1] + MARGIN
    floor = format_time(begin - MAX_SAMPLE_LENGTH)
    rows = store.samples_overlapping("sleep", format_time(begin), format_time(end), floor)
    return [s for s in map(to_sample, rows) if s is not None]


def window_start(first_day: date, default_time_zone: str) -> datetime:
    return day_bounds(first_day, default_time_zone)[0] - MARGIN


def read_sleep_days(store: Store, first_day: date, last_day: date, default_time_zone: str) -> list[SleepDay]:
    samples = read_sleep_samples(store, first_day, last_day, default_time_zone)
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
    return HeartbeatSeries(parse_time(data["start"]), tuple(beats), tuple(gaps))


def parse_reading(raw: str) -> Reading | None:
    data = json.loads(raw)
    if "value" not in data:
        return None
    if not _number(data["value"]):  # also NaN and infinity
        raise ValueError("value is not a finite number")
    return Reading(parse_time(data["start"]), parse_time(data["end"]), data["value"])


def _load(
    store: Store,
    sample_type: str,
    start: datetime,
    end: datetime,
    parse,
    floor: timedelta,
    skipped: list[int],
) -> list:
    """The parsed samples. A row that cannot be parsed is skipped and counted in `skipped[0]`. The
    count has no content of the row."""
    start = start - QUERY_SLACK
    rows = store.samples_overlapping(
        sample_type, format_time(start), format_time(end), format_time(start - floor)
    )
    result = []
    for raw in rows:
        try:
            sample = parse(raw)
        except (
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
            OverflowError,
        ):  # JSONDecodeError is a ValueError
            skipped[0] += 1
            continue
        if sample is not None:
            result.append(sample)
    return result


def read_recovery(store: Store, day: date, default_time_zone: str) -> RecoveryResult:
    """The recovery of `day`. One query for the sleep, two for each night with a main sleep (heart
    rate and heartbeat series, only the span of that sleep), and one each for the respiratory rate
    and the wrist temperature over all nights. A day costs at most 1 + 2 * 35 + 2 = 73 queries.
    """
    first = day - timedelta(days=WEEK_NIGHTS + BASELINE_NIGHTS - 1)
    sleeps = {
        d.day: d.main_sleep for d in read_sleep_days(store, first, day, default_time_zone) if d.main_sleep
    }
    if not sleeps:
        return recovery(day, {})
    # Both types are small: a few values for each night, so one query covers all nights.
    skipped = [0]  # rows that could not be read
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
    store: Store, day: date, default_time_zone: str, target_hours: float = DEFAULT_TARGET_HOURS
) -> SleepScore:
    """The sleep score of `day`. One query: the sleep samples of the last 7 nights."""
    first = day - timedelta(days=REGULARITY_NIGHTS - 1)
    return sleep_score(read_sleep_days(store, first, day, default_time_zone), day, target_hours)
