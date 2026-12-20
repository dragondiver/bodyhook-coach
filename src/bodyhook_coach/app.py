"""The HTTP interface: POST /ingest and GET /health."""

import asyncio
import hmac
import json
import logging
import sqlite3
import traceback
from collections import Counter
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import ClientDisconnect

from .i18n import N_, load_catalogs, pick_language, translate
from .ingest import UUID, make_plan
from .settings import Settings
from .store import Store

log = logging.getLogger("bodyhook_coach")

MAX_ENTRIES = 1000

# Translators: Error text in the reply of POST /ingest (status 401). The app shows it when the
# token that the user entered is missing or incorrect.
MSG_UNAUTHORIZED = N_("The token is missing or incorrect.")

# Translators: Error text in the reply of POST /ingest (status 400). The app shows it when the
# body is not JSON, or is not text in UTF-8.
MSG_NOT_JSON = N_("The body is not valid JSON in UTF-8.")

# Translators: Error text in the reply of POST /ingest (status 400). The app shows it when the
# JSON has a different top-level type than an object.
MSG_NOT_OBJECT = N_("The batch must be a JSON object.")

# Translators: Error text in the reply of POST /ingest (status 400). The app shows it when the
# field "format" of the batch is not "bodyhook". Keep the quotation marks and the word bodyhook.
MSG_FORMAT = N_('The field "format" must be "bodyhook".')

# Translators: Error text in the reply of POST /ingest (status 400). The app shows it when the
# field "version" of the batch is not 1. This receiver supports only version 1.
MSG_VERSION = N_('The field "version" must be 1. This receiver does not know other versions.')

# Translators: Error text in the reply of POST /ingest (status 400). The app shows it when a
# field of the batch is missing or has a different type than a list. %(field)s is the name of
# the field, either "samples" or "deleted". Do not translate it.
MSG_NOT_LIST = N_('The field "%(field)s" must be a list.')

# Translators: Error text in the reply of POST /ingest (status 413). The app shows it when the
# body is larger than the limit. %(limit)d is the limit in megabytes.
MSG_TOO_LARGE = N_("The batch is larger than the limit of %(limit)d MB.")

# Translators: Error text in the reply of POST /ingest (status 413). The app shows it when a
# batch has too many entries. %(field)s is the name of the field, either "samples" or "deleted".
# Do not translate it. %(limit)d is the highest number of entries.
MSG_TOO_MANY = N_('The field "%(field)s" has more than %(limit)d entries.')

# Translators: Error text in the reply of POST /ingest and GET /health (status 503). The app
# shows it when the receiver cannot save the batch, for example because the disk is full.
# The app sends the batch again later.
MSG_UNAVAILABLE = N_("The receiver cannot use its database. Try again later.")

# Translators: Error text in the reply of POST /ingest (status 408). The app shows it when the
# receiver did not get the whole body within the time limit. The app sends the batch again later.
MSG_TIMEOUT = N_("The receiver did not get the whole batch in time. Send it again.")

# Translators: Error text of a reply with status 404. A user sees it if the URL has a wrong path.
MSG_NOT_FOUND = N_("There is nothing at this URL.")

# Translators: Error text of a reply with status 405. A user sees it if the URL has the right
# path, but the HTTP method is wrong.
MSG_METHOD = N_("This URL does not accept this HTTP method.")

# Translators: Error text of a reply with status 500. A user sees it if the receiver has a
# programming error. The details are only in the log of the receiver.
MSG_INTERNAL = N_("The receiver has an internal error.")


class Reply(Exception):
    """An error reply. `message` is a msgid, `values` fill its placeholders."""

    def __init__(self, status: int, message: str, **values: object):
        self.status, self.message, self.values = status, message, values


def _error(request: Request, status: int, message: str, **values: object) -> JSONResponse:
    language = pick_language(request.headers.get("accept-language"))
    headers = {"Connection": "close"} if status in (401, 408, 413) else {}
    if status == 401:
        headers["WWW-Authenticate"] = "Bearer"
    return JSONResponse({"error": translate(language, message, **values)}, status, headers)


def _check_token(request: Request, token: str) -> None:
    scheme, _, given = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not hmac.compare_digest(given.encode("latin-1"), token.encode()):
        raise Reply(401, MSG_UNAUTHORIZED)


