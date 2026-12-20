"""Checks the catalogs: each text has a translator comment and a German translation."""

import re

import pytest
from babel.messages.extract import extract_from_dir
from babel.messages.pofile import read_po

from bodyhook_coach.i18n import LANGUAGES, LOCALE_DIR

SRC = LOCALE_DIR.parent
POT = LOCALE_DIR / "messages.pot"
PLACEHOLDER = re.compile(r"%\((\w+)\)[sd]")


def source_messages() -> dict[str, list[str]]:
    """Each msgid that the code marks with N_, with the comments above it."""
    found = {}
    for _, _, msgid, comments, _ in extract_from_dir(
        SRC, method_map=[("**.py", "python")], keywords={"N_": None}, comment_tags=("Translators:",)
    ):
        found[msgid] = comments
    return found


def catalog(path):
    with path.open("rb") as source:
        return read_po(source)


def test_there_are_messages():
    assert len(source_messages()) >= 10


@pytest.mark.parametrize("msgid", sorted(source_messages()))
def test_code_has_a_translator_comment_for_each_text(msgid):
    comments = source_messages()[msgid]
    assert comments, f"Write a 'Translators:' comment above the text: {msgid!r}"
    for name in PLACEHOLDER.findall(msgid):
        assert name in " ".join(comments), f"The comment must explain %({name}): {msgid!r}"


def test_template_matches_the_code():
    template = {m.id: m for m in catalog(POT) if m.id}
    expected = source_messages()
    assert set(template) == set(expected), "Run: pybabel extract (see CONTRIBUTING.md)"
    for msgid, message in template.items():
        assert message.auto_comments, f"The template has no comment for {msgid!r}"


@pytest.mark.parametrize("language", [lang for lang in LANGUAGES if lang != "en"])
def test_each_language_has_every_text_translated(language):
    translated = catalog(LOCALE_DIR / language / "LC_MESSAGES" / "messages.po")
    messages = {m.id: m for m in translated if m.id}
    assert set(messages) == set(source_messages()), "Run: pybabel update (see CONTRIBUTING.md)"
    for msgid, message in messages.items():
        assert message.string, f"No {language} translation for {msgid!r}"
        assert not message.fuzzy, f"Fuzzy {language} translation for {msgid!r}"
        assert message.auto_comments, f"No comment for {msgid!r}"
        assert set(PLACEHOLDER.findall(message.string)) == set(PLACEHOLDER.findall(msgid)), msgid
