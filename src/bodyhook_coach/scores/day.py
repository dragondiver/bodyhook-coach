"""The day boundary. docs/scores/README.md, section "Day".

A day is a calendar day from midnight to midnight in the time zone of the user. The time zone
comes from the sample. If the sample has none, or the name is not known, the default is used.
"""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

# Reason code of a day for which the app did not send all data yet (docs/mcp.md).
DAY_NOT_COMPLETE = "day_not_complete"


def resolve_zone(time_zone: str | None, default_time_zone: str) -> ZoneInfo:
    """The zone of a sample, or the default if the sample has none or the name is unknown."""
    if time_zone:
        try:
            return ZoneInfo(time_zone)
        except (ZoneInfoNotFoundError, ValueError):
            pass
    return ZoneInfo(default_time_zone)


def day_of(instant: datetime, time_zone: str | None, default_time_zone: str) -> date:
    """The calendar day of an instant. `instant` must have a time zone."""
    if instant.tzinfo is None:
        raise ValueError("instant must have a time zone")
    return instant.astimezone(resolve_zone(time_zone, default_time_zone)).date()


def night_day(end: datetime, time_zone: str | None, default_time_zone: str) -> date:
    """A night belongs to the day on which it ends."""
    return day_of(end, time_zone, default_time_zone)


def workout_day(start: datetime, time_zone: str | None, default_time_zone: str) -> date:
    """A workout belongs to the day on which it starts."""
    return day_of(start, time_zone, default_time_zone)


def day_bounds(day: date, time_zone: str) -> tuple[datetime, datetime]:
    """Start (included) and end (excluded) of a day. On a day with a clock change, the span is 23 or 25 hours."""
    zone = ZoneInfo(time_zone)
    # Return UTC instants. A difference of two datetimes in the same zone ignores a clock change.
    return (
        datetime.combine(day, time.min, tzinfo=zone).astimezone(UTC),
        datetime.combine(day + timedelta(days=1), time.min, tzinfo=zone).astimezone(UTC),
    )
