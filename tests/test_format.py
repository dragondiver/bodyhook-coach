"""Checks the example batch and the documentation against the JSON schema."""

import copy
import json
import re
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

ROOT = Path(__file__).parent.parent
SCHEMA = json.loads((ROOT / "schema/bodyhook-v1.schema.json").read_text())
EXAMPLE = json.loads((ROOT / "examples/batch.json").read_text())
VALIDATOR = Draft202012Validator(SCHEMA)
DOCS = ["docs/format.md", "docs/format.de.md"]


def known_types() -> set[str]:
    """Every sample type that the schema gives its own rules."""
    found = set()
    sources = [d for name, d in SCHEMA["$defs"].items() if name.startswith("is_")]
    sources += [rule["if"] for rule in SCHEMA["$defs"]["sample"]["allOf"] if "properties" in rule["if"]]
    for rule in sources:
        spec = rule["properties"]["type"]
        found |= set(spec.get("enum", [spec.get("const")]))
    return found


def sample(batch: dict, kind: str) -> dict:
    return next(s for s in batch["samples"] if s["type"] == kind)


def test_schema_is_valid():
    Draft202012Validator.check_schema(SCHEMA)


def test_example_is_valid():
    assert [e.message for e in VALIDATOR.iter_errors(EXAMPLE)] == []


def test_example_is_complete():
    # workout_effort_estimated has the same shape as workout_effort.
    assert known_types() - {s["type"] for s in EXAMPLE["samples"]} == {"workout_effort_estimated"}


def test_unknown_fields_and_types_are_valid():
    batch = copy.deepcopy(EXAMPLE)
    batch["new_field"] = 1
    batch["samples"][0]["new_field"] = 1
    batch["samples"].append(
        {**sample(batch, "body_mass"), "type": "step_count", "value": 10, "unit": "count"}
    )
    assert VALIDATOR.is_valid(batch)


@pytest.mark.parametrize(
    ("kind", "change"),
    [
        ("hrv_sdnn", {"unit": "s"}),
        ("hrv_sdnn", {"value": None}),
        ("heart_rate", {"unit": "count/s"}),
        ("heart_rate", {"start": "2030-01-15T16:00:00+01:00"}),
        ("heart_rate", {"points": [{"value": 90}]}),
        ("heartbeat_series", {"beats": [-1]}),
        ("sleep", {"stage": "dreaming"}),
        ("workout", {"activity": "Trail Running"}),
        ("workout", {"elevation_ascended_m": None}),
        ("workout_effort", {"workout_id": "abc"}),
        ("body_mass", {"id": "ABC"}),
    ],
)
def test_wrong_values_are_rejected(kind, change):
    batch = copy.deepcopy(EXAMPLE)
    sample(batch, kind).update(change)
    assert not VALIDATOR.is_valid(batch)


@pytest.mark.parametrize("field", SCHEMA["required"])
def test_required_batch_fields(field):
    batch = copy.deepcopy(EXAMPLE)
    del batch[field]
    assert not VALIDATOR.is_valid(batch)


@pytest.mark.parametrize("path", DOCS)
def test_documentation_lists_each_type(path):
    rows = set(re.findall(r"^\| `([a-z0-9_]+)` \| `?HK", (ROOT / path).read_text(), re.MULTILINE))
    assert rows == known_types()


@pytest.mark.parametrize("path", DOCS)
def test_documentation_and_schema_have_the_same_units(path):
    rows = re.findall(
        r"^\| `([a-z0-9_]+)` \| `HK\w+` \| `([^`]+)` \|", (ROOT / path).read_text(), re.MULTILINE
    )
    assert len(rows) == 11
    for kind, unit in rows:
        base = sample(EXAMPLE, "body_mass") | {"type": kind}
        assert VALIDATOR.is_valid(EXAMPLE | {"samples": [base | {"unit": unit}]}), kind
        assert not VALIDATOR.is_valid(EXAMPLE | {"samples": [base | {"unit": "other"}]}), kind


@pytest.mark.parametrize("field", ["samples", "deleted"])
def test_batch_limit(field):
    entry = EXAMPLE[field][0]
    assert VALIDATOR.is_valid(EXAMPLE | {field: [entry] * 1000})
    assert not VALIDATOR.is_valid(EXAMPLE | {field: [entry] * 1001})


@pytest.mark.parametrize(
    "zone", ["Europe/Berlin", "America/Argentina/Buenos_Aires", "EST5EDT", "GMT0", "UTC"]
)
def test_time_zones(zone):
    assert VALIDATOR.is_valid(EXAMPLE | {"time_zone": zone})


@pytest.mark.parametrize("path", DOCS)
def test_json_in_documentation_is_parsable(path):
    blocks = re.findall(r"```json\n(.*?)```", (ROOT / path).read_text(), re.DOTALL)
    assert blocks
    for block in blocks:
        json.loads(block)
