import json
import logging

import pytest
import structlog
from fastapi.testclient import TestClient
from opentelemetry import trace
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from kairo_core.observability.logging import configure_logging
from kairo_core.observability.telemetry import start_telemetry

TRACE_ID = "0af7651916cd43dd8448eb211c80319c"
TRACEPARENT = {"traceparent": f"00-{TRACE_ID}-b7ad6b7169203331-01"}


@pytest.fixture
def spans() -> InMemorySpanExporter:
    start_telemetry("test")
    exporter = InMemorySpanExporter()
    trace.get_tracer_provider().add_span_processor(SimpleSpanProcessor(exporter))
    return exporter


def _find(spans: InMemorySpanExporter, trace_id: str) -> list:
    return [
        span
        for span in spans.get_finished_spans()
        if trace.format_trace_id(span.context.trace_id) == trace_id
    ]


def test_a_request_continues_the_callers_trace(client, spans):
    assert client.post("/auth/join", json={}, headers=TRACEPARENT).is_success
    server, *queries = reversed(_find(spans, TRACE_ID))
    assert server.name == "POST /auth/join"
    assert server.kind is trace.SpanKind.SERVER
    assert server.attributes["http.route"] == "/auth/join"
    assert server.attributes["http.response.status_code"] == 200
    assert "INSERT" in {query.name for query in queries}
    assert {query.parent.span_id for query in queries} == {server.context.span_id}


def test_telemetry_contains_nothing_personal(client, guest, spans):
    guest.send(1, "a hidden thought")
    guest.get("/api/search", params={"q": "hidden"})
    guest.get("/api/rooms/777/messages")
    client.post("/auth/login", json={"username": "admin", "password": "wrong-password"})
    recorded = "\n".join(span.to_json() for span in spans.get_finished_spans())
    assert "/api/rooms/{room_id}/messages" in recorded
    for secret in ("hidden", "/rooms/777", guest.username, guest.token, "wrong-password"):
        assert secret not in recorded


def test_made_up_methods_share_one_name(client, spans):
    client.request("BREW", "/api/server", headers=TRACEPARENT)
    (server,) = _find(spans, TRACE_ID)
    assert server.attributes["http.request.method"] == "_OTHER"


def test_health_checks_are_not_traced(client, spans):
    client.get("/health/live", headers=TRACEPARENT)
    client.get("/health/ready", headers=TRACEPARENT)
    assert _find(spans, TRACE_ID) == []


def test_an_unexpected_error_names_its_trace(client, monkeypatch, capsys):
    async def fail(*_args) -> None:
        raise RuntimeError("details for the operator only")

    configure_logging("INFO", True, "kairo-core")
    monkeypatch.setattr("kairo_core.modules.guild.service.GuildService.get_settings", fail)
    quiet = TestClient(client.app, raise_server_exceptions=False)
    response = quiet.get("/api/server", headers=TRACEPARENT)
    assert response.status_code == 500
    assert TRACE_ID in response.json()["detail"]
    assert "operator" not in response.text

    records = [json.loads(line) for line in capsys.readouterr().err.splitlines()]
    (failure,) = [record for record in records if record["severity_text"] == "ERROR"]
    assert failure["trace_id"] == TRACE_ID
    assert "details for the operator only" in failure["attributes"]["exception.stacktrace"]


def test_a_log_line_is_a_record(capsys):
    configure_logging("INFO", True, "kairo-worker")
    start_telemetry("test")
    with trace.get_tracer("test").start_as_current_span("work"):
        structlog.get_logger("kairo_core.example").warning("said\ntwice", attempts=3)
    (line,) = capsys.readouterr().err.splitlines()
    record = json.loads(line)
    assert record["body"] == "said\ntwice"
    assert (record["severity_text"], record["severity_number"]) == ("WARN", 13)
    assert record["scope"] == {"name": "kairo_core.example"}
    assert record["attributes"] == {"attempts": 3}
    assert record["resource"]["service.name"] == "kairo-worker"
    assert len(record["trace_id"]) == 32
    assert len(record["span_id"]) == 16


@pytest.mark.parametrize("as_json", [True, False])
def test_logs_do_not_contain_tokens(capsys, as_json):
    configure_logging("INFO", as_json, "test")
    logging.getLogger("uvicorn.error").info('"WebSocket %s" [accepted]', "/ws?token=se.cr.et")
    logged = capsys.readouterr().err
    assert "/ws?token=[hidden]" in logged
    assert "se.cr.et" not in logged


def test_logs_are_json_unless_someone_watches(capsys):
    configure_logging("INFO", None, "test")
    logging.getLogger("kairo").info("hello")
    assert json.loads(capsys.readouterr().err)["body"] == "hello"
