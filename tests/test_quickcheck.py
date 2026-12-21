"""The quick test must never accept a sample that the schema rejects, and it must give the same
reason codes for each rejected sample."""

import copy
import json
import random

import pytest
from conftest import EXAMPLE, ROOT, make_sample

from bodyhook_coach.ingest import SAMPLE_VALIDATOR, Unusable, classify_sample
from bodyhook_coach.quickcheck import PATTERNS, sample_is_valid

SCHEMA = json.loads((ROOT / "schema/bodyhook-v1.schema.json").read_text())
DEFS = SCHEMA["$defs"]


def test_patterns_are_the_ones_of_the_schema():
    workout = next(
        r
        for r in DEFS["sample"]["allOf"]
        if r["if"].get("properties", {}).get("type", {}).get("const") == "workout"
    )
    assert PATTERNS == {
        "uuid": DEFS["uuid"]["pattern"],
        "timestamp": DEFS["timestamp"]["pattern"],
        "time_zone": DEFS["time_zone"]["pattern"],
        "name": DEFS["sample"]["properties"]["type"]["pattern"],
    }
    assert workout["then"]["properties"]["activity"]["pattern"] == PATTERNS["name"]


def test_every_sample_of_the_example_is_accepted():
    assert all(sample_is_valid(s) for s in EXAMPLE["samples"])


JUNK = [
    None,
    True,
    False,
    0,
    1,
    -1,
    1.0,
    -0.5,
    2.5,
    10**30,
    "",
    "x",
    "ABC",
    "kg",
    "ms",
    "\n",
    [],
    [1],
    {},
    {"a": 1},
]


def mutate(rng: random.Random, sample: dict) -> dict:
    sample = copy.deepcopy(sample)
    for _ in range(rng.randint(1, 3)):
        node = sample
        while True:  # walk to a random place
            keys = list(node) if isinstance(node, dict) else list(range(len(node)))
            if not keys:
                break
            key = rng.choice(keys)
            child = node[key]
            if isinstance(child, (dict, list)) and rng.random() < 0.6:
                node = child
                continue
            action = rng.random()
            if action < 0.25 and isinstance(node, dict):
                del node[key]
            elif action < 0.5 and isinstance(child, str):
                node[key] = rng.choice([child.upper(), child + "\n", child[:-1], child + "x", ""])
            else:
                node[key] = rng.choice(JUNK)
            break
    return sample


def test_the_quick_test_never_accepts_what_the_schema_rejects():
    rng = random.Random(7)
    pool = list(EXAMPLE["samples"]) + [
        make_sample(
            type="workout_effort", value=3.0, unit="score", workout_id="1e2feb89-414c-443c-9027-c4d1c386bbc4"
        ),
        make_sample(type="heart_rate", value=60, unit="count/min", points=[{"offset_s": 0, "value": 61}]),
        make_sample(type="sleep", stage="asleep_core"),
        make_sample(type="heartbeat_series", beats=[0.0, 1.0], gaps=[1]),
        make_sample(type="step_count", value=5, unit="count"),
        make_sample(time_zone="Europe/Berlin", user_entered=True),
    ]
    accepted = rejected = 0
    for _ in range(30000):
        sample = mutate(rng, rng.choice(pool))
        if sample_is_valid(sample):
            accepted += 1
            assert SAMPLE_VALIDATOR.is_valid(sample), sample
        else:
            rejected += 1
    assert accepted > 1000 and rejected > 1000  # the test needs both


def test_reason_codes_do_not_depend_on_the_quick_test(monkeypatch):
    """Each sample that the quick test rejects gets the reason from the schema validator."""
    from bodyhook_coach import ingest

    rng = random.Random(11)
    samples = [mutate(rng, rng.choice(EXAMPLE["samples"])) for _ in range(3000)]
    with_quick = [classify_sample(s) for s in samples]
    monkeypatch.setattr(ingest, "sample_is_valid", lambda sample: False)  # always the validator
    without = [classify_sample(s) for s in samples]
    assert with_quick == without
    assert any(isinstance(r, Unusable) for r in with_quick)


@pytest.mark.parametrize(
    "sample",
    [
        make_sample(value=True),  # a bool is not a number
        make_sample(unit="kg\n"),
        make_sample(id="1e2feb89-414c-443c-9027-c4d1c386bbc4\n"),  # the schema pattern lets this pass
        make_sample(type="sleep", stage="asleep_core\n"),
        make_sample(type="heartbeat_series", beats=[0.0], gaps=[1.0, 1]),
        make_sample(type="heartbeat_series", beats=[0.0], gaps=[True]),
    ],
)
def test_edge_cases_agree_with_the_validator(sample):
    if sample_is_valid(sample):
        assert SAMPLE_VALIDATOR.is_valid(sample)
