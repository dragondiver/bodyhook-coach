"""Checks the example batch and the documentation against the JSON schema."""

import ast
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


STATUS_SCHEMA = json.loads((ROOT / "schema/bodyhook-status-v1.schema.json").read_text())
STATUS_VALIDATOR = Draft202012Validator(STATUS_SCHEMA)
STATUS_EXAMPLE = json.loads((ROOT / "examples/status.json").read_text())


def test_status_schema_is_valid():
    Draft202012Validator.check_schema(STATUS_SCHEMA)


def test_status_example_is_valid():
    assert [e.message for e in STATUS_VALIDATOR.iter_errors(STATUS_EXAMPLE)] == []


def test_status_without_batches_is_valid():
    empty = {
        k: 0 if k.startswith(("batches_", "samples_saved", "deletions_")) else v
        for k, v in STATUS_EXAMPLE.items()
    }
    assert STATUS_VALIDATOR.is_valid(empty | {"samples_unusable": {}, "last_processed_at": None})


@pytest.mark.parametrize("field", STATUS_SCHEMA["required"])
def test_required_status_fields(field):
    status = copy.deepcopy(STATUS_EXAMPLE)
    del status[field]
    assert not STATUS_VALIDATOR.is_valid(status)


@pytest.mark.parametrize(
    "change",
    [
        {"format": "bodyhook"},
        {"version": 2},
        {"installation_id": "ABC"},
        {"batches_pending": -1},
        {"batches_pending": 1.5},
        {"samples_unusable": {"date": -1}},
        {"samples_unusable": {"": 1}},
        {"last_processed_at": "2030-01-15T19:41:07+01:00"},
        {"batches_failed": -1},
        {"run_id": "ABC"},
        {"last_error": ""},
        {"last_error": 5},
    ],
)
def test_wrong_status_values_are_rejected(change):
    assert not STATUS_VALIDATOR.is_valid(STATUS_EXAMPLE | change)


def test_unknown_status_fields_are_valid():
    assert STATUS_VALIDATOR.is_valid(STATUS_EXAMPLE | {"new_field": 1})


@pytest.mark.parametrize("path", DOCS)
def test_status_example_in_documentation_is_valid(path):
    blocks = re.findall(r"```json\n(.*?)```", (ROOT / path).read_text(), re.DOTALL)
    statuses = [json.loads(b) for b in blocks if '"bodyhook-status"' in b]
    assert statuses == [STATUS_EXAMPLE]


def test_format_documents_have_the_same_structure():
    english, german = ((ROOT / "docs" / n).read_text() for n in ("format.md", "format.de.md"))
    for pattern in (r"^#+ ", r"^\d+\. ", r"^\| `\d{3}`"):
        assert len(re.findall(pattern, english, re.MULTILINE)) == len(
            re.findall(pattern, german, re.MULTILINE)
        ), pattern


def test_failed_status_is_valid():
    failed = STATUS_EXAMPLE | {"batches_failed": 1, "batches_pending": 3, "last_error": "database_error"}
    assert STATUS_VALIDATOR.is_valid(failed)


def test_status_for_the_totals_has_no_run():
    assert STATUS_VALIDATOR.is_valid(STATUS_EXAMPLE | {"run_id": None})


def test_run_behind_a_failed_batch_of_another_run():
    # The queue is blocked: the run has pending batches, and the failure belongs to the whole queue.
    blocked = STATUS_EXAMPLE | {"batches_pending": 5, "batches_failed": 1, "last_error": "database_error"}
    assert STATUS_VALIDATOR.is_valid(blocked)


def test_resumed_run_can_have_fewer_batches_than_it_sent():
    resumed = STATUS_EXAMPLE | {"batches_stored": 0, "batches_processed": 0, "batches_pending": 0}
    assert STATUS_VALIDATOR.is_valid(resumed)


def codes_of_ingest() -> set[str]:
    """Every reason code that ingest.py can give, read from its source. It fails on a code that
    it cannot read, so that a new way to make a code cannot pass unseen."""
    source = (ROOT / "src/bodyhook_coach/ingest.py").read_text()
    codes = set()
    for node in ast.walk(ast.parse(source)):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)):
            continue
        if node.func.id == "reject":
            reason = node.args[0]
        elif node.func.id == "Unusable":
            reason = node.args[2]
        else:
            continue
        match reason:
            case ast.Constant(value=str(code)):
                codes.add(code)
            case ast.Call(func=ast.Name(id="_schema_reason")):
                codes.add("schema:<rule>:<path>")
            case ast.Name(id="reason") if node.func.id == "Unusable":  # the argument of `reject`
                pass
            case _:
                pytest.fail(f"ingest.py line {reason.lineno}: the test cannot read this reason code")
    return codes


@pytest.mark.parametrize("path", DOCS)
def test_documentation_lists_each_reason_code(path):
    text = (ROOT / path).read_text()
    section = re.search(r"^### (?:Reason codes|Codes der Gründe)$(.*?)^## ", text, re.MULTILINE | re.DOTALL)
    assert set(re.findall(r"^\| `([^`]+)` \|", section[1], re.MULTILINE)) == codes_of_ingest()
