"""The profile of the user: the values that the samples do not give.

Rules: docs/scores/README.md, section "Profile", and docs/profile.md. The profile is a local TOML
file that git ignores. The repository has no earlier file for personal settings, so this module
picks TOML: Python reads it with `tomllib`, and a person can edit it by hand. The path comes from
the environment variable `BODYHOOK_PROFILE`, as the other settings do.

The ranges below are Convention. They only reject a typing error. They are not a health claim.
"""

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .i18n import DEFAULT_LANGUAGE, LANGUAGES, N_, translate

SEXES = ("male", "female")  # the two formulas of docs/scores/strain.md, step 3
MAX_HEART_RATE_RANGE = (100, 250)  # count/min
RESTING_HEART_RATE_RANGE = (25, 120)  # count/min
FIRST_YEAR_OF_BIRTH = 1900
SLEEP_TARGET_RANGE = (4.0, 12.0)  # hours
KEYS = (
    "time_zone",
    "year_of_birth",
    "sex",
    "max_heart_rate",
    "resting_heart_rate",
    "sleep_target_hours",
    "language",
)

# Translators: Error text about the profile file, the local file with the values of the user. It
# appears when the coach reads the file. %(keys)s is the list of the unknown names in the file.
# %(valid)s is the list of the names that the file can have. Do not translate the names.
MSG_UNKNOWN_KEY = N_("unknown key in the profile: %(keys)s. Valid keys: %(valid)s")

# Translators: Error text about the profile file. It appears when the coach reads a file without
# the field time_zone. Keep time_zone and the example.
MSG_TIME_ZONE_REQUIRED = N_('time_zone is required, for example time_zone = "Europe/Berlin"')

# Translators: Error text about the profile file. It appears when the value of time_zone is not the
# name of a time zone of the IANA database. Keep time_zone and Europe/Berlin.
MSG_TIME_ZONE_UNKNOWN = N_("time_zone is not an IANA time zone name, for example Europe/Berlin")

# Translators: Error text about the profile file. It appears when a value must be a text but has
# a different type. %(key)s is the name of the field. Do not translate it.
MSG_NOT_TEXT = N_("%(key)s must be a text")

# Translators: Error text about the profile file. It appears when a value must be a whole number
# but has a different type. %(key)s is the name of the field. Do not translate it.
MSG_NOT_WHOLE = N_("%(key)s must be a whole number")

# Translators: Error text about the profile file. It appears when a value must be a number but has
# a different type. %(key)s is the name of the field. Do not translate it.
MSG_NOT_NUMBER = N_("%(key)s must be a number")

# Translators: Error text about the profile file. It appears when a number is too low or too high.
# %(key)s is the name of the field, do not translate it. %(low)s and %(high)s are the lowest and
# the highest valid number.
MSG_OUT_OF_RANGE = N_("%(key)s must be from %(low)s to %(high)s")

# Translators: Error text about the profile file. It appears when the resting heart rate is not
# lower than the maximum heart rate. Keep resting_heart_rate and max_heart_rate.
MSG_RESTING_NOT_LOWER = N_("resting_heart_rate must be lower than max_heart_rate")

# Translators: Error text about the profile file. It appears when a field has a value that is not
# one of the valid words. %(key)s is the name of the field. %(valid)s is the list of the valid
# words. Do not translate the name or the words.
MSG_NOT_ONE_OF = N_("%(key)s must be one of: %(valid)s")

# Translators: Error text about the profile file. It appears when there is no file. %(path)s is the
# path of the file. Keep the name profile.example.toml.
MSG_NO_FILE = N_("no profile file at %(path)s. Copy profile.example.toml and edit it.")

# Translators: Error text about the profile file. It appears when the file is not valid TOML (the
# format of the file). %(path)s is the path of the file. %(error)s is the message of the TOML
# reader in English.
MSG_NOT_TOML = N_("the profile file %(path)s is not valid TOML: %(error)s")

# Translators: Error text about the profile file. It appears when the coach cannot open or read the
# file. %(path)s is the path of the file. %(error)s is the message of the operating system.
MSG_CANNOT_READ = N_("cannot read the profile file %(path)s: %(error)s")

# Translators: Error text about the profile file. It appears when the file is not text in the
# encoding UTF-8. %(path)s is the path of the file.
MSG_NOT_UTF8 = N_("the profile file %(path)s is not text in UTF-8")

# Translators: Error text about the profile file. It appears when a value in the file is too large
# for the coach to read, for example a number with thousands of digits. %(path)s is the path of the
# file.
MSG_UNREADABLE_VALUE = N_("the profile file %(path)s has a value that the coach cannot read")


