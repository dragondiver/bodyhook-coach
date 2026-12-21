"""Reading sleep samples from the store."""

import json
import uuid
from datetime import date

from bodyhook_coach.ingest import Plan, Usable
from bodyhook_coach.scores.reader import read_sleep_days
from bodyhook_coach.store import Store


def usable(start: str, end: str, stage: str, product_type: str = "Watch0,0", **extra) -> Usable:
    sample = {
        "id": str(uuid.uuid4()),
        "type": "sleep",
        "start": start,
        "end": end,
        "stage": stage,
        "source": {"name": "Example", "bundle_id": "com.example.watch", "product_type": product_type},
    } | extra
    return Usable(sample["id"], "sleep", start, end, json.dumps(sample))


def test_reads_sleep_days_from_the_store(settings):
    store = Store(settings.db_path)
    other = Usable(
        "11111111-0000-4000-8000-000000000000",
        "body_mass",
        "2030-01-15T05:00:00.000Z",
        "2030-01-15T05:00:00.000Z",
        "{}",
    )
    store.save(
        Plan(
            usable=[
                usable(
                    "2030-01-14T21:00:00.000Z",
                    "2030-01-14T23:00:00.000Z",
                    "asleep_core",
                    time_zone="Europe/Berlin",
                ),
                usable(
                    "2030-01-14T23:00:00.000Z", "2030-01-14T23:20:00.000Z", "awake", time_zone="Europe/Berlin"
                ),
                usable(
                    "2030-01-14T23:20:00.000Z",
                    "2030-01-15T04:00:00.000Z",
                    "asleep_rem",
                    time_zone="Europe/Berlin",
                ),
                usable("2030-01-14T20:00:00.000Z", "2030-01-15T05:00:00.000Z", "in_bed"),
                usable("2030-01-20T21:00:00.000Z", "2030-01-20T23:00:00.000Z", "asleep_core"),
                other,
            ]
        )
    )
    days = read_sleep_days(store, date(2030, 1, 14), date(2030, 1, 16), "Europe/Berlin")
    assert [d.day for d in days] == [date(2030, 1, 14), date(2030, 1, 15), date(2030, 1, 16)]
    assert days[0].reason == "no_sleep"
    assert days[2].reason == "no_sleep"
    main = days[1].main_sleep
    assert main.duration_s == (120 + 280) * 60
    assert main.awake_after_onset_s == 20 * 60
    assert main.source.is_watch
