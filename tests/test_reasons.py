"""Each reason code of the scores has a text in each language."""

import importlib
import pkgutil
import re

import pytest

import bodyhook_coach.scores
from bodyhook_coach.i18n import LANGUAGES
from bodyhook_coach.reasons import REASON_TEXTS, reason_text

# Text constants of the scores that are not reason codes: ratings and sources of a value. A new
# constant in snake case is a reason code, until it is listed here.
NOT_REASON_CODES = {"BELOW", "IN_RANGE", "ABOVE", "RESTING_FROM_BASELINE", "RESTING_FROM_PROFILE"}


def reason_codes() -> set[str]:
    codes = set()
    for info in pkgutil.iter_modules(bodyhook_coach.scores.__path__):
        module = importlib.import_module(f"bodyhook_coach.scores.{info.name}")
        codes |= {
            value
            for name, value in vars(module).items()
            if name.isupper()
            and name not in NOT_REASON_CODES
            and isinstance(value, str)
            and re.fullmatch(r"[a-z0-9]+(_[a-z0-9]+)*", value)
        }
    return codes


def test_the_codes_are_found():
    assert {"no_sleep", "no_baseline", "no_sex", "no_sleeping_heart_rate"} <= reason_codes()
    assert len(reason_codes()) == 16


def test_each_code_has_a_text_and_no_text_is_without_a_code():
    assert set(REASON_TEXTS) == reason_codes()


@pytest.mark.parametrize("code", sorted(reason_codes()))
def test_each_code_has_a_text_in_each_language(code):
    texts = {language: reason_text(code, language, available=3, required=14) for language in LANGUAGES}
    assert all(texts.values()) and len(set(texts.values())) == len(LANGUAGES), texts
    assert not any("%" in text for text in texts.values()), texts


@pytest.mark.parametrize("code", ["no_baseline", "too_few_nights"])
def test_the_number_of_nights_is_in_the_text_and_necessary(code):
    for language in LANGUAGES:
        text = reason_text(code, language, available=3, required=14)
        assert "3" in text and "14" in text
        with pytest.raises(KeyError):
            reason_text(code, language)


def test_an_unknown_code_is_an_error():
    with pytest.raises(KeyError):
        reason_text("no_such_code", "en")
