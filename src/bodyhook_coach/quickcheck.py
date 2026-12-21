"""A fast test for samples that match the schema.

`sample_is_valid` returns True only if the sample is valid under `$defs/sample` of the schema.
It can return False for a valid sample. The caller then asks the schema validator, which also
gives the reason. So this module never changes a result or a reason code: it only skips the slow
validator for the usual case. `tests/test_quickcheck.py` compares both with changed samples.
"""

import re

_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_TIMESTAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$")
_TIME_ZONE = re.compile(r"^[A-Za-z0-9_+-]+(/[A-Za-z0-9_+-]+)*$")
_NAME = re.compile(r"^[a-z][a-z0-9_]*$")  # type of a sample, activity of a workout

# Same patterns as in the schema. tests/test_quickcheck.py checks this.
PATTERNS = {
    "uuid": _UUID.pattern,
    "timestamp": _TIMESTAMP.pattern,
    "time_zone": _TIME_ZONE.pattern,
    "name": _NAME.pattern,
}

_UNITS = {
    "hrv_sdnn": "ms",
    "heart_rate": "count/min",
    "resting_heart_rate": "count/min",
    "respiratory_rate": "count/min",
    "heart_rate_recovery_1min": "count/min",
    "sleeping_wrist_temperature": "degC",
    "active_energy": "kcal",
    "vo2max": "mL/kg/min",
    "body_mass": "kg",
    "workout_effort": "score",
    "workout_effort_estimated": "score",
}
_EFFORT = {"workout_effort", "workout_effort_estimated"}
_STAGES = {"in_bed", "awake", "asleep_unspecified", "asleep_core", "asleep_deep", "asleep_rem"}
_WORKOUT_NUMBERS = ("active_energy_kcal", "distance_m", "elevation_ascended_m", "elevation_descended_m")


def _text(value, pattern=None) -> bool:
    return type(value) is str and (pattern is None or pattern.search(value) is not None)


def _number(value) -> bool:
    # type() and not isinstance(): a bool is not a number in the schema.
    return type(value) is float or type(value) is int


def _offset(value) -> bool:
    return (type(value) is float or type(value) is int) and value >= 0


def _quantity(sample: dict, unit: str) -> bool:
    if not _number(sample.get("value")) or sample.get("unit") != unit:
        return False
    if "points" in sample:
        points = sample["points"]
        if type(points) is not list or not points:
            return False
        for point in points:
            if (
                type(point) is not dict
                or not _offset(point.get("offset_s"))
                or not _number(point.get("value"))
            ):
                return False
    is_effort = sample["type"] in _EFFORT
    return not (is_effort and "workout_id" in sample and not _text(sample["workout_id"], _UUID))


def _heartbeats(sample: dict) -> bool:
    beats, gaps = sample.get("beats"), sample.get("gaps")
    if type(beats) is not list or type(gaps) is not list:
        return False
    if not all(_offset(beat) for beat in beats):
        return False
    # Only whole numbers: a float such as 1.0 is a whole number for the schema, the validator decides.
    return all(type(gap) is int and gap >= 0 for gap in gaps) and len(set(gaps)) == len(gaps)


def _sleep(sample: dict) -> bool:
    stage = sample.get("stage")
    return type(stage) is str and stage in _STAGES


def _workout(sample: dict) -> bool:
    if not _text(sample.get("activity"), _NAME):
        return False
    code = sample.get("activity_code")
    if type(code) is not int or code < 0 or not _offset(sample.get("duration_s")):
        return False
    if "indoor" in sample and type(sample["indoor"]) is not bool:
        return False
    return all(_offset(sample[key]) for key in _WORKOUT_NUMBERS if key in sample)


def sample_is_valid(sample: object) -> bool:
    if type(sample) is not dict:
        return False
    kind = sample.get("type")
    if not (
        _text(sample.get("id"), _UUID)
        and _text(kind, _NAME)
        and _text(sample.get("start"), _TIMESTAMP)
        and _text(sample.get("end"), _TIMESTAMP)
    ):
        return False
    source = sample.get("source")
    if type(source) is not dict or not _text(source.get("name")) or not _text(source.get("bundle_id")):
        return False
    if ("version" in source and not _text(source["version"])) or (
        "product_type" in source and not _text(source["product_type"])
    ):
        return False
    if "time_zone" in sample and not _text(sample["time_zone"], _TIME_ZONE):
        return False
    if "user_entered" in sample and type(sample["user_entered"]) is not bool:
        return False
    unit = _UNITS.get(kind)
    if unit is not None:
        return _quantity(sample, unit)
    if kind == "heartbeat_series":
        return _heartbeats(sample)
    if kind == "sleep":
        return _sleep(sample)
    if kind == "workout":
        return _workout(sample)
    return True
