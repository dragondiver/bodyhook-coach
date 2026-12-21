"""Reads sleep samples from the store, read-only, and hands them to the pure functions."""

import json
from datetime import UTC, date, datetime, timedelta

from ..store import Store
from .day import day_bounds
from .sleep import SleepDay, SleepSample, Source, sleep_days

# A day in a zone other than the default starts up to 26 hours away from the default day. The
# pure functions decide the day exactly, so the reader loads more than needed.
MARGIN = timedelta(hours=26)
# No sleep sample is longer than this. It gives the query a lower bound on `start`, so that the
# index does not read each earlier sample of the type.
MAX_SAMPLE_LENGTH = timedelta(hours=48)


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