def _check_declared_size(request: Request, limit: int) -> None:
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        raise Reply(413, MSG_TOO_LARGE, limit=limit // (1024 * 1024))


async def _read_body(request: Request, limit: int) -> bytes:
    """Reads the body, and stops at the limit. It also holds without Content-Length."""
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise Reply(413, MSG_TOO_LARGE, limit=limit // (1024 * 1024))
        chunks.append(chunk)
    return b"".join(chunks)


def _reject_constant(name: str):
    raise ValueError(name)  # NaN and Infinity are not JSON


def _parse(body: bytes) -> dict:
    """Parses the body and checks the envelope of the batch. Raises Reply for a bad batch."""
    try:
        batch = json.loads(body.decode("utf-8"), parse_constant=_reject_constant)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise Reply(400, MSG_NOT_JSON) from None
    if not isinstance(batch, dict):
        raise Reply(400, MSG_NOT_OBJECT)
    if batch.get("format") != "bodyhook":
        raise Reply(400, MSG_FORMAT)
    version = batch.get("version")
    if isinstance(version, bool) or not isinstance(version, int) or version != 1:
        raise Reply(400, MSG_VERSION)
    for name in ("samples", "deleted"):
        if not isinstance(batch.get(name), list):
            raise Reply(400, MSG_NOT_LIST, field=name)
    for name in ("samples", "deleted"):
        if len(batch[name]) > MAX_ENTRIES:
            raise Reply(413, MSG_TOO_MANY, field=name, limit=MAX_ENTRIES)
    return batch


def _handle(body: bytes, store: Store) -> dict:
    """Runs in a thread: parse, check each sample, write. Returns counts for the log."""
    batch = _parse(body)
    plan = make_plan(batch)
    store.save(plan)
    batch_id = batch.get("batch_id")
    types = Counter(s.type for s in plan.usable)
    log.info(
        "saved batch=%s samples=%d unusable=%d deleted=%d skipped_deletions=%d types=%s",
        batch_id if isinstance(batch_id, str) and UUID.fullmatch(batch_id) else "-",
        len(plan.usable),
        len(plan.unusable),
        len(plan.deleted),
        plan.skipped_deletions,
        dict(sorted(types.items())),
    )
    return {"saved": len(plan.usable), "unusable": len(plan.unusable), "deleted": len(plan.deleted)}


def _log_unexpected(error: Exception) -> None:
    # Log the place, not the message: a message can contain values from the batch.
    frame = traceback.extract_tb(error.__traceback__)[-1]
    log.error("unexpected %s at %s:%d", type(error).__name__, frame.filename, frame.lineno)


def _configure_logging() -> None:
    """Uvicorn configures only its own loggers. Without this, the INFO lines of the receiver are lost."""
    if not log.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s:     %(name)s %(message)s"))
        log.addHandler(handler)
    log.setLevel(logging.INFO)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    _configure_logging()
    load_catalogs()
    store = Store(settings.db_path)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        store.close()

    app = FastAPI(
        title="Bodyhook receiver",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        redirect_slashes=False,  # POST /ingest/ is a 404 with the JSON error, not a redirect
    )
    # One batch at a time: it limits the memory, and the app sends one batch at a time anyway.
    one_batch = asyncio.Lock()

    app.state.store = store  # for tests

    @app.exception_handler(Reply)
    async def reply(request: Request, error: Reply):
        return _error(request, error.status, error.message, **error.values)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, error: StarletteHTTPException):
        message = {404: MSG_NOT_FOUND, 405: MSG_METHOD}.get(error.status_code, MSG_INTERNAL)
        return _error(request, error.status_code, message)

    @app.post("/ingest")
    async def ingest(request: Request):
        _check_token(request, settings.token)  # before the body is read
        _check_declared_size(request, settings.max_body_bytes)
        async with one_batch:  # waiting here does not count for the time limit
            try:
                try:
                    async with asyncio.timeout(settings.body_timeout_s):
                        body = await _read_body(request, settings.max_body_bytes)
                except TimeoutError:
                    raise Reply(408, MSG_TIMEOUT) from None
                except ClientDisconnect:
                    log.info("client disconnected before the end of the body")
                    return Response(status_code=400)
                return await run_in_threadpool(_handle, body, store)
            except (sqlite3.OperationalError, OSError) as error:
                log.error("cannot save batch: %s", type(error).__name__)
                raise Reply(503, MSG_UNAVAILABLE) from None
            except Reply:
                raise
            except Exception as error:  # noqa: BLE001 - nothing may escape with a message
                _log_unexpected(error)
                raise Reply(500, MSG_INTERNAL) from None

    @app.get("/health")
    async def health():
        try:
            await run_in_threadpool(store.ping)
        except (sqlite3.OperationalError, OSError):
            raise Reply(503, MSG_UNAVAILABLE) from None
        except Exception as error:  # noqa: BLE001 - nothing may escape with a message
            _log_unexpected(error)
            raise Reply(500, MSG_INTERNAL) from None
        return {"status": "ok"}

    return app
