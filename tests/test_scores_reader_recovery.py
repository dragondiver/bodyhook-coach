"""Recovery and sleep score from a real store. The data is invented."""

import json
import math
import uuid
from datetime import UTC, date, datetime, time, timedelta

import pytest

from bodyhook_coach.ingest import Plan, Usable
from bodyhook_coach.scores.reader import format_time, read_recovery, read_sleep_score
from bodyhook_coach.store import Store

BERLIN = "Europe/Berlin"
DAY = date(2030, 3, 15)  # winter time in Berlin until 31 March
SOURCE = {"name": "Example", "bundle_id": "com.example.watch", "product_type": "Watch0,0"}
PATTERN = [1] * 6 + [-1] * 6 + [0] * 16


def usable(sample_type: str, start: datetime, end: datetime, **fields) -> Usable:
    sample = {
        "id": str(uuid.uuid4()),
        "type": sample_type,
        "start": format_time(start),
        "end": format_time(end),
        "source": SOURCE,
    } | fields
    return Usable(sample["id"], sample_type, sample["start"], sample["end"], json.dumps(sample))


def at(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(day, time(hour, minute), tzinfo=UTC)


def night_samples(day: date, ln_rmssd: float, heart_rate: float, extra_hr: int = 0) -> list[Usable]:
    """A night that ends on `day` (22:00 to 05:00 UTC), two series, 30 heart rates, a sample by day."""
    start, end = at(day - timedelta(days=1), 22), at(day, 5)
    x = math.exp(ln_rmssd)
    beats, t = [0.0], 0.0
    for interval in [800.0, 800.0 + x] * 20:
        t += interval / 1000.0
        beats.append(t)
    samples = [usable("sleep", start, end, stage="asleep_core", time_zone=BERLIN)]
    for hours in (1, 3):
        s = start + timedelta(hours=hours)
        samples.append(usable("heartbeat_series", s, s + timedelta(seconds=60), beats=beats, gaps=[]))
    for i in range(30):
        s = start + timedelta(minutes=10 * i + 5)
        samples.append(usable("heart_rate", s, s, value=heart_rate, unit="count/min"))
    # Heart rate by day: it must not reach the night.
    noon = at(day, 12)
    samples.append(usable("heart_rate", noon, noon, value=150.0, unit="count/min"))
    return samples


def fill(store: Store, day: date, hrv_week: float = 4.65, hr_week: float = 58.5) -> None:
    """The nights of 35 days up to `day`: baseline HRV 4.6 +- 0.3 (SD 0.2), heart rate 60 +- 3 (SD 2)."""
    plan: list[Usable] = []
    for n in range(35):
        d = day - timedelta(days=n)
        if n < 7:
            hrv, hr = hrv_week, hr_week
        else:
            hrv, hr = 4.6 + 0.3 * PATTERN[n - 7], 60.0 + 3.0 * PATTERN[n - 7]
        plan += night_samples(d, hrv, hr)
    store.save(Plan(usable=plan))


class Spy:
    """Wraps `samples_overlapping` and records each call."""

    def __init__(self, store: Store):
        self.calls: list[tuple] = []
        self._original = store.samples_overlapping
        store.samples_overlapping = self  # type: ignore[method-assign]

    def __call__(self, *args):
        self.calls.append(args)
        return self._original(*args)

    def of(self, sample_type: str) -> list[tuple]:
        return [c for c in self.calls if c[0] == sample_type]


def test_recovery_from_the_store(settings):
    store = Store(settings.db_path)
    fill(store, DAY)
    result = read_recovery(store, DAY, BERLIN)
    # HRV z = (4.65 - 4.6) / 0.2 = 0.25. Heart rate z = (58.5 - 60) / 2 = -0.75, sign changed.
    assert result.number == pytest.approx(75.0)
    assert result.hrv.nights_7 == 7 and result.hrv.baseline_nights == 28
    assert result.heart_rate.mean_7 == pytest.approx(58.5)  # the 150 by day is not in it
    assert result.hrv.night_value == pytest.approx(4.65)


def test_a_day_costs_73_queries_and_heart_rate_is_read_only_inside_the_sleeps(settings):
    store = Store(settings.db_path)
    fill(store, DAY)
    spy = Spy(store)
    read_recovery(store, DAY, BERLIN)
    assert len(spy.calls) == 1 + 2 * 35 + 2
    assert len(spy.of("sleep")) == 1 and len(spy.of("respiratory_rate")) == 1
    assert len(spy.of("sleeping_wrist_temperature")) == 1
    assert len(spy.of("heart_rate")) == len(spy.of("heartbeat_series")) == 35
    # A heart rate query spans one sleep (7 hours) and nothing more.
    for _, start, end, floor in spy.of("heart_rate"):
        span = datetime.fromisoformat(end) - datetime.fromisoformat(start)
        assert span <= timedelta(hours=7, milliseconds=1)
        assert datetime.fromisoformat(start) - datetime.fromisoformat(floor) == timedelta(hours=24)


def test_a_heart_rate_at_the_first_moment_of_the_sleep_counts(settings):
    store = Store(settings.db_path)
    start = at(DAY - timedelta(days=1), 22)
    samples = [usable("sleep", start, at(DAY, 5), stage="asleep_core", time_zone=BERLIN)]
    for i in range(29):  # 29 inside, the 30th is a sample of length 0 at the first moment of the sleep
        s = start + timedelta(minutes=10 * i + 5)
        samples.append(usable("heart_rate", s, s, value=60.0, unit="count/min"))
    samples.append(usable("heart_rate", start, start, value=60.0, unit="count/min"))
    store.save(Plan(usable=samples))
    assert read_recovery(store, DAY, BERLIN).heart_rate.night_value == 60.0


def test_hints_from_the_store(settings):
    store = Store(settings.db_path)
    fill(store, DAY)
    plan = []
    for n in range(35):
        d = DAY - timedelta(days=n)
        deviation = PATTERN[n - 7] if n >= 7 else 0
        # Baseline respiratory rate 15 +- 0.75 (SD 0.5); the night of the day is 16.1.
        value = 16.1 if n == 0 else 15.0 + 0.75 * deviation
        plan.append(
            usable("respiratory_rate", at(d - timedelta(days=1), 23), at(d, 3), value=value, unit="count/min")
        )
        # Wrist temperature as one sample over the whole night, and it starts before the sleep.
        plan.append(
            usable(
                "sleeping_wrist_temperature",
                at(d - timedelta(days=1), 21, 30),
                at(d, 5, 30),
                value=36.0,
                unit="degC",
            )
        )
    store.save(Plan(usable=plan))
    result = read_recovery(store, DAY, BERLIN)
    assert [(h.kind, h.direction) for h in result.hints] == [("respiratory_rate", "above")]
    assert result.number == pytest.approx(75.0)  # a hint does not change the number


def test_no_sleep_on_the_day(settings):
    store = Store(settings.db_path)
    fill(store, DAY - timedelta(days=1))  # the nights end on the day before
    assert read_recovery(store, DAY, BERLIN).reason == "no_sleep"
    empty = Store(settings.db_path.with_name("other.sqlite3"))
    spy = Spy(empty)
    assert read_recovery(empty, DAY, BERLIN).reason == "no_sleep"
    assert len(spy.calls) == 1  # only the sleep query


def sleep_night(day: date, onset_utc_hour: int = 22) -> list[Usable]:
    """A night that ends on `day`: 3.5 h core, 30 min awake, 3.5 h REM, from `onset_utc_hour` the evening before."""
    start = at(day - timedelta(days=1), onset_utc_hour)
    return [
        usable("sleep", start, start + timedelta(hours=3, minutes=30), stage="asleep_core", time_zone=BERLIN),
        usable(
            "sleep",
            start + timedelta(hours=3, minutes=30),
            start + timedelta(hours=4),
            stage="awake",
            time_zone=BERLIN,
        ),
        usable(
            "sleep",
            start + timedelta(hours=4),
            start + timedelta(hours=7, minutes=30),
            stage="asleep_rem",
            time_zone=BERLIN,
        ),
    ]


def test_sleep_score_from_the_store(settings):
    store = Store(settings.db_path)
    plan = []
    for n in range(7):
        plan += sleep_night(DAY - timedelta(days=n))
    store.save(Plan(usable=plan))
    spy = Spy(store)
    # 7 hours asleep, 30 minutes awake: efficiency 7 / 7.5 = 0.933, part 100. Same onset every night: part 100.
    assert read_sleep_score(store, DAY, BERLIN).number == pytest.approx(100.0)
    # A target of 8 hours: duration part 87.5. 0.5 * 87.5 + 0.3 * 100 + 0.2 * 100 = 93.75.
    assert read_sleep_score(store, DAY, BERLIN, target_hours=8.0).number == pytest.approx(93.75)
    assert len(spy.calls) == 2  # one query for each call


def test_sleep_score_without_awake_samples_from_the_store(settings):
    store = Store(settings.db_path)
    start = at(DAY - timedelta(days=1), 22)
    store.save(
        Plan(
            usable=[
                usable(
                    "sleep", start, start + timedelta(hours=8), stage="asleep_unspecified", time_zone=BERLIN
                )
            ]
        )
    )
    score = read_sleep_score(store, DAY, BERLIN)
    assert score.number is None
    assert score.reasons == ("no_awake_samples", "no_regularity", "no_stages")
    assert score.duration_part == 100.0


def test_a_bad_row_is_skipped_and_counted(settings):
    store = Store(settings.db_path)
    fill(store, DAY)
    start = at(DAY - timedelta(days=1), 22)
    bad = [
        usable("heart_rate", start + timedelta(minutes=1), start + timedelta(minutes=1), value="fast"),
        usable(
            "heart_rate", start + timedelta(minutes=2), start + timedelta(minutes=2), value=1e999
        ),  # infinity
        usable(
            "heartbeat_series",
            start + timedelta(minutes=3),
            start + timedelta(minutes=4),
            beats=[0.0, "x"],
            gaps=[],
        ),
        usable("respiratory_rate", start + timedelta(minutes=3), start + timedelta(minutes=4), value=None),
    ]
    store.save(Plan(usable=bad))
    # A row with a start that is not a time.
    broken = json.dumps({"id": "x", "type": "heart_rate", "start": "no", "end": "no", "value": 60})
    store._db.execute(
        'INSERT INTO samples (id, type, start, "end", sample, received_at) VALUES (?, ?, ?, ?, ?, ?)',
        (
            "bad-row",
            "heart_rate",
            format_time(start + timedelta(minutes=5)),
            format_time(start + timedelta(minutes=6)),
            broken,
            "x",
        ),
    )
    result = read_recovery(store, DAY, BERLIN)
    assert result.skipped_samples == 5  # "fast", infinity, "x", a null value and the broken time
    assert result.number == pytest.approx(75.0)  # the rest is read: one bad row does not stop the range
    assert result.heart_rate.night_count == 30


def insert_raw(store: Store, sample_type: str, start: datetime, end: datetime, document: str) -> None:
    """A row as it can be in the store although the receiver checked the batch: not usable."""
    store._db.execute(
        'INSERT INTO samples (id, type, start, "end", sample, received_at) VALUES (?, ?, ?, ?, ?, ?)',
        (str(uuid.uuid4()), sample_type, format_time(start), format_time(end), document, "x"),
    )


def bad_sleep_rows(store: Store, day: date) -> None:
    """Three rows of the type `sleep` that overlap the night of `day`: no start, not JSON, a naive time."""
    start, end = at(day - timedelta(days=1), 23), at(day, 1)
    insert_raw(
        store,
        "sleep",
        start,
        end,
        json.dumps({"type": "sleep", "stage": "awake", "end": "2030-03-15T01:00:00.000Z"}),
    )
    insert_raw(store, "sleep", start, end, "{not json")
    naive = {"type": "sleep", "stage": "awake", "start": "2030-03-14T23:00:00", "end": "2030-03-15T01:00:00"}
    insert_raw(store, "sleep", start, end, json.dumps(naive))


def test_a_bad_sleep_row_is_skipped_and_counted_in_the_sleep_score(settings):
    store = Store(settings.db_path)
    plan = []
    for n in range(7):
        plan += sleep_night(DAY - timedelta(days=n))
    store.save(Plan(usable=plan))
    bad_sleep_rows(store, DAY)
    score = read_sleep_score(store, DAY, BERLIN)
    assert score.skipped_samples == 3
    assert score.number == pytest.approx(100.0)  # the range is read, the bad rows do not stop it
    assert read_sleep_score(Store(settings.db_path), DAY - timedelta(days=30), BERLIN).skipped_samples == 0


def test_a_bad_sleep_row_is_skipped_and_counted_in_the_recovery(settings):
    store = Store(settings.db_path)
    fill(store, DAY)
    bad_sleep_rows(store, DAY)
    result = read_recovery(store, DAY, BERLIN)
    assert result.skipped_samples == 3
    assert result.number == pytest.approx(75.0)


def test_a_heartbeat_series_with_a_naive_start_is_skipped_and_counted(settings):
    store = Store(settings.db_path)
    fill(store, DAY)
    start = at(DAY - timedelta(days=1), 23)
    naive = {"type": "heartbeat_series", "start": "2030-03-14T23:00:00", "beats": [0.0, 1.0], "gaps": []}
    insert_raw(store, "heartbeat_series", start, start + timedelta(minutes=1), json.dumps(naive))
    result = read_recovery(store, DAY, BERLIN)
    assert result.skipped_samples == 1
    assert result.hrv.night_count == 2  # the two real series of the night; the naive one is not one of them


def test_a_sleep_row_that_is_not_an_object_is_skipped(settings):
    store = Store(settings.db_path)
    insert_raw(store, "sleep", at(DAY - timedelta(days=1), 23), at(DAY, 1), "[1, 2]")
    assert read_sleep_score(store, DAY, BERLIN).skipped_samples == 1


PHONE = {"name": "Example", "bundle_id": "com.example.phone", "product_type": "iPhone0,0"}


def phone_vitals(day: date, heart_rate: float, with_series: bool = True) -> list[Usable]:
    """The samples of a second device for the night that ends on `day`: 30 heart rates, 2 series."""
    start = at(day - timedelta(days=1), 22)
    samples = [
        usable(
            "heart_rate",
            start + timedelta(minutes=10 * i + 2),
            start + timedelta(minutes=10 * i + 2),
            value=heart_rate,
            unit="count/min",
            source=PHONE,
        )
        for i in range(30)
    ]
    if with_series:
        beats = [0.0, 0.5, 1.5, 2.0, 3.0, 3.5]  # intervals 500, 1000, 500, 1000, 500: far from the watch
        for hours in (1, 3):
            s = start + timedelta(hours=hours, minutes=1)
            samples.append(
                usable("heartbeat_series", s, s + timedelta(seconds=60), beats=beats, source=PHONE)
            )
    return samples


def test_a_second_device_in_the_same_night_does_not_enter_the_recovery(settings):
    store = Store(settings.db_path)
    fill(store, DAY)
    store.save(Plan(usable=phone_vitals(DAY, 90.0)))
    result = read_recovery(store, DAY, BERLIN)
    # The watch has 30 heart rate samples of 58.5 and 2 series. The phone adds 30 of 90 and 2 series.
    assert result.heart_rate.night_count == 30
    assert result.heart_rate.night_value == pytest.approx(58.5)
    assert result.hrv.night_count == 2
    assert result.hrv.night_value == pytest.approx(4.65)
    assert result.number == pytest.approx(75.0)  # as without the phone (test_recovery_from_the_store)


def test_a_main_sleep_source_without_heart_rate_has_no_value_even_if_another_source_has_one(settings):
    store = Store(settings.db_path)
    start = at(DAY - timedelta(days=1), 22)
    store.save(Plan(usable=[usable("sleep", start, at(DAY, 5), stage="asleep_core", time_zone=BERLIN)]))
    store.save(Plan(usable=phone_vitals(DAY, 60.0)))
    result = read_recovery(store, DAY, BERLIN)
    assert result.heart_rate.night_count == 0
    assert result.heart_rate.night_value is None
    assert result.hrv.night_count == 0 and result.hrv.night_value is None


def test_respiratory_rate_and_wrist_temperature_come_from_the_source_of_the_main_sleep(settings):
    store = Store(settings.db_path)
    fill(store, DAY)
    plan = []
    for n in range(35):
        d = DAY - timedelta(days=n)
        a, b = at(d - timedelta(days=1), 23), at(d, 3)
        # The watch is steady (15). On the day, the phone reads 30: a hint if the coach counted it.
        plan.append(usable("respiratory_rate", a, b, value=15.0 + 0.1 * (n % 3), unit="count/min"))
        if n == 0:
            plan.append(usable("respiratory_rate", a, b, value=30.0, unit="count/min", source=PHONE))
            plan.append(usable("sleeping_wrist_temperature", a, b, value=40.0, unit="degC", source=PHONE))
        plan.append(usable("sleeping_wrist_temperature", a, b, value=36.0 + 0.1 * (n % 3), unit="degC"))
    store.save(Plan(usable=plan))
    assert read_recovery(store, DAY, BERLIN).hints == ()


def test_a_phone_night_is_the_main_sleep_and_has_no_hrv_value_even_if_a_watch_napped_in_the_afternoon(
    settings,
):
    store = Store(settings.db_path)
    start, end = at(DAY - timedelta(days=1), 22), at(DAY, 5)
    nap = at(DAY, 11)  # 12:00 in Berlin, on the day, no overlap with the night
    store.save(
        Plan(
            usable=[
                usable("sleep", start, end, stage="asleep_unspecified", time_zone=BERLIN, source=PHONE),
                usable("sleep", nap, nap + timedelta(minutes=40), stage="asleep_core", time_zone=BERLIN),
                # The watch wrote a heartbeat series inside the night of the phone. It must not count.
                usable(
                    "heartbeat_series",
                    start + timedelta(hours=1),
                    start + timedelta(hours=1, seconds=60),
                    beats=[0.0, 0.8, 1.7, 2.5, 3.4],
                    gaps=[],
                ),
            ]
            + phone_vitals(DAY, 55.0, with_series=False)
        )
    )
    result = read_recovery(store, DAY, BERLIN)
    assert result.hrv.night_count == 0 and result.hrv.night_value is None
    assert result.heart_rate.night_count == 30 and result.heart_rate.night_value == pytest.approx(55.0)
    assert result.reason == "no_baseline"  # one night only


def test_phone_nights_only_give_the_reason_no_heartbeat_series_and_a_number_from_the_heart_rate(settings):
    store = Store(settings.db_path)
    plan: list[Usable] = []
    for n in range(35):
        d = DAY - timedelta(days=n)
        start = at(d - timedelta(days=1), 22)
        plan.append(
            usable("sleep", start, at(d, 5), stage="asleep_unspecified", time_zone=BERLIN, source=PHONE)
        )
        plan += phone_vitals(d, 60.0 + 3.0 * PATTERN[n - 7] if n >= 7 else 58.5, with_series=False)
    store.save(Plan(usable=plan))
    result = read_recovery(store, DAY, BERLIN)
    assert result.hrv.night_count == 0 and result.hrv.night_value is None
    assert result.reason == "no_heartbeat_series"
    assert result.number is not None
