"""The tools of the MCP server over HTTP. The data is invented."""

import json
import logging
import socket
import threading
import time
from datetime import UTC, date, datetime, timedelta
from urllib.parse import urlsplit

import anyio
import httpx2
import pytest
from conftest import AUTH, TOKEN, make_batch, settle
from fastapi.testclient import TestClient
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from test_scores_reader_recovery import fill

from bodyhook_coach import mcp_results
from bodyhook_coach import mcp_server as server
from bodyhook_coach.settings import Settings

MCP_TOKEN = "m" * 32
DAY = date(2030, 3, 15)
NOW = datetime(2030, 3, 16, 9, 0, tzinfo=UTC)
PROFILE = 'time_zone = "Europe/Berlin"\nsex = "female"\nyear_of_birth = 1990\n'
HEADERS = {"Authorization": f"Bearer {MCP_TOKEN}", "Accept": "application/json, text/event-stream"}


@pytest.fixture
def settings(tmp_path) -> Settings:
    profile = tmp_path / "profile.local.toml"
    profile.write_text(PROFILE)
    return Settings(
        token=TOKEN,
        db_path=tmp_path / "test.sqlite3",
        max_body_bytes=1024 * 1024,
        retry_delay_s=0.0,
        profile_path=profile,
        mcp_token=MCP_TOKEN,
    )


@pytest.fixture
def client(app):
    app.state.mcp.clock = lambda: NOW
    with TestClient(app, base_url="http://localhost:8000") as test_client:
        yield test_client


def rpc(client, method: str, params: dict | None = None, **headers):
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
    return client.post("/mcp", json=body, headers=HEADERS | headers)


def call(client, name: str, **arguments) -> dict:
    reply = rpc(client, "tools/call", {"name": name, "arguments": arguments})
    assert reply.status_code == 200, reply.text
    return reply.json()["result"]


def ok(client, name: str, **arguments) -> dict:
    result = call(client, name, **arguments)
    assert not result.get("isError"), result
    return result["structuredContent"]


def error(client, name: str, **arguments) -> str:
    result = call(client, name, **arguments)
    assert result["isError"], result
    return result["content"][0]["text"]


def received(app, moment: str) -> None:
    """A processed batch that arrived at `moment`."""
    app.state.worker.stop()
    store = app.state.store
    store._db.execute(
        "INSERT INTO batches (installation_id, batch_id, run_id, received_at, size, state)"
        " VALUES ('i', ?, 'r', ?, 0, 1)",
        (moment, moment),
    )


def codes(reasons: list[dict]) -> list[str]:
    return [r["code"] for r in reasons]


def test_the_two_tools_only_read_and_have_typed_results(client):
    tools = {t["name"]: t for t in rpc(client, "tools/list").json()["result"]["tools"]}
    assert set(tools) == {"get_day", "get_trend"}
    for tool in tools.values():
        assert tool["annotations"]["readOnlyHint"] is True
        assert tool["annotations"]["destructiveHint"] is False
        assert tool["outputSchema"]["type"] == "object"
    assert "recovery" in tools["get_day"]["outputSchema"]["properties"]


def test_the_instructions_stand_alone_in_the_first_512_characters(client):
    params = {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "t", "version": "1"},
    }
    text = rpc(client, "initialize", params).json()["result"]["instructions"][:512]
    for part in (
        "by code",
        "Do not calculate",
        "each reason",
        "formula_version",
        "Recovery can have no",
        "no diagnosis",
    ):
        assert part in text


def test_a_day_with_data(client, app):
    fill(app.state.store, DAY)
    received(app, "2030-03-16T08:00:00.000Z")
    result = ok(client, "get_day", date="2030-03-15")
    assert result["date"] == "2030-03-15"
    assert result["data_received_at"] == "2030-03-16T09:00:00+01:00"
    assert result["reasons"] == []
    recovery = result["recovery"]
    assert recovery["number"] == 75.0
    assert recovery["formula_version"] == "recovery-4"
    assert recovery["hrv"]["rating"] == "in"
    assert recovery["hrv"]["nights_in_baseline"] == 28
    assert recovery["sleeping_heart_rate"]["night_bpm"] == 58.5
    assert result["sleep"]["main_sleep"]["duration_minutes"] == 420.0
    assert result["strain"]["number"] == 0.0 and result["strain"]["reasons"] == []


