"""Settings from environment variables."""

import os
import re
from dataclasses import dataclass
from pathlib import Path

from .i18n import N_, translate

MIN_TOKEN_LENGTH = 32

# Translators: Error text of the receiver at startup, in the log of the program. The operator
# sees it when BODYHOOK_TOKEN is missing, too short, or has spaces or non-ASCII characters.
# %(min)d is the minimum length of the token.
MSG_TOKEN_SETTING = N_(
    "BODYHOOK_TOKEN is missing or not valid. Set it to %(min)d or more printable characters "
    "without spaces, for example the output of: openssl rand -hex 32"
)

# Translators: Error text of the receiver at startup, in the log of the program. The operator
# sees it when BODYHOOK_MAX_BODY_MB is not a whole number of 1 or more.
MSG_BODY_SETTING = N_("BODYHOOK_MAX_BODY_MB must be a whole number of 1 or more.")

# Translators: Error text of the receiver at startup, in the log of the program. The operator
# sees it when BODYHOOK_MAX_PENDING_MB is not a whole number of 1 or more.
MSG_PENDING_SETTING = N_("BODYHOOK_MAX_PENDING_MB must be a whole number of 1 or more.")


class SettingsError(Exception):
    """The environment has no usable settings."""


@dataclass(frozen=True)
class Settings:
    token: str
    db_path: Path
    max_body_bytes: int
    # Limit for the raw batches that wait for processing. 2 GB holds the full history of a
    # long-time user (about 2.3 million samples, 0.8 GB as raw batches) and leaves room on an
    # SD card of 32 GB. The app waits and sends again when the limit is reached.
    max_pending_bytes: int = 2048 * 1024 * 1024
    body_timeout_s: float = 60.0  # for reading one body; tests make it short
    retry_after_s: int = 60  # the Retry-After of a 503 because the limit is reached
    start_worker: bool = True  # tests start it later
    max_tries: int = 5  # tries of one batch before the queue stops
    retry_delay_s: float = 5.0  # wait between two tries
    # The local file with the profile of the user (src/bodyhook_coach/profile.py). Git ignores it.
    # Nothing in the receiver reads it yet; the scores will.
    profile_path: Path = Path("profile.local.toml")

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "Settings":
        env = os.environ if env is None else env
        token = env.get("BODYHOOK_TOKEN", "")
        if len(token) < MIN_TOKEN_LENGTH or not re.fullmatch(r"[\x21-\x7e]+", token):
            raise SettingsError(translate("en", MSG_TOKEN_SETTING, min=MIN_TOKEN_LENGTH))
        megabytes = env.get("BODYHOOK_MAX_BODY_MB", "20").strip()
        if not re.fullmatch(r"[0-9]{1,6}", megabytes) or int(megabytes) < 1:
            raise SettingsError(translate("en", MSG_BODY_SETTING))
        pending = env.get("BODYHOOK_MAX_PENDING_MB", "2048").strip()
        if not re.fullmatch(r"[0-9]{1,8}", pending) or int(pending) < 1:
            raise SettingsError(translate("en", MSG_PENDING_SETTING))
        return cls(
            token=token,
            db_path=Path(env.get("BODYHOOK_DB", "bodyhook.sqlite3")),
            max_body_bytes=int(megabytes) * 1024 * 1024,
            max_pending_bytes=int(pending) * 1024 * 1024,
            profile_path=Path(env.get("BODYHOOK_PROFILE", "profile.local.toml")),
        )
