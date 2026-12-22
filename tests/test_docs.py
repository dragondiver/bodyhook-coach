"""The English and the German receiver documentation must say the same."""

import re

from conftest import ROOT


def read(name: str) -> str:
    return (ROOT / "docs" / name).read_text()


def test_code_blocks_and_structure_are_the_same():
    english, german = read("receiver.md"), read("receiver.de.md")
    blocks = re.compile(r"```\w*\n(.*?)```", re.DOTALL)
    assert blocks.findall(english) == blocks.findall(german)
    headings = re.compile(r"^#+ ", re.MULTILINE)
    assert len(headings.findall(english)) == len(headings.findall(german))
    codes = re.compile(r"^\| `(\d{3})` ", re.MULTILINE)
    assert (
        codes.findall(english)
        == codes.findall(german)
        == [
            *["200", "400", "401", "408", "413", "503"],  # POST /ingest
            *["200", "400", "401", "503"],  # GET /ingest
        ]
    )


def test_readmes_link_the_documentation():
    assert "docs/receiver.md" in (ROOT / "README.md").read_text()
    assert "docs/receiver.de.md" in (ROOT / "README.de.md").read_text()


def test_both_languages_name_the_new_setting_and_no_longer_say_the_receiver_is_behind():
    for name in ("receiver.md", "receiver.de.md"):
        text = read(name)
        assert "BODYHOOK_MAX_PENDING_MB" in text and "Retry-After" in text
        assert "Issue #7" not in text


def test_profile_documents_say_the_same_and_name_each_key():
    from bodyhook_coach.profile import KEYS

    english, german = read("profile.md"), read("profile.de.md")
    blocks = re.compile(r"```\w*\n(.*?)```", re.DOTALL)
    assert blocks.findall(english) == blocks.findall(german)
    rows = re.compile(r"^\| `(\w+)` \|", re.MULTILINE)
    assert rows.findall(english) == rows.findall(german) == list(KEYS)
    assert "BODYHOOK_PROFILE" in english and "BODYHOOK_PROFILE" in german


def test_strain_documents_name_each_reason_code_in_both_languages():
    from bodyhook_coach.scores import strain

    codes = [
        strain.WORKOUT_WITHOUT_HEART_RATE,
        strain.NO_MAX_HEART_RATE,
        strain.NO_RESTING_HEART_RATE,
        strain.NO_SEX,
        strain.HEART_RATE_RANGE_INVALID,
    ]
    for name in ("scores/strain.md", "scores/strain.de.md"):
        text = read(name)
        for code in codes:
            assert f"`{code}`" in text, (name, code)


def test_score_documents_have_the_same_number_of_convention_marks_in_both_languages():
    for name in ("README", "sleep", "recovery", "strain"):
        english, german = read(f"scores/{name}.md"), read(f"scores/{name}.de.md")
        assert len(re.findall(r"Mark: Convention", english)) == len(
            re.findall(r"Vermerk: Konvention", german)
        ), name


def test_no_rule_is_marked_proposed_any_more():
    names = [f"scores/{n}" for n in ("README", "sleep", "recovery", "strain")] + ["profile"]
    for name in names:
        assert not re.search(r"proposed", read(f"{name}.md"), re.IGNORECASE), name
        assert not re.search(r"vorgeschlagen", read(f"{name}.de.md"), re.IGNORECASE), name


def test_mcp_documents_say_the_same_and_name_each_setting():
    english, german = read("mcp.md"), read("mcp.de.md")
    blocks = re.compile(r"```\w*\n(.*?)```", re.DOTALL)
    assert blocks.findall(english) == blocks.findall(german)
    headings = re.compile(r"^#+ ", re.MULTILINE)
    assert len(headings.findall(english)) == len(headings.findall(german))
    for name in ("MCP_TOKEN", "OIDC_ISSUER", "OIDC_AUDIENCE", "OIDC_SUBJECTS", "PUBLIC_URL"):
        assert f"`BODYHOOK_{name}`" in english and f"`BODYHOOK_{name}`" in german
        assert f"BODYHOOK_{name}" in (ROOT / "compose.yaml").read_text()