def test_the_default_day_is_today_in_the_zone_of_the_profile(client, app):
    app.state.mcp.clock = lambda: datetime(2030, 3, 15, 23, 30, tzinfo=UTC)  # 16 March in Berlin
    assert ok(client, "get_day")["date"] == "2030-03-16"


def test_recovery_without_a_number_says_the_counts(client, app):
    fill(app.state.store, DAY)
    app.state.store._db.execute("DELETE FROM samples WHERE start < '2030-03-06'")
    recovery = ok(client, "get_day", date="2030-03-15")["recovery"]
    assert recovery["number"] is None
    assert [(r["code"], r["measurement"]) for r in recovery["reasons"]] == [
        ("no_baseline", "hrv"),
        ("no_baseline", "sleeping_heart_rate"),
    ]
    hrv = recovery["hrv"]
    assert (hrv["nights_in_baseline"], hrv["baseline_nights_required"]) == (2, 14)
    assert "2" in hrv["reason"]["text"] and "14" in recovery["reasons"][0]["text"]


def test_the_texts_are_in_the_language_of_the_profile_and_an_edit_needs_no_restart(client, settings):
    first = ok(client, "get_day")["sleep"]["reasons"][0]
    settings.profile_path.write_text(PROFILE + 'language = "de"\n')
    second = ok(client, "get_day")["sleep"]["reasons"][0]
    assert first["code"] == second["code"] == "no_sleep"
    assert first["text"] != second["text"] and "Hauptschlaf" in second["text"]


@pytest.mark.parametrize(
    ("moment", "expected"),
    [
        ("2030-03-15T22:59:59.999Z", ["day_not_complete"]),  # 23:59:59 in Berlin
        ("2030-03-15T23:00:00.000Z", []),  # midnight
    ],
)
def test_a_day_is_complete_when_data_arrived_after_its_end(client, app, moment, expected):
    fill(app.state.store, DAY)
    received(app, moment)
    result = ok(client, "get_day", date="2030-03-15")
    assert codes(result["reasons"]) == expected
    assert result["recovery"]["number"] == 75.0  # the numbers stay
    days = ok(client, "get_trend", end_date="2030-03-15", days=2)["days"]
    assert [codes(d["reasons"]) for d in days] == [[], expected]


def test_without_data_the_time_is_null_and_the_day_is_not_complete(client):
    result = ok(client, "get_day")
    assert result["data_received_at"] is None
    assert codes(result["reasons"]) == ["day_not_complete"]


def test_a_batch_that_waits_does_not_count(client, app):
    app.state.worker.stop()
    assert client.post("/ingest", json=make_batch(), headers=AUTH).status_code == 200
    assert ok(client, "get_day")["data_received_at"] is None
    app.state.worker.start()
    settle(app.state.settings)
    assert ok(client, "get_day")["data_received_at"] is not None


def test_a_trend_has_numbers_reasons_and_versions_without_measurements(client, app):
    fill(app.state.store, DAY)
    result = ok(client, "get_trend", end_date="2030-03-15")
    assert len(result["days"]) == 28
    last = result["days"][-1]
    assert last["date"] == "2030-03-15"
    assert set(last) == {"date", "reasons", "recovery", "sleep", "strain"}
    assert set(last["recovery"]) == {"number", "formula_version", "reasons"}
    day = ok(client, "get_day", date="2030-03-15")
    for name in ("recovery", "sleep", "strain"):
        assert last[name] == {k: day[name][k] for k in ("number", "formula_version", "reasons")}
    first = result["days"][0]
    assert first["recovery"]["number"] is None
    assert codes(first["recovery"]["reasons"]) == ["no_baseline", "no_baseline"]


def test_a_reason_names_its_measurement_and_has_its_counts(client, app):
    fill(app.state.store, DAY)
    app.state.store._db.execute("DELETE FROM samples WHERE type = 'heartbeat_series'")
    day = ok(client, "get_day", date="2030-03-15")
    assert day["recovery"]["number"] is not None  # from the sleeping heart rate only
    last = ok(client, "get_trend", end_date="2030-03-15", days=1)["days"][0]
    for reasons in (day["recovery"]["reasons"], last["recovery"]["reasons"]):
        assert [(r["code"], r["measurement"]) for r in reasons] == [
            ("no_heartbeat_series", "hrv"),
            ("no_baseline", "hrv"),
        ]
        assert "0" in reasons[1]["text"]
    assert day["sleep"]["reasons"] == [] or day["sleep"]["reasons"][0]["measurement"] is None