class ProfileError(Exception):
    """The profile file is missing, cannot be read, or has a value that is not valid. The text
    names the file and the key. It never contains the value, because the value is personal.

    The error carries the msgid and the values, so that the caller chooses the language with
    `text`. `str(error)` is the English text. `file` is put before the text.
    """

    def __init__(self, msgid: str, *, file: Path | None = None, **values: object):
        super().__init__(msgid)
        self.msgid = msgid
        self.values = values
        self.file = file

    def text(self, language: str = DEFAULT_LANGUAGE) -> str:
        message = translate(language, self.msgid, **self.values)
        return f"{self.file}: {message}" if self.file else message

    def __str__(self) -> str:
        return self.text()


@dataclass(frozen=True)
class Profile:
    time_zone: str
    year_of_birth: int | None = None
    sex: str | None = None
    max_heart_rate: int | None = None
    resting_heart_rate: int | None = None
    sleep_target_hours: float | None = None
    language: str = DEFAULT_LANGUAGE  # of the reason texts


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def parse_profile(data: Mapping[str, object], today: date | None = None) -> Profile:
    """The profile from the content of the file. `today` gives the last valid year of birth."""
    today = today or date.today()
    unknown = sorted(set(data) - set(KEYS))
    if unknown:
        raise ProfileError(MSG_UNKNOWN_KEY, keys=", ".join(unknown), valid=", ".join(KEYS))

    time_zone = data.get("time_zone")
    if time_zone is None:
        raise ProfileError(MSG_TIME_ZONE_REQUIRED)
    if not isinstance(time_zone, str):
        raise ProfileError(MSG_NOT_TEXT, key="time_zone")
    try:
        ZoneInfo(time_zone)
    except (ZoneInfoNotFoundError, ValueError):  # ValueError: an empty text or a path
        raise ProfileError(MSG_TIME_ZONE_UNKNOWN) from None

    def whole(key: str, low: int, high: int) -> int | None:
        value = data.get(key)
        if value is None:
            return None
        if not _is_int(value):
            raise ProfileError(MSG_NOT_WHOLE, key=key)
        if not low <= value <= high:  # type: ignore[operator]
            raise ProfileError(MSG_OUT_OF_RANGE, key=key, low=low, high=high)
        return value  # type: ignore[return-value]

    year_of_birth = whole("year_of_birth", FIRST_YEAR_OF_BIRTH, today.year)
    max_hr = whole("max_heart_rate", *MAX_HEART_RATE_RANGE)
    resting_hr = whole("resting_heart_rate", *RESTING_HEART_RATE_RANGE)
    if max_hr is not None and resting_hr is not None and resting_hr >= max_hr:
        raise ProfileError(MSG_RESTING_NOT_LOWER)

    sex = data.get("sex")
    if sex is not None and sex not in SEXES:  # a non-text value is not in the tuple either
        raise ProfileError(MSG_NOT_ONE_OF, key="sex", valid=", ".join(SEXES))

    target = data.get("sleep_target_hours")
    if target is not None:
        if not _is_number(target):
            raise ProfileError(MSG_NOT_NUMBER, key="sleep_target_hours")
        low, high = SLEEP_TARGET_RANGE
        if not low <= target <= high:  # type: ignore[operator]  # NaN fails this test too
            raise ProfileError(MSG_OUT_OF_RANGE, key="sleep_target_hours", low=f"{low:g}", high=f"{high:g}")
        target = float(target)  # type: ignore[arg-type]

    language = data.get("language", DEFAULT_LANGUAGE)
    if language not in LANGUAGES:
        raise ProfileError(MSG_NOT_ONE_OF, key="language", valid=", ".join(LANGUAGES))

    return Profile(
        time_zone=time_zone,
        year_of_birth=year_of_birth,
        sex=sex,  # type: ignore[arg-type]
        max_heart_rate=max_hr,
        resting_heart_rate=resting_hr,
        sleep_target_hours=target,
        language=language,  # type: ignore[arg-type]
    )


def load_profile(path: Path, today: date | None = None) -> Profile:
    """Read and check the profile file."""
    try:
        with path.open("rb") as file:
            data = tomllib.load(file)
    except FileNotFoundError:
        raise ProfileError(MSG_NO_FILE, path=path) from None
    except tomllib.TOMLDecodeError as error:
        raise ProfileError(MSG_NOT_TOML, path=path, error=error) from None
    except UnicodeDecodeError:  # its text holds bytes of the file
        raise ProfileError(MSG_NOT_UTF8, path=path) from None
    except (ValueError, RecursionError):  # a number with too many digits, or too deep nesting
        raise ProfileError(MSG_UNREADABLE_VALUE, path=path) from None
    except OSError as error:
        raise ProfileError(MSG_CANNOT_READ, path=path, error=error.strerror) from None
    try:
        return parse_profile(data, today)
    except ProfileError as error:
        raise ProfileError(error.msgid, file=path, **error.values) from None
