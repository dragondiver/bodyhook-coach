"""The sleep score. Pure functions: no database, no clock.

Rules: docs/scores/sleep.md, steps 1 to 5 and the table "Missing data". The measurements come
from sleep.py (part 1). This module gives the parts, the number and the reason codes.
"""

import math
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from .sleep import ASLEEP_STAGES, MainSleep, Nap, SleepDay

SLEEP_SCORE_FORMULA_VERSION = "sleep-4"

DEFAULT_TARGET_HOURS = 7.0  # lower limit of the target for adults and for older adults (step 1)
# Step 2
EFFICIENCY_FULL = 0.85  # part 100 at this efficiency or more
EFFICIENCY_ZERO = 0.74  # part 0 at this efficiency or less
# Step 3
REGULARITY_NIGHTS = 7
MIN_REGULARITY_NIGHTS = 5
REGULARITY_FULL_MIN = 30.0  # part 100 at this standard deviation or less, in minutes
REGULARITY_ZERO_MIN = 90.0  # part 0 at this standard deviation or more
# Step 4
WEIGHTS = (0.5, 0.3, 0.2)  # duration, efficiency, regularity
WEIGHTS_WITHOUT_REGULARITY = (0.625, 0.375)

# Reason codes of docs/scores/sleep.md
NO_SLEEP = "no_sleep"
NO_STAGES = "no_stages"
NO_AWAKE_SAMPLES = "no_awake_samples"
NO_REGULARITY = "no_regularity"
# Proposed, not in the document: the onset of the sleep is not known, so no part is reliable.
SLEEP_TRUNCATED = "sleep_truncated"


@dataclass(frozen=True)
class Stage:
    minutes: float
    share: float  # of the sleep duration


@dataclass(frozen=True)
class SleepScore:
    day: date
    formula_version: str
    number: float | None
    reasons: tuple[str, ...]  # why the number is missing, or what it does without
    main_sleep: MainSleep | None
    naps: tuple[Nap, ...]
    duration_part: float | None
    efficiency_part: float | None
    regularity_part: float | None
    regularity_sd_min: float | None  # standard deviation of the sleep onset, in minutes
    regularity_nights: int  # nights with a sleep onset among the last 7
    stages: dict[str, Stage]
    skipped_samples: int = 0  # sleep rows that the reader could not use


def _clamp(value: float) -> float:
    return min(100.0, max(0.0, value))


def duration_part(duration_s: float, target_hours: float) -> float:
    """Step 1."""
    return _clamp(100.0 * duration_s / (target_hours * 3600.0))


def efficiency_part(efficiency: float) -> float:
    """Step 2: 100 at 85 % or more, 0 at 74 % or less, a straight line between."""
    if efficiency >= EFFICIENCY_FULL:
        return 100.0
    if efficiency <= EFFICIENCY_ZERO:
        return 0.0
    return 100.0 * (efficiency - EFFICIENCY_ZERO) / (EFFICIENCY_FULL - EFFICIENCY_ZERO)


def regularity_part(sd_minutes: float) -> float:
    """Step 3: 100 at 30 minutes or less, 0 at 90 minutes or more, a straight line between."""
    if sd_minutes <= REGULARITY_FULL_MIN:
        return 100.0
    if sd_minutes >= REGULARITY_ZERO_MIN:
        return 0.0
    return 100.0 * (REGULARITY_ZERO_MIN - sd_minutes) / (REGULARITY_ZERO_MIN - REGULARITY_FULL_MIN)


def clock_minutes(sleep: MainSleep) -> float:
    """The sleep onset as minutes after midnight in the zone of the night."""
    local = sleep.onset.astimezone(ZoneInfo(sleep.time_zone))
    return local.hour * 60 + local.minute + local.second / 60 + local.microsecond / 60e6


