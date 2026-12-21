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
)


class ProfileError(Exception):
    """The profile file is missing, cannot be read, or has a value that is not valid. The text
    names the file and the key. It never contains the value, because the value is personal."""


@dataclass(frozen=True)
class Profile:
    time_zone: str
    year_of_birth: int | None = None
    sex: str | None = None
    max_heart_rate: int | None = None
    resting_heart_rate: int | None = None
    sleep_target_hours: float | None = None


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def parse_profile(data: Mapping[str, object], today: date | None = None) -> Profile:
    """The profile from the content of the file. `today` gives the last valid year of birth."""
    today = today or date.today()
    unknown = sorted(set(data) - set(KEYS))
    if unknown:
        raise ProfileError(f"unknown key in the profile: {', '.join(unknown)}. Valid keys: {', '.join(KEYS)}")

    time_zone = data.get("time_zone")
    if time_zone is None:
        raise ProfileError('time_zone is required, for example time_zone = "Europe/Berlin"')
    if not isinstance(time_zone, str):
        raise ProfileError("time_zone must be a text")
    try:
        ZoneInfo(time_zone)
    except (ZoneInfoNotFoundError, ValueError):  # ValueError: an empty text or a path
        raise ProfileError("time_zone is not an IANA time zone name, for example Europe/Berlin") from None

    def whole(key: str, low: int, high: int) -> int | None:
        value = data.get(key)
        if value is None:
            return None
        if not _is_int(value):
            raise ProfileError(f"{key} must be a whole number")
        if not low <= value <= high:  # type: ignore[operator]
            raise ProfileError(f"{key} must be from {low} to {high}")
        return value  # type: ignore[return-value]

    year_of_birth = whole("year_of_birth", FIRST_YEAR_OF_BIRTH, today.year)
    max_hr = whole("max_heart_rate", *MAX_HEART_RATE_RANGE)
    resting_hr = whole("resting_heart_rate", *RESTING_HEART_RATE_RANGE)
    if max_hr is not None and resting_hr is not None and resting_hr >= max_hr:
        raise ProfileError("resting_heart_rate must be lower than max_heart_rate")

    sex = data.get("sex")
    if sex is not None and sex not in SEXES:  # a non-text value is not in the tuple either
        raise ProfileError(f"sex must be one of: {', '.join(SEXES)}")

    target = data.get("sleep_target_hours")
    if target is not None:
        if not _is_number(target):
            raise ProfileError("sleep_target_hours must be a number")
        low, high = SLEEP_TARGET_RANGE
        if not low <= target <= high:  # type: ignore[operator]  # NaN fails this test too
            raise ProfileError(f"sleep_target_hours must be from {low:g} to {high:g}")
        target = float(target)  # type: ignore[arg-type]

    return Profile(
        time_zone=time_zone,
        year_of_birth=year_of_birth,
        sex=sex,  # type: ignore[arg-type]
        max_heart_rate=max_hr,
        resting_heart_rate=resting_hr,
        sleep_target_hours=target,
    )


def load_profile(path: Path, today: date | None = None) -> Profile:
    """Read and check the profile file."""
    try:
        with path.open("rb") as file:
            data = tomllib.load(file)
    except FileNotFoundError:
        raise ProfileError(f"no profile file at {path}. Copy profile.example.toml and edit it.") from None
    except tomllib.TOMLDecodeError as error:
        raise ProfileError(f"the profile file {path} is not valid TOML: {error}") from None
    except OSError as error:
        raise ProfileError(f"cannot read the profile file {path}: {error.strerror}") from None
    try:
        return parse_profile(data, today)
    except ProfileError as error:
        raise ProfileError(f"{path}: {error}") from None
