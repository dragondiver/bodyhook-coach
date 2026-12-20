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
    assert codes.findall(english) == codes.findall(german) == ["200", "400", "401", "408", "413", "503"]


def test_readmes_link_the_documentation():
    assert "docs/receiver.md" in (ROOT / "README.md").read_text()
    assert "docs/receiver.de.md" in (ROOT / "README.de.md").read_text()