def onset_sd_minutes(clock_times: Sequence[float]) -> float:
    """Sample standard deviation of clock times in minutes, around midnight.

    A clock time is a point on a circle of 1440 minutes. Each time is put at its signed distance
    from the circular mean, from -720 to 720 minutes. So 23:30 and 00:30 are 60 minutes apart.
    """
    angles = [t / 1440.0 * 2 * math.pi for t in clock_times]
    mean = math.atan2(sum(math.sin(a) for a in angles), sum(math.cos(a) for a in angles))
    deviations = [
        (math.atan2(math.sin(a - mean), math.cos(a - mean))) / (2 * math.pi) * 1440.0 for a in angles
    ]
    return statistics.stdev(deviations)


def regularity(days: Sequence[SleepDay], day: date) -> tuple[float | None, int]:
    """Standard deviation of the onset over the last 7 nights, and the number of nights it used.

    The standard deviation is None with fewer than 5 nights. A night with a main sleep that may
    be cut off at the start has no reliable onset and does not count.
    """
    first = day - timedelta(days=REGULARITY_NIGHTS - 1)
    times = [
        clock_minutes(d.main_sleep)
        for d in days
        if first <= d.day <= day and d.main_sleep is not None and not d.main_sleep.truncated
    ]
    if len(times) < MIN_REGULARITY_NIGHTS:
        return None, len(times)
    return onset_sd_minutes(times), len(times)


def number_without_awake_samples(sleep: MainSleep) -> str | None:
    """`no_awake_samples` if the source cannot find the time awake, else None.

    A source that writes core, deep or REM samples can: no `awake` sample means 0 minutes awake, and
    the night gets its number. A source with `asleep_unspecified` only cannot: no number. The rule
    itself is `can_measure_time_awake` in sleep.py; the table "Missing data" in docs/scores/sleep.md
    describes it.
    """
    return None if sleep.can_measure_awake else NO_AWAKE_SAMPLES


def _stages(sleep: MainSleep) -> dict[str, Stage]:
    return {
        stage: Stage(sleep.stages_s[stage] / 60.0, sleep.stages_s[stage] / sleep.duration_s)
        for stage in ASLEEP_STAGES
    }


def sleep_score(
    days: Sequence[SleepDay], day: date, target_hours: float = DEFAULT_TARGET_HOURS
) -> SleepScore:
    """The sleep score of `day`. `days`: the `SleepDay` of each day from `day - 6` to `day`.

    `target_hours`: the lower limit of the duration target. 7 hours is the lower limit for adults
    and for older adults. Later the profile of the user gives it.
    """
    today = next((d for d in days if d.day == day), None)
    if today is None or today.main_sleep is None:
        return SleepScore(
            day, SLEEP_SCORE_FORMULA_VERSION, None, (NO_SLEEP,), None, (), None, None, None, None, 0, {}
        )
    sleep = today.main_sleep
    sd, nights = regularity(days, day)
    d_part = duration_part(sleep.duration_s, target_hours)
    e_part = efficiency_part(sleep.efficiency) if sleep.efficiency is not None else None
    r_part = regularity_part(sd) if sd is not None else None
    stages = _stages(sleep)

    reasons: list[str] = []
    blocked = False  # a reason that takes the number away
    if sleep.truncated:  # the main sleep may start earlier than the loaded samples
        reasons.append(SLEEP_TRUNCATED)
        blocked = True
    if (reason := number_without_awake_samples(sleep)) is not None:
        reasons.append(reason)
        blocked = True
    if r_part is None:
        reasons.append(NO_REGULARITY)
    if sleep.stages_s["asleep_unspecified"] == sleep.duration_s:
        reasons.append(NO_STAGES)

    number = None
    if not blocked and e_part is not None:  # without awake samples, e_part is None as well
        if r_part is None:
            number = WEIGHTS_WITHOUT_REGULARITY[0] * d_part + WEIGHTS_WITHOUT_REGULARITY[1] * e_part
        else:
            number = WEIGHTS[0] * d_part + WEIGHTS[1] * e_part + WEIGHTS[2] * r_part
    return SleepScore(
        day,
        SLEEP_SCORE_FORMULA_VERSION,
        number,
        tuple(reasons),
        sleep,
        today.naps,
        d_part,
        e_part,
        r_part,
        sd,
        nights,
        stages,
    )
