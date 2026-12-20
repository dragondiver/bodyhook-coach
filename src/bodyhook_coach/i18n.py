"""Texts that a user sees. They live in gettext catalogs (src/bodyhook_coach/locale).

English is the language of the msgid, so it needs no catalog. German is compiled to a .mo file.
`N_` marks a msgid for the extraction. Each use has a "Translators:" comment above it.
"""

import gettext
from functools import cache
from pathlib import Path

LOCALE_DIR = Path(__file__).parent / "locale"
DOMAIN = "messages"
DEFAULT_LANGUAGE = "en"
LANGUAGES = ("en", "de")


def N_(msgid: str) -> str:
    """Marks a msgid for the extraction and returns it unchanged."""
    return msgid


@cache
def _catalog(language: str) -> gettext.NullTranslations:
    if language == DEFAULT_LANGUAGE:
        return gettext.NullTranslations()
    try:
        return gettext.translation(DOMAIN, LOCALE_DIR, languages=[language])
    except FileNotFoundError as error:
        raise RuntimeError(
            f"Catalog for '{language}' is missing. Build it with: "
            "pybabel compile -d src/bodyhook_coach/locale"
        ) from error


def load_catalogs() -> None:
    """Fails early if a compiled catalog is missing."""
    for language in LANGUAGES:
        _catalog(language)


def translate(language: str, msgid: str, **values: object) -> str:
    text = _catalog(language).gettext(msgid)
    return text % values if values else text


def pick_language(header: str | None) -> str:
    """Chooses a language from an Accept-Language header. English is the default."""
    best: tuple[float, int, str] | None = None
    for position, part in enumerate((header or "").split(",")):
        tag, *parameters = part.split(";")
        weight = 1.0
        for parameter in parameters:
            name, _, number = parameter.strip().partition("=")
            if name.strip().lower() == "q":
                try:
                    weight = float(number)
                except ValueError:
                    weight = 0.0
        language = tag.strip().lower().split("-")[0]
        if language in LANGUAGES and weight > 0:
            candidate = (-weight, position, language)
            best = candidate if best is None else min(best, candidate)
    return best[2] if best else DEFAULT_LANGUAGE
