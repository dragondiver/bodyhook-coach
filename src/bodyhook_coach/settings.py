"""Settings from environment variables."""

import os
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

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


# Translators: Error text of the receiver at startup, in the log of the program. The operator sees
# it when BODYHOOK_MCP_TOKEN is set, but is too short or has spaces or non-ASCII characters.
# %(min)d is the minimum length of the token.
MSG_MCP_TOKEN_SETTING = N_(
    "BODYHOOK_MCP_TOKEN is not valid. Set it to %(min)d or more printable characters without "
    "spaces, or leave it empty."
)

# Translators: Error text of the receiver at startup, in the log of the program. The operator sees
# it when the token of the MCP server is equal to the token of the app. Keep the names.
MSG_SAME_TOKEN = N_("BODYHOOK_MCP_TOKEN must be different from BODYHOOK_TOKEN.")

# Translators: Error text of the receiver at startup, in the log of the program. The operator sees
# it when only one or two of the three settings for the sign-in provider (OIDC) are set. Keep the
# names.
MSG_OIDC_INCOMPLETE = N_(
    "Set all of BODYHOOK_OIDC_ISSUER, BODYHOOK_OIDC_AUDIENCE and BODYHOOK_OIDC_SUBJECTS, or none of them."
)

# Translators: Error text of the receiver at startup, in the log of the program. The operator sees
# it when the address of the sign-in provider is not an https address. Keep the name.
MSG_OIDC_ISSUER = N_("BODYHOOK_OIDC_ISSUER must be a URL that starts with https://.")

# Translators: Error text of the receiver at startup, in the log of the program. The operator sees
# it when the public address of the coach is not usable. Keep BODYHOOK_PUBLIC_URL and the example.
MSG_PUBLIC_URL = N_(
    "BODYHOOK_PUBLIC_URL must be a URL without query, for example https://coach.example.com or "
    "https://example.com/coach."
)

# Translators: Error text of the receiver at startup, in the log of the program. The operator sees
# it when a sign-in provider (OIDC) is set, but the public address of the coach is missing or does
# not start with https. Keep BODYHOOK_PUBLIC_URL.
MSG_PUBLIC_URL_REQUIRED = N_(
    "With a sign-in provider, BODYHOOK_PUBLIC_URL must be set and must start with https://."
)


class SettingsError(Exception):
    """The environment has no usable settings."""


@dataclass(frozen=True)
class Oidc:
    """The sign-in provider whose tokens open the MCP server."""

    issuer: str  # exactly as the discovery document of the provider writes it
    audience: str
    subjects: frozenset[str]  # the user IDs that may read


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
    # The receiver does not read it. Each tool call of the MCP server does.
    profile_path: Path = Path("profile.local.toml")
    # The MCP server (docs/mcp.md). Without `mcp_token` and `oidc`, /mcp does not exist.
    mcp_token: str | None = None
    oidc: Oidc | None = None
    public_url: str | None = None  # the public base URL of the coach, without a slash at the end

    @property
    def mcp_enabled(self) -> bool:
        return self.mcp_token is not None or self.oidc is not None

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "Settings":
        env = os.environ if env is None else env
        token = env.get("BODYHOOK_TOKEN", "")
        if not _usable_token(token):
            raise SettingsError(translate("en", MSG_TOKEN_SETTING, min=MIN_TOKEN_LENGTH))
        megabytes = env.get("BODYHOOK_MAX_BODY_MB", "20").strip()
        if not re.fullmatch(r"[0-9]{1,6}", megabytes) or int(megabytes) < 1:
            raise SettingsError(translate("en", MSG_BODY_SETTING))
        pending = env.get("BODYHOOK_MAX_PENDING_MB", "2048").strip()
        if not re.fullmatch(r"[0-9]{1,8}", pending) or int(pending) < 1:
            raise SettingsError(translate("en", MSG_PENDING_SETTING))
        mcp_token = env.get("BODYHOOK_MCP_TOKEN", "") or None
        if mcp_token is not None:
            if not _usable_token(mcp_token):
                raise SettingsError(translate("en", MSG_MCP_TOKEN_SETTING, min=MIN_TOKEN_LENGTH))
            if mcp_token == token:
                raise SettingsError(translate("en", MSG_SAME_TOKEN))
        oidc = _oidc(env)
        public_url = _public_url(env)
        if oidc and not (public_url and public_url.startswith("https://")):
            raise SettingsError(translate("en", MSG_PUBLIC_URL_REQUIRED))
        return cls(
            mcp_token=mcp_token,
            oidc=oidc,
            public_url=public_url,
            token=token,
            db_path=Path(env.get("BODYHOOK_DB", "bodyhook.sqlite3")),
            max_body_bytes=int(megabytes) * 1024 * 1024,
            max_pending_bytes=int(pending) * 1024 * 1024,
            profile_path=Path(env.get("BODYHOOK_PROFILE", "profile.local.toml")),
        )


def _usable_token(token: str) -> bool:
    return len(token) >= MIN_TOKEN_LENGTH and re.fullmatch(r"[\x21-\x7e]+", token) is not None


def _oidc(env) -> Oidc | None:
    issuer = env.get("BODYHOOK_OIDC_ISSUER", "").strip()
    audience = env.get("BODYHOOK_OIDC_AUDIENCE", "").strip()
    listed = env.get("BODYHOOK_OIDC_SUBJECTS", "").strip()
    if not (issuer or audience or listed):
        return None
    subjects = frozenset(s.strip() for s in listed.split(",") if s.strip())
    if not (issuer and audience and subjects):
        raise SettingsError(translate("en", MSG_OIDC_INCOMPLETE))
    if not _web_url(issuer, ("https",)):
        raise SettingsError(translate("en", MSG_OIDC_ISSUER))
    return Oidc(issuer, audience, subjects)


def _public_url(env) -> str | None:
    value = env.get("BODYHOOK_PUBLIC_URL", "").strip().rstrip("/")
    if not value:
        return None
    if not _web_url(value, ("https", "http")):
        raise SettingsError(translate("en", MSG_PUBLIC_URL))
    return value


def _web_url(value: str, schemes: tuple[str, ...]) -> bool:
    """A URL with a host, a plain path, and without user, query or fragment."""
    if not re.fullmatch(r"[A-Za-z0-9._~:/\[\]-]+", value):
        return False
    try:
        parts = urlsplit(value)
        _ = parts.port  # raises for a port that is not a number
    except ValueError:
        return False
    return parts.scheme in schemes and bool(parts.hostname)
