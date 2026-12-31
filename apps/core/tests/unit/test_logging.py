import json
import logging

import pytest
import structlog
from opentelemetry import trace

from kairo_core.observability.logging import configure_logging
from kairo_core.observability.telemetry import start_telemetry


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
