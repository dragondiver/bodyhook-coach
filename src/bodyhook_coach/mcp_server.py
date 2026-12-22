"""The MCP server at /mcp: two tools that only read (docs/mcp.md).

The app imports this module only if a sign-in for MCP is set. It adds these routes:

- `/mcp`: streamable HTTP of the official MCP SDK, behind the sign-in,
- with a sign-in provider: the protected resource metadata (RFC 9728), without sign-in.

The server has no sessions: each request stands alone. Tool names, descriptions and instructions
are model input, so they are English. Error texts come from the catalog.

The log never has a token, a health value or the message of an exception.
"""

import hmac
import logging
import re
import traceback
from collections.abc import Callable
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from functools import partial
from typing import Annotated, Any
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import anyio
import anyio.to_thread
from fastapi import FastAPI, Request
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from mcp_types import CallToolResult, TextContent, ToolAnnotations
from pydantic import BeforeValidator
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.types import Receive, Scope, Send

from .i18n import DEFAULT_LANGUAGE, N_, translate
from .mcp_results import DayResult, TrendResult, day_result, trend_result
from .oidc import OidcVerifier
from .profile import Profile, ProfileError, load_profile
from .scores.reader import read_day, read_trend
from .settings import Settings
from .store import Reader

log = logging.getLogger("bodyhook_coach.mcp")

PATH = "/mcp"
METADATA_PATH = "/.well-known/oauth-protected-resource"
MAX_DAYS = 28
FIRST_DATE = date(1900, 1, 1)
MAX_REQUEST_BYTES = 64 * 1024  # a tool call is small
LOCAL_HOSTS = ("127.0.0.1", "localhost", "[::1]")

# Translators: Error text of a tool of the MCP server. The AI model shows it to the user when the
# date of a request has the wrong form or is before the year 1900. Keep YYYY-MM-DD and the example.
MSG_DATE = N_("The date must have the form YYYY-MM-DD, for example 2030-01-15.")

# Translators: Error text of a tool of the MCP server. It appears when the date of a request is
# after today.
MSG_FUTURE = N_("The date is in the future. There are no scores for it.")

# Translators: Error text of a tool of the MCP server. It appears when the number of days of a
# trend is too low or too high. %(max)d is the highest number. Keep days, it is the name of the
# input.
MSG_DAYS = N_("days must be from 1 to %(max)d.")

# Translators: Error text of a tool of the MCP server. It appears when the coach has a programming
# error or cannot read its database. The details are only in the log of the coach.
MSG_TOOL_INTERNAL = N_("The coach cannot calculate the scores because of an internal error.")

INSTRUCTIONS = (
    "Bodyhook Coach gives recovery, sleep and strain scores of one person, calculated by code from "
    "Apple Health data. Do not calculate or estimate a score or a missing value yourself. Tell the "
    "user about each reason in a result: it says why a value is missing or limited. Compare numbers "
    "only if they have the same formula_version. Recovery can have no number until enough nights "
    "exist. This is not a medical device: give no diagnosis.\n\n"
    "get_day gives one day with the measurements. get_trend gives up to 28 days with the numbers "
    "only. A day with the reason day_not_complete can still change. A day without a workout in the "
    "data has strain 0. A recovery number can come from one measurement only: a reason with a "
    "measurement says that this measurement is not in the number. Days with different measurements "
    "behind the number are not directly comparable."
)
DAY_NOTE = (
    " A day with the reason day_not_complete is an interim state. A day without a workout in the "
    "data has strain 0."
)
GET_DAY = (
    "Recovery, sleep and strain of one day with number, measurements, rating, reasons and formula "
    "version. date: YYYY-MM-DD, default today in the time zone of the user. A night belongs to the "
    "day on which it ends, a workout to the day on which it starts."
) + DAY_NOTE
GET_TREND = (
    "The numbers, reasons and formula versions of recovery, sleep and strain for each day of a "
    "period, without measurements. end_date: last day, YYYY-MM-DD, default today. days: number of "
    "days, 1 to 28, default 28."
) + DAY_NOTE


class _KindOnly(logging.Handler):
    """The log lines of the MCP SDK can hold a request, a result or an exception. This handler
    writes only where a line comes from and, for an exception, its kind."""

    def emit(self, record: logging.LogRecord) -> None:
        kind = f" ({record.exc_info[0].__name__})" if record.exc_info and record.exc_info[0] else ""
        log.log(record.levelno, "MCP SDK: message from %s:%d%s", record.name, record.lineno, kind)


