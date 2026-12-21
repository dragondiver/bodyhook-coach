import logging

import pytest

from bodyhook_coach.app import create_app
from bodyhook_coach.settings import Settings, SettingsError

TOKEN = "a1" * 16


def test_defaults():
    settings = Settings.from_env({"BODYHOOK_TOKEN": TOKEN})
    assert settings.max_body_bytes == 20 * 1024 * 1024
    assert str(settings.db_path) == "bodyhook.sqlite3"


def test_values_from_environment():
    env = {"BODYHOOK_TOKEN": TOKEN, "BODYHOOK_DB": "/data/x.sqlite3", "BODYHOOK_MAX_BODY_MB": "3"}
    settings = Settings.from_env(env)
    assert (str(settings.db_path), settings.max_body_bytes) == ("/data/x.sqlite3", 3 * 1024 * 1024)


@pytest.mark.parametrize(
    "token",
    [None, "", "short", "a" * 31, "a" * 31 + " ", "a" * 31 + "\n", "a" * 31 + "ü", "a b" * 20],
)
def test_token_is_required_and_needs_32_characters(token):
    env = {} if token is None else {"BODYHOOK_TOKEN": token}
    with pytest.raises(SettingsError, match="BODYHOOK_TOKEN"):
        Settings.from_env(env)


def test_token_of_32_characters_is_enough():
    Settings.from_env({"BODYHOOK_TOKEN": "a" * 32})


@pytest.mark.parametrize("value", ["0", "-1", "abc", "1.5", "", "99999999"])
def test_body_limit_must_be_a_positive_whole_number(value):
    with pytest.raises(SettingsError, match="BODYHOOK_MAX_BODY_MB"):
        Settings.from_env({"BODYHOOK_TOKEN": TOKEN, "BODYHOOK_MAX_BODY_MB": value})


@pytest.mark.parametrize("value", ["0", "-1", "abc", "1.5", "", "999999999"])
def test_pending_limit_must_be_a_positive_whole_number(value):
    with pytest.raises(SettingsError, match="BODYHOOK_MAX_PENDING_MB"):
        Settings.from_env({"BODYHOOK_TOKEN": TOKEN, "BODYHOOK_MAX_PENDING_MB": value})


def test_pending_limit_default_and_value():
    assert Settings.from_env({"BODYHOOK_TOKEN": TOKEN}).max_pending_bytes == 2048 * 1024 * 1024
    env = {"BODYHOOK_TOKEN": TOKEN, "BODYHOOK_MAX_PENDING_MB": "512"}
    assert Settings.from_env(env).max_pending_bytes == 512 * 1024 * 1024


def test_app_does_not_start_without_token(monkeypatch):
    monkeypatch.delenv("BODYHOOK_TOKEN", raising=False)
    with pytest.raises(SettingsError):
        create_app()


def test_log_lines_of_the_receiver_have_a_handler(app):
    # Uvicorn configures only its own loggers. Without a handler, the INFO lines are lost.
    log = logging.getLogger("bodyhook_coach")
    assert log.handlers and log.level == logging.INFO


def test_profile_path_default_and_environment():
    assert str(Settings.from_env({"BODYHOOK_TOKEN": TOKEN}).profile_path) == "profile.local.toml"
    env = {"BODYHOOK_TOKEN": TOKEN, "BODYHOOK_PROFILE": "/etc/bodyhook/profile.toml"}
    assert str(Settings.from_env(env).profile_path) == "/etc/bodyhook/profile.toml"