def waiting(app, failed: int) -> None:
    """A batch that waits for processing, or that failed and stops the queue."""
    app.state.worker.stop()
    app.state.store._db.execute(
        "INSERT INTO batches (installation_id, batch_id, run_id, received_at, size, state, failed)"
        " VALUES ('i', ?, 'r', '2030-03-16T08:30:00.000Z', 0, 0, ?)",
        (f"waiting-{failed}", failed),
    )


@pytest.mark.parametrize("failed", [0, 1])
def test_a_batch_that_waits_makes_each_day_not_complete(client, app, failed):
    received(app, "2030-03-16T08:00:00.000Z")
    waiting(app, failed)
    assert codes(ok(client, "get_day", date="2030-03-15")["reasons"]) == ["day_not_complete"]
    for entry in ok(client, "get_trend", end_date="2030-03-15", days=3)["days"]:
        assert codes(entry["reasons"]) == ["day_not_complete"]


def test_a_day_is_complete_when_all_batches_are_processed(client, app):
    received(app, "2030-03-16T08:00:00.000Z")
    assert ok(client, "get_day", date="2030-03-15")["reasons"] == []
    for entry in ok(client, "get_trend", end_date="2030-03-15", days=3)["days"]:
        assert entry["reasons"] == []


@pytest.mark.parametrize("name", ["get_day", "get_trend"])
def test_the_description_of_a_tool_stands_without_the_instructions(client, name):
    tools = {t["name"]: t for t in rpc(client, "tools/list").json()["result"]["tools"]}
    assert "day_not_complete" in tools[name]["description"]
    assert "strain 0" in tools[name]["description"]


@pytest.mark.parametrize(
    ("name", "arguments", "text"),
    [
        ("get_trend", {"days": 29}, "from 1 to 28"),
        ("get_trend", {"days": 0}, "from 1 to 28"),
        ("get_trend", {"days": True}, "from 1 to 28"),
        ("get_trend", {"days": False}, "from 1 to 28"),
        ("get_trend", {"end_date": "2030-03-17"}, "in the future"),
        ("get_day", {"date": "2030-03-17"}, "in the future"),
        ("get_day", {"date": "15.03.2030"}, "YYYY-MM-DD"),
        ("get_day", {"date": "2030-02-30"}, "YYYY-MM-DD"),
        ("get_day", {"date": "0001-01-01"}, "YYYY-MM-DD"),
    ],
)
def test_wrong_arguments_are_errors_with_a_clear_text(client, name, arguments, text):
    assert text in error(client, name, **arguments)


@pytest.mark.parametrize(
    ("content", "text"),
    [
        (None, "no profile file"),
        ('time_zone = "Nowhere/None"', "IANA"),
        ("time_zone = " + "[" * 100_000, "cannot read"),
        ('time_zone = "Europe/Berlin"\nmax_heart_rate = 9999', "max_heart_rate"),
    ],
)
def test_a_missing_or_invalid_profile_is_an_error_and_the_receiver_runs_on(
    client, settings, content, text, caplog
):
    if content is None:
        settings.profile_path.unlink()
    else:
        settings.profile_path.write_text(content)
    for name in ("get_day", "get_trend"):
        assert text in error(client, name)
    assert client.get("/health").status_code == 200
    assert client.post("/ingest", json=make_batch(), headers=AUTH).status_code == 200
    assert "9999" not in caplog.text and "Nowhere" not in caplog.text


def test_an_unexpected_error_gives_a_general_text_and_no_value_in_the_log(client, app, monkeypatch, caplog):
    def explode(*_):
        raise RuntimeError("secret value 123.45")

    monkeypatch.setattr(mcp_results, "_scores", explode)
    with caplog.at_level(logging.DEBUG):
        text = error(client, "get_day")
    assert text == "The coach cannot calculate the scores because of an internal error."
    assert "RuntimeError" in caplog.text
    assert "123.45" not in caplog.text


def test_a_get_is_not_allowed(client):
    assert client.get("/mcp", headers=HEADERS).status_code == 405


def test_a_large_request_is_refused(client):
    assert rpc(client, "tools/list", {"x": "a" * 100_000}).status_code == 413