def _quiet_sdk() -> None:
    sdk = logging.getLogger("mcp")
    sdk.setLevel(logging.WARNING)
    sdk.propagate = False
    if not any(isinstance(h, _KindOnly) for h in sdk.handlers):
        sdk.addHandler(_KindOnly())


def _log_kind(text: str, error: BaseException) -> None:
    # The place and the kind, never the message and never the chain: they can hold values.
    frames = traceback.extract_tb(error.__traceback__)
    place = f" at {frames[-1].filename}:{frames[-1].lineno}" if frames else ""
    log.error("%s: %s%s", text, type(error).__name__, place)


class _ToolFailure(Exception):
    def __init__(self, text: str):
        super().__init__(text)
        self.text = text


# `true` is not a number of days. Pydantic would read it as 1; 0 gets the text of the range.
Days = Annotated[int, BeforeValidator(lambda value: 0 if isinstance(value, bool) else value)]


class McpService:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.clock: Callable[[], datetime] = lambda: datetime.now(UTC)  # tests replace it
        self.verifier = OidcVerifier(settings.oidc) if settings.oidc else None
        self._server: MCPServer | None = None
        self._limiter: anyio.CapacityLimiter | None = None
        self._turn: anyio.Lock | None = None

    # --- The tools --------------------------------------------------------------------------------

    def _build(self) -> MCPServer:
        server = MCPServer("bodyhook-coach", instructions=INSTRUCTIONS, log_level=None, subscriptions=False)
        read_only = ToolAnnotations(
            read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False
        )

        async def get_day(ctx: Context, date: str | None = None) -> DayResult:
            return await self._call("get_day", ctx, partial(self.day, date))

        async def get_trend(ctx: Context, end_date: str | None = None, days: Days = MAX_DAYS) -> TrendResult:
            return await self._call("get_trend", ctx, partial(self.trend, end_date, days))

        server.add_tool(get_day, description=GET_DAY, annotations=read_only)
        server.add_tool(get_trend, description=GET_TREND, annotations=read_only)
        return server

    async def _call(self, name: str, context: Context, work: Callable) -> Any:
        """Runs `work` in a thread, one call at a time. A call whose client is gone when its turn
        comes does not start. An expected failure is an error result with its text. Nothing else
        leaves the coach."""
        assert self._turn is not None
        try:
            async with self._turn:
                request = context.request_context.request
                if request is not None and await request.is_disconnected():
                    log.info("tool %s not started: the client is gone", name)
                    return CallToolResult(content=[], is_error=True)  # nobody reads it
                return await anyio.to_thread.run_sync(work, limiter=self._limiter)
        except _ToolFailure as failure:
            text = failure.text
        except Exception as error:  # noqa: BLE001 - no internals in a result, no message in the log
            _log_kind(f"tool {name} failed", error)
            text = translate(self._language(), MSG_TOOL_INTERNAL)
        return CallToolResult(content=[TextContent(type="text", text=text)], is_error=True)

    def _language(self) -> str:
        try:
            return load_profile(self.settings.profile_path).language
        except Exception:  # noqa: BLE001 - this is only for the language of an error text
            return DEFAULT_LANGUAGE

    def _profile(self) -> Profile:
        """Read at each call, so that a change of the file needs no restart."""
        try:
            return load_profile(self.settings.profile_path)
        except ProfileError as error:
            log.warning("the profile file is missing or not valid")
            raise _ToolFailure(error.text(DEFAULT_LANGUAGE)) from None

    def _date(self, text: str | None, profile: Profile) -> date:
        today = self.clock().astimezone(ZoneInfo(profile.time_zone)).date()
        if text is None:
            return today
        try:
            if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text):
                raise ValueError
            day = date.fromisoformat(text)
            if day < FIRST_DATE:
                raise ValueError
        except ValueError:
            raise _ToolFailure(translate(profile.language, MSG_DATE)) from None
        if day > today:
            raise _ToolFailure(translate(profile.language, MSG_FUTURE))
        return day

    def day(self, text: str | None) -> DayResult:
        profile = self._profile()
        day = self._date(text, profile)
        reader = Reader(self.settings.db_path)
        try:
            scores = read_day(reader, day, profile)
            return day_result(scores, reader.last_received_at(), reader.has_waiting_batches(), profile)
        finally:
            reader.close()

    def trend(self, end_date: str | None, days: int) -> TrendResult:
        profile = self._profile()
        last = self._date(end_date, profile)
        if not 1 <= days <= MAX_DAYS:
            raise _ToolFailure(translate(profile.language, MSG_DAYS, max=MAX_DAYS))
        reader = Reader(self.settings.db_path)
        try:
            scores = read_trend(reader, last - timedelta(days=days - 1), last, profile)
            return trend_result(scores, reader.last_received_at(), reader.has_waiting_batches(), profile)
        finally:
            reader.close()

    # --- HTTP -------------------------------------------------------------------------------------

    def _security(self) -> TransportSecuritySettings:
        """The Host and Origin check of the SDK: localhost, and the host of the public URL."""
        hosts = [f"{h}{port}" for h in LOCAL_HOSTS for port in ("", ":*")]
        origins = [f"{scheme}://{host}" for scheme in ("http", "https") for host in hosts]
        if self.settings.public_url:
            url = urlsplit(self.settings.public_url)
            default = 443 if url.scheme == "https" else 80
            bare = url.netloc.removesuffix(f":{default}")
            public = [bare, f"{bare}:{default}"] if url.port in (None, default) else [url.netloc]
            hosts += public
            origins += [f"{url.scheme}://{host}" for host in public]
        return TransportSecuritySettings(allowed_hosts=hosts, allowed_origins=origins)

    @asynccontextmanager
    async def run(self):
        """For the lifespan of the app."""
        _quiet_sdk()
        self._turn = anyio.Lock()  # at most one calculation at a time
        self._limiter = anyio.CapacityLimiter(1)  # its own thread, not one of /ingest
        server = self._build()
        server.streamable_http_app(
            streamable_http_path=PATH,
            json_response=True,
            stateless_http=True,
            max_request_body_size=MAX_REQUEST_BYTES,
            transport_security=self._security(),
        )
        async with server.session_manager.run():
            self._server = server
            try:
                yield
            finally:
                self._server = None

    async def authorized(self, request: Request) -> bool:
        scheme, _, given = request.headers.get("authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not given:
            return False
        fixed = self.settings.mcp_token
        if fixed is not None and hmac.compare_digest(given.encode("latin-1"), fixed.encode()):
            return True
        return self.verifier is not None and await self.verifier.verify(given)

    def add_routes(self, app: FastAPI, unauthorized: Callable[[Request], JSONResponse]) -> None:
        metadata_url = None
        if self.settings.oidc:
            url = urlsplit(f"{self.settings.public_url}{PATH}")
            metadata_path = METADATA_PATH + url.path
            metadata_url = f"{url.scheme}://{url.netloc}{metadata_path}"
            document = {
                "resource": url.geturl(),
                "authorization_servers": [self.settings.oidc.issuer],
                "bearer_methods_supported": ["header"],
                "resource_name": "Bodyhook Coach",
            }

            @app.get(metadata_path)
            async def protected_resource_metadata():
                return document

        service = self

        class Endpoint:
            """An ASGI app, so that the route takes each method."""

            async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
                request = Request(scope)
                if not await service.authorized(request):
                    response = unauthorized(request)
                    if metadata_url:
                        challenge = f'Bearer resource_metadata="{metadata_url}"'
                        if "authorization" in request.headers:
                            challenge = challenge.replace("Bearer ", 'Bearer error="invalid_token", ')
                        response.headers["WWW-Authenticate"] = challenge
                    await response(scope, receive, send)
                    return
                started = False

                async def watch(message) -> None:
                    nonlocal started
                    started = started or message["type"] == "http.response.start"
                    await send(message)

                try:
                    assert service._server is not None  # the lifespan of the app is running
                    await service._server.session_manager.handle_request(scope, receive, watch)
                except Exception as error:  # noqa: BLE001 - nothing may escape with a message
                    _log_kind("MCP request failed", error)
                    if not started:
                        await JSONResponse({"error": "internal error"}, 500)(scope, receive, send)

        app.router.routes.append(Route(PATH, Endpoint()))
