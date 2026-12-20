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


class SettingsError(Exception):
    """The environment has no usable settings."""


@dataclass(frozen=True)
class Settings:
    token: str
    db_path: Path
    max_body_bytes: int
    body_timeout_s: float = 60.0  # for reading one body; tests make it short

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "Settings":
        env = os.environ if env is None else env
        token = env.get("BODYHOOK_TOKEN", "")
        if len(token) < MIN_TOKEN_LENGTH or not re.fullmatch(r"[\x21-\x7e]+", token):
            raise SettingsError(translate("en", MSG_TOKEN_SETTING, min=MIN_TOKEN_LENGTH))
        megabytes = env.get("BODYHOOK_MAX_BODY_MB", "20").strip()
        if not re.fullmatch(r"[0-9]{1,6}", megabytes) or int(megabytes) < 1:
            raise SettingsError(translate("en", MSG_BODY_SETTING))
        return cls(
            token=token,
            db_path=Path(env.get("BODYHOOK_DB", "bodyhook.sqlite3")),
            max_body_bytes=int(megabytes) * 1024 * 1024,
        )