@pytest.mark.parametrize("mode", ["auto", "legacy"])
def test_the_client_of_the_sdk_can_call_a_tool(live_server, mode):
    async def run():
        async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {MCP_TOKEN}"}) as http:
            transport = streamable_http_client(f"{live_server}/mcp", http_client=http)
            async with Client(transport, mode=mode) as mcp:
                tools = await mcp.list_tools()
                day = await mcp.call_tool("get_day", {})
                trend = await mcp.call_tool("get_trend", {"days": 3})
        return tools, day, trend

    tools, day, trend = anyio.run(run)
    assert {t.name for t in tools.tools} == {"get_day", "get_trend"}
    assert not day.is_error and day.structured_content["sleep"]["number"] is None
    assert len(trend.structured_content["days"]) == 3


def test_ingest_answers_while_a_trend_is_calculated(live_server, monkeypatch):
    started, release = threading.Event(), threading.Event()
    running = []

    def slow(*args):
        running.append(1)
        started.set()
        assert release.wait(20)
        return []

    monkeypatch.setattr(server, "read_trend", slow)
    replies = []

    def ask():
        body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "get_trend"}}
        replies.append(httpx2.post(f"{live_server}/mcp", json=body, headers=HEADERS, timeout=30))

    threads = [threading.Thread(target=ask) for _ in range(2)]
    for thread in threads:
        thread.start()
    assert started.wait(10)
    try:
        assert httpx2.post(f"{live_server}/ingest", json=make_batch(), headers=AUTH).status_code == 200
        status = httpx2.get(
            f"{live_server}/ingest",
            params={"installation_id": "ad45f23d-3b1a-41df-987f-d2803bab6c39"},
            headers=AUTH,
        )
        assert status.status_code == 200
        assert len(running) == 1  # the second call waits for the first
    finally:
        release.set()
        for thread in threads:
            thread.join(30)
    assert [r.status_code for r in replies] == [200, 200] and len(running) == 2


def raw_call(url: str, modern: bool) -> socket.socket:
    """A `tools/call` of get_trend on its own connection. The caller closes it to go away."""
    params: dict = {"name": "get_trend", "arguments": {}}
    head = ""
    if modern:
        params["_meta"] = {
            "io.modelcontextprotocol/protocolVersion": "2026-07-28",
            "io.modelcontextprotocol/clientInfo": {"name": "t", "version": "1"},
            "io.modelcontextprotocol/clientCapabilities": {},
        }
        head = "MCP-Protocol-Version: 2026-07-28\r\nMcp-Method: tools/call\r\nMcp-Name: get_trend\r\n"
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": params}).encode()
    address = urlsplit(url)
    assert address.hostname and address.port
    connection = socket.create_connection((address.hostname, address.port))
    connection.sendall(
        (
            f"POST /mcp HTTP/1.1\r\nHost: {address.netloc}\r\nAuthorization: Bearer {MCP_TOKEN}\r\n"
            f"Accept: application/json, text/event-stream\r\nContent-Type: application/json\r\n{head}"
            f"Content-Length: {len(body)}\r\n\r\n"
        ).encode()
        + body
    )
    return connection


@pytest.mark.parametrize("modern", [False, True])
def test_a_call_whose_client_is_gone_does_not_start(live_server, monkeypatch, caplog, modern):
    started, release = threading.Event(), threading.Event()
    running = []

    def slow(*args):
        running.append(1)
        started.set()
        assert release.wait(20)
        return []

    monkeypatch.setattr(server, "read_trend", slow)
    first = raw_call(live_server, modern)
    assert started.wait(10)
    with caplog.at_level(logging.INFO, logger=server.log.name):
        try:
            second = raw_call(live_server, modern)
            time.sleep(0.5)  # the second call reaches its wait
            second.close()
            time.sleep(0.5)
        finally:
            release.set()
        first.settimeout(10)
        assert first.recv(65536).startswith(b"HTTP/1.1 200")  # a call with a client gets its reply
        first.close()
        deadline = time.monotonic() + 10
        while "the client is gone" not in caplog.text and time.monotonic() < deadline:
            time.sleep(0.02)
    assert "tool get_trend not started: the client is gone" in caplog.text
    assert len(running) == 1


def test_the_day_before_a_clock_change_ends_at_the_right_instant(client, app):
    received(app, "2030-03-31T22:00:00.000Z")  # midnight in summer time
    app.state.mcp.clock = lambda: datetime(2030, 4, 2, tzinfo=UTC)
    assert ok(client, "get_day", date="2030-03-31")["reasons"] == []
    assert codes(ok(client, "get_day", date=str(date(2030, 3, 31) + timedelta(days=1)))["reasons"]) == [
        "day_not_complete"
    ]
