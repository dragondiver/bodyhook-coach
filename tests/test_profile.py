"""The profile file. All values are invented."""

from datetime import date
from fnmatch import fnmatch

import pytest
from conftest import ROOT

from bodyhook_coach.profile import KEYS, Profile, ProfileError, load_profile, parse_profile

TODAY = date(2030, 6, 1)
FULL = {
    "time_zone": "Europe/Berlin",
    "year_of_birth": 1990,
    "sex": "female",
    "max_heart_rate": 190,
    "resting_heart_rate": 60,
    "sleep_target_hours": 7.5,
    "language": "de",
}


def parse(**changes):
    return parse_profile(FULL | changes, TODAY)


def test_a_full_profile():
    assert parse() == Profile("Europe/Berlin", 1990, "female", 190, 60, 7.5, "de")


def test_only_the_time_zone_is_required():
    assert parse_profile({"time_zone": "UTC"}, TODAY) == Profile("UTC")
    with pytest.raises(ProfileError, match="time_zone is required"):
        parse_profile({}, TODAY)
    with pytest.raises(ProfileError, match="time_zone is required"):
        parse_profile({"year_of_birth": 1990}, TODAY)


def test_the_profile_is_frozen():
    with pytest.raises(AttributeError):
        parse().sex = "male"  # type: ignore[misc]


def test_an_unknown_key_is_an_error_and_names_the_valid_keys():
    with pytest.raises(ProfileError, match="unknown key in the profile: max_hr, weight") as error:
        parse(weight=70, max_hr=190)
    assert all(key in str(error.value) for key in KEYS)


@pytest.mark.parametrize("zone", ["Europe/Nowhere", "", "../etc/passwd", "berlin time"])
def test_a_time_zone_must_be_an_iana_name(zone):
    with pytest.raises(ProfileError, match="time_zone is not an IANA"):
        parse(time_zone=zone)


@pytest.mark.parametrize(
    "changes, message",
    [
        ({"time_zone": 1}, "time_zone must be a text"),
        ({"year_of_birth": "1990"}, "year_of_birth must be a whole number"),
        ({"year_of_birth": 1990.5}, "year_of_birth must be a whole number"),
        ({"year_of_birth": True}, "year_of_birth must be a whole number"),
        ({"max_heart_rate": 190.0}, "max_heart_rate must be a whole number"),
        ({"resting_heart_rate": "60"}, "resting_heart_rate must be a whole number"),
        ({"sleep_target_hours": "7"}, "sleep_target_hours must be a number"),
        ({"sleep_target_hours": True}, "sleep_target_hours must be a number"),
        ({"sex": 1}, "sex must be one of: male, female"),
        ({"sex": "other"}, "sex must be one of: male, female"),
        ({"sex": ""}, "sex must be one of: male, female"),
    ],
)
def test_a_value_of_the_wrong_type_is_an_error(changes, message):
    with pytest.raises(ProfileError, match=message):
        parse(**changes)


@pytest.mark.parametrize(
    "changes, message",
    [
        ({"year_of_birth": 1899}, "year_of_birth must be from 1900 to 2030"),
        ({"year_of_birth": 2031}, "year_of_birth must be from 1900 to 2030"),
        ({"max_heart_rate": 99}, "max_heart_rate must be from 100 to 250"),
        ({"max_heart_rate": 251}, "max_heart_rate must be from 100 to 250"),
        ({"resting_heart_rate": 24}, "resting_heart_rate must be from 25 to 120"),
        ({"resting_heart_rate": 121}, "resting_heart_rate must be from 25 to 120"),
        ({"sleep_target_hours": 3.9}, "sleep_target_hours must be from 4 to 12"),
        ({"sleep_target_hours": 12.1}, "sleep_target_hours must be from 4 to 12"),
        ({"sleep_target_hours": float("nan")}, "sleep_target_hours must be from 4 to 12"),
        ({"max_heart_rate": 100, "resting_heart_rate": 100}, "resting_heart_rate must be lower"),
    ],
)
def test_a_value_out_of_range_is_an_error(changes, message):
    with pytest.raises(ProfileError, match=message):
        parse(**changes)


