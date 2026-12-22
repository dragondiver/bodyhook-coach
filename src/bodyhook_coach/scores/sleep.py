"""Day boundary, main sleep and the sleep measurements. Pure functions: no database, no clock.

Rules: docs/scores/README.md (sections "Day" and "Main sleep") and docs/scores/sleep.md
(table "Measurements"). This module gives measurements only. It gives no rating and no number.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from .day import day_of, night_day, resolve_zone

FORMULA_VERSION = "sleep-measurements-4"

JOIN_GAP = timedelta(minutes=60)  # samples that are less than this apart form one block
LONG_AWAKENING = timedelta(minutes=5)  # an awakening is long if it is longer than this
ASLEEP_STAGES = ("asleep_unspecified", "asleep_core", "asleep_deep", "asleep_rem")
# A source that writes one of these stages can also find the time awake (docs/scores/sleep.md).
AWAKE_CAPABLE_STAGES = ("asleep_core", "asleep_deep", "asleep_rem")
NO_SLEEP = "no_sleep"  # reason code of docs/scores/sleep.md


@dataclass(frozen=True)
class Source:
    bundle_id: str
    product_type: str | None = None

    @property
    def is_watch(self) -> bool:
        """docs/format.md gives `Watch7,5` as an example of `product_type`. An iPhone has `iPhone...`."""
        return self.product_type is not None and self.product_type.startswith("Watch")


@dataclass(frozen=True)
class SleepSample:
    start: datetime  # with time zone
    end: datetime
    stage: str
    source: Source
    time_zone: str | None = None


@dataclass(frozen=True)
class Block:
    start: datetime
    end: datetime
    samples: tuple[SleepSample, ...]
    time_zone: str | None  # the zone of the sample that ends last

    @property
    def length(self) -> timedelta:
        return self.end - self.start


@dataclass(frozen=True)
class Nap:
    start: datetime
    end: datetime
    asleep_s: float
    source: Source | None = None  # the source of the block


@dataclass(frozen=True)
class MainSleep:
    source: Source
    start: datetime
    end: datetime
    onset: datetime
    duration_s: float  # sum of the asleep_* samples
    awake_after_onset_s: float
    efficiency: (
        float | None
    )  # duration / (duration + awake after onset); None if `can_measure_awake` is false
    has_awake_samples: bool  # the block has at least one `awake` sample, before or after onset
    # The source can find the time awake: the block has an `awake` sample or a stage sample (core,
    # deep, REM). With no `awake` sample, the efficiency is then 1.0 by convention and not measured.
    can_measure_awake: bool
    time_zone: str  # the zone that decided the day; use it to turn the onset into local clock time
    truncated: bool  # the block may continue before the loaded samples, so the onset can be wrong
    long_awakenings: int
    stages_s: dict[str, float]  # seconds for each asleep_* stage


@dataclass(frozen=True)
class SleepDay:
    day: date
    formula_version: str
    main_sleep: MainSleep | None
    naps: tuple[Nap, ...]
    reason: str | None  # `no_sleep` if the day has no main sleep


def _seconds(delta: timedelta) -> float:
    return delta.total_seconds()


def build_blocks(samples: list[SleepSample]) -> list[Block]:
    """Joins the asleep_* and awake samples of one source into blocks. `in_bed` is ignored.

    The gap is the time from the latest end so far to the next start. Overlapping samples join. A
    block without asleep time is not sleep and is dropped. A sample of length 0 is ignored.
    """
    used = sorted(
        (s for s in samples if (s.stage in ASLEEP_STAGES or s.stage == "awake") and s.end > s.start),
        key=lambda s: (s.start, s.end),
    )
    groups: list[list[SleepSample]] = []
    latest_end: datetime | None = None
    for sample in used:
        if latest_end is not None and sample.start - latest_end < JOIN_GAP:
            groups[-1].append(sample)
        else:
            groups.append([sample])
        latest_end = sample.end if latest_end is None or sample.end > latest_end else latest_end
    blocks = []
    for group in groups:
        if not any(s.stage in ASLEEP_STAGES for s in group):
            continue
        last = max(group, key=lambda s: s.end)
        blocks.append(Block(group[0].start, last.end, tuple(group), last.time_zone))
    return blocks


def _block_day(block: Block, default_time_zone: str) -> date:
    return night_day(block.end, block.time_zone, default_time_zone)


def can_measure_time_awake(block: Block) -> bool:
    """The rule for a block without `awake` samples (docs/scores/sleep.md, "Missing data").

    A source that writes core, deep or REM samples can also find the time awake. No `awake` sample
    then means a time awake of 0 and an efficiency of 1.0. A source that writes only
    `asleep_unspecified` cannot find it, so the efficiency is None. This is the one place of the rule.
    """
    return any(s.stage == "awake" or s.stage in AWAKE_CAPABLE_STAGES for s in block.samples)


def measure(block: Block, default_time_zone: str = "UTC", window_start: datetime | None = None) -> MainSleep:
    """The measurements of docs/scores/sleep.md for one block of one source.

    `window_start` is the start of the loaded samples. A block that begins less than the join gap
    after it can have earlier samples that were not loaded. Then `truncated` is true.
    """
    asleep = [s for s in block.samples if s.stage in ASLEEP_STAGES]
    onset = min(s.start for s in asleep)
    duration = sum((s.end - s.start for s in asleep), timedelta())
    awake_after = [s for s in block.samples if s.stage == "awake" and s.start > onset]
    awake_total = sum((s.end - s.start for s in awake_after), timedelta())
    stages = {
        stage: _seconds(sum((s.end - s.start for s in asleep if s.stage == stage), timedelta()))
        for stage in ASLEEP_STAGES
    }
    total = duration + awake_total
    has_awake = any(s.stage == "awake" for s in block.samples)
    can_measure_awake = can_measure_time_awake(block)
    return MainSleep(
        source=block.samples[0].source,
        start=block.start,
        end=block.end,
        onset=onset,
        duration_s=_seconds(duration),
        awake_after_onset_s=_seconds(awake_total),
        efficiency=_seconds(duration) / _seconds(total) if can_measure_awake else None,
        has_awake_samples=has_awake,
        can_measure_awake=can_measure_awake,
        time_zone=resolve_zone(block.time_zone, default_time_zone).key,
        truncated=window_start is not None and block.start - window_start < JOIN_GAP,
        long_awakenings=sum(1 for s in awake_after if s.end - s.start > LONG_AWAKENING),
        stages_s=stages,
    )


def _asleep_s(block: Block) -> float:
    return _seconds(sum((s.end - s.start for s in block.samples if s.stage in ASLEEP_STAGES), timedelta()))


def overlaps(a: Block, b: Block) -> bool:
    """Two blocks overlap if they share time. Blocks that only touch (one ends where the other
    starts) do not overlap. Convention (docs/scores/README.md, "Main sleep")."""
    return a.start < b.end and b.start < a.end


# A watch block counts against a longer block of another source if it is at least 1/2 as long.
WATCH_MIN_SHARE = 2


def _precedence(block: Block) -> tuple:
    """Order of the blocks when blocks of two sources overlap.

    A watch block counts against a block of another source if it is at least half as long as that
    block (docs/scores/README.md, "Main sleep"). So the length of a watch block is counted twice,
    and the blocks are sorted by this weighted length, longest first. Two watch blocks, or two
    blocks of other sources, are compared by their real length, because both sides have the same
    weight. At equal weighted length a watch comes first, so exactly half is enough. Then the names
    of the source (`bundle_id`, `product_type`) and the start make the order stable. The order is
    total, so the result does not depend on the order of the input.
    """
    source = block.samples[0].source
    weighted = block.length * WATCH_MIN_SHARE if source.is_watch else block.length
    return (-weighted, not source.is_watch, source.bundle_id, source.product_type or "", block.start)


def select_blocks(samples: list[SleepSample]) -> list[Block]:
    """The blocks of all sources, without the blocks that lose against an overlapping block.

    The coach makes blocks for each source. Samples of different sources are never joined. A block
    is ignored as a whole, not cut, if it overlaps a kept block of a different source. A watch block
    that is shorter than half of an overlapping block of another source loses against it. The
    blocks are tried in the order of `_precedence`, so a block that was ignored does not ignore another
    block. Two blocks of the same source never overlap, because `build_blocks` joins them.
    Returns the kept blocks in time order.
    """
    by_source: dict[Source, list[SleepSample]] = {}
    for sample in samples:
        by_source.setdefault(sample.source, []).append(sample)
    blocks = [b for source_samples in by_source.values() for b in build_blocks(source_samples)]
    kept: list[Block] = []
    for block in sorted(blocks, key=_precedence):
        if not any(overlaps(block, other) for other in kept):
            kept.append(block)
    return sorted(kept, key=lambda b: (b.start, b.end))


def sleep_day(
    samples: list[SleepSample], day: date, default_time_zone: str, window_start: datetime | None = None
) -> SleepDay:
    """Main sleep and naps of one day. `samples` can hold any days and any sources.

    The source is selected for each block (docs/scores/README.md, "Main sleep"). The main sleep is
    the longest kept block that ends on the day, from any source. Each other block is a nap.
    """
    blocks = [b for b in select_blocks(samples) if _block_day(b, default_time_zone) == day]
    if not blocks:
        return SleepDay(day, FORMULA_VERSION, None, (), NO_SLEEP)
    main = max(blocks, key=lambda b: (b.length, b.start))
    naps = tuple(Nap(b.start, b.end, _asleep_s(b), b.samples[0].source) for b in blocks if b is not main)
    return SleepDay(day, FORMULA_VERSION, measure(main, default_time_zone, window_start), naps, None)


def sleep_days(
    samples: list[SleepSample],
    first_day: date,
    last_day: date,
    default_time_zone: str,
    window_start: datetime | None = None,
) -> list[SleepDay]:
    """`sleep_day` for each day from `first_day` to `last_day`, both included."""
    days = (last_day - first_day).days + 1
    return [
        sleep_day(samples, first_day + timedelta(days=n), default_time_zone, window_start)
        for n in range(days)
    ]


__all__ = [
    "FORMULA_VERSION",
    "Block",
    "MainSleep",
    "Nap",
    "SleepDay",
    "SleepSample",
    "Source",
    "build_blocks",
    "day_of",
    "measure",
    "overlaps",
    "select_blocks",
    "sleep_day",
    "sleep_days",
]
