"""Sorts the entries of a batch into usable samples, unusable samples and deletions.

Each sample is checked on its own against `$defs/sample` of the schema, so that one bad sample
does not reject the batch. Nothing here writes to the database.

A quick test (`quickcheck.py`) skips the slow validator for a sample that is valid. The validator
still decides each other sample and gives the reason code.
"""

import hashlib
import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime
from importlib.resources import files
from pathlib import Path

from jsonschema import Draft202012Validator
from jsonschema.exceptions import best_match

from .quickcheck import sample_is_valid

log = logging.getLogger("bodyhook_coach.ingest")

SCHEMA_NAME = "bodyhook-v1.schema.json"
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
TIMESTAMP = re.compile(r"(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})\.(\d{3})Z")
TYPE = re.compile(r"[a-z][a-z0-9_]{0,63}")
LOG_LIMIT = 20  # log lines about single entries for each batch


def load_schema() -> dict:
    """Reads the schema from the package, or from schema/ in a checkout."""
    packaged = files("bodyhook_coach").joinpath(SCHEMA_NAME)
    if packaged.is_file():
        return json.loads(packaged.read_text("utf-8"))
    return json.loads((Path(__file__).parents[2] / "schema" / SCHEMA_NAME).read_text("utf-8"))


def _entry_validator(schema: dict, name: str) -> Draft202012Validator:
    return Draft202012Validator(
        {"$schema": schema["$schema"], "$ref": f"#/$defs/{name}", "$defs": schema["$defs"]}
    )


_SCHEMA = load_schema()
# Built once. The validators do not change, so requests can share them.
SAMPLE_VALIDATOR = _entry_validator(_SCHEMA, "sample")
DELETION_VALIDATOR = _entry_validator(_SCHEMA, "deletion")


@dataclass(frozen=True)
class Usable:
    id: str
    type: str
    start: str
    end: str
    raw: str  # the full sample as JSON, with unknown fields


@dataclass(frozen=True)
class Unusable:
    key: str  # the id, or a hash of the sample if it has no usable id
    id: str | None
    reason: str  # a code, never a value from the sample
    raw: str


@dataclass
class Plan:
    usable: list[Usable] = field(default_factory=list)
    unusable: list[Unusable] = field(default_factory=list)
    deleted: list[str] = field(default_factory=list)
    skipped_deletions: int = 0


def _raw(entry: object) -> str:
    """The entry as JSON text. It never fails: an entry that is not storable gets a stand-in."""
    for allow_nan in (False, True):
        try:
            text = json.dumps(entry, ensure_ascii=True, allow_nan=allow_nan)
            return text if allow_nan is False else json.dumps(text)
        except (ValueError, RecursionError, TypeError):
            continue
    return json.dumps("not storable")


def _timestamp(text: str) -> datetime | None:
    """Reads 2030-01-15T17:02:11.250Z. Returns None for a date or time that does not exist."""
    match = TIMESTAMP.fullmatch(text)
    if match is None:
        return None
    year, month, day, hour, minute, second, millisecond = (int(part) for part in match.groups())
    try:
        return datetime(year, month, day, hour, minute, second, millisecond * 1000)
    except ValueError:  # month 13, February 30, hour 24, year 0
        return None


def _schema_reason(error) -> str:
    path = "/".join(str(part) for part in error.absolute_path)
    return f"schema:{error.validator}:{path}"[:200]


def classify_sample(sample: object) -> Usable | Unusable:
    """Returns the sample as `Usable`, or `Unusable` with the reason."""
    if not isinstance(sample, dict):
        raw = _raw(sample)
        return Unusable("raw:" + hashlib.sha256(raw.encode()).hexdigest(), None, "not_an_object", raw)
    sample_id = sample.get("id")
    usable_id = sample_id if isinstance(sample_id, str) and UUID.fullmatch(sample_id) else None

    def reject(reason: str) -> Unusable:
        raw = _raw(sample)
        key = usable_id or "raw:" + hashlib.sha256(raw.encode()).hexdigest()
        return Unusable(key, usable_id, reason, raw)

    if usable_id is None:
        return reject("no_id")
    try:
        # The quick test answers for the usual sample. The schema validator gives each reason.
        if not sample_is_valid(sample):
            error = best_match(SAMPLE_VALIDATOR.iter_errors(sample))
            if error is not None:
                return reject(_schema_reason(error))
        start, end = _timestamp(sample["start"]), _timestamp(sample["end"])
        if start is None or end is None:
            return reject("date")
        if end < start:
            return reject("end_before_start")
        return Usable(sample["id"], sample["type"], sample["start"], sample["end"], _storable(sample))
    except (RecursionError, ValueError):
        return reject("not_storable")


def _storable(sample: dict) -> str:
    # allow_nan=False raises ValueError for a number such as 1e999. The caller rejects the sample.
    return json.dumps(sample, ensure_ascii=True, allow_nan=False)


def make_plan(batch: dict) -> Plan:
    """Sorts `samples` and `deleted`. The caller has checked that both are lists."""
    plan = Plan()
    logged = 0
    for entry in batch["samples"]:
        result = classify_sample(entry)
        if isinstance(result, Usable):
            plan.usable.append(result)
            continue
        plan.unusable.append(result)
        if logged < LOG_LIMIT:
            logged += 1
            kind = entry.get("type") if isinstance(entry, dict) else None
            log.warning(
                "unusable sample id=%s type=%s reason=%s",
                result.id or "-",
                kind if isinstance(kind, str) and TYPE.fullmatch(kind) else "-",
                result.reason,
            )
    for entry in batch["deleted"]:
        if isinstance(entry, dict) and DELETION_VALIDATOR.is_valid(entry):
            plan.deleted.append(entry["id"])
        else:
            plan.skipped_deletions += 1
            if logged < LOG_LIMIT:
                logged += 1
                log.warning("skipped malformed deletion")
    if len(plan.unusable) + plan.skipped_deletions > logged:
        log.warning("more entries were not usable, not logged one by one")
    return plan