def test_the_limits_are_valid():
    profile = parse(year_of_birth=2030, max_heart_rate=250, resting_heart_rate=25, sleep_target_hours=12)
    assert (profile.year_of_birth, profile.max_heart_rate) == (2030, 250)
    assert parse(year_of_birth=1900, max_heart_rate=100, resting_heart_rate=99, sleep_target_hours=4)


def test_an_integer_is_valid_as_the_sleep_target_and_becomes_a_float():
    assert parse(sleep_target_hours=8).sleep_target_hours == 8.0


def test_the_error_text_does_not_contain_the_value():
    with pytest.raises(ProfileError) as error:
        parse(max_heart_rate=987)
    assert "987" not in str(error.value)


def test_load_from_a_file(tmp_path):
    path = tmp_path / "profile.toml"
    path.write_text('time_zone = "UTC"\nmax_heart_rate = 185\n')
    assert load_profile(path, TODAY) == Profile("UTC", max_heart_rate=185)


def test_a_missing_file_says_where_to_start(tmp_path):
    with pytest.raises(ProfileError, match=r"no profile file at .*profile.example.toml"):
        load_profile(tmp_path / "missing.toml")


def test_a_broken_file_and_an_error_in_it_name_the_file(tmp_path):
    path = tmp_path / "profile.toml"
    path.write_text("time_zone = ")
    with pytest.raises(ProfileError, match="not valid TOML"):
        load_profile(path)
    path.write_text('time_zone = "UTC"\nsex = "x"\n')
    with pytest.raises(ProfileError, match=rf"{path.name}: sex must be one of"):
        load_profile(path)


def test_a_directory_is_not_a_profile(tmp_path):
    with pytest.raises(ProfileError, match="cannot read the profile file"):
        load_profile(tmp_path)


def test_the_example_file_is_valid_and_has_each_key():
    path = ROOT / "profile.example.toml"
    profile = load_profile(path)
    assert all(getattr(profile, key) is not None for key in KEYS)


def test_git_ignores_the_real_file_and_not_the_example():
    patterns = (ROOT / ".gitignore").read_text().split()
    assert any(fnmatch(name, pattern) for pattern in patterns for name in ["profile.local.toml"])
    assert not any(fnmatch("profile.example.toml", pattern) for pattern in patterns)


def test_the_language_is_english_without_the_key():
    assert parse_profile({"time_zone": "UTC"}, TODAY).language == "en"
    assert parse(language="en").language == "en"


@pytest.mark.parametrize("value", ["fr", "", "DE", 1, ["de"]])
def test_an_unknown_language_is_an_error(value):
    with pytest.raises(ProfileError, match="language must be one of: en, de"):
        parse(language=value)


def test_an_error_can_be_translated_and_keeps_the_file_and_the_key(tmp_path):
    path = tmp_path / "profile.toml"
    path.write_text('time_zone = "UTC"\nmax_heart_rate = 987\n')
    with pytest.raises(ProfileError) as error:
        load_profile(path, TODAY)
    assert str(error.value) == f"{path}: max_heart_rate must be from 100 to 250"
    assert error.value.text("de") == f"{path}: max_heart_rate muss zwischen 100 und 250 liegen"
    assert error.value.values == {"key": "max_heart_rate", "low": 100, "high": 250}


def test_a_missing_file_can_be_translated(tmp_path):
    with pytest.raises(ProfileError) as error:
        load_profile(tmp_path / "missing.toml")
    assert error.value.text("de").startswith("Keine Profildatei unter ")


@pytest.mark.parametrize(
    "content, message",
    [
        (b'time_zone = "UTC"\nsex = "\xff\xfesecret"\n', "is not text in UTF-8"),
        (
            b'time_zone = "UTC"\nmax_heart_rate = ' + b"7" * 5000 + b"\n",
            "has a value that the coach cannot read",
        ),
    ],
    ids=["not_utf8", "too_many_digits"],
)
def test_a_file_that_cannot_be_decoded_is_a_profile_error(tmp_path, content, message):
    path = tmp_path / "profile.toml"
    path.write_bytes(content)
    with pytest.raises(ProfileError, match=message) as error:
        load_profile(path, TODAY)
    assert "secret" not in str(error.value) and "777" not in str(error.value)
    assert error.value.__cause__ is None and error.value.__suppress_context__
    assert error.value.text("de").startswith("Die Profildatei ")
