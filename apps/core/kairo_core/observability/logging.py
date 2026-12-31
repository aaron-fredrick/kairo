"""Logs: readable lines in a terminal, otherwise one JSON object per line.

The JSON has the fields of OpenTelemetry's log data model. The gateway writes the same ones;
docs/architecture/telemetry.md describes them.
"""

import json
import logging
import re
import sys

import structlog
from opentelemetry import trace
from structlog.typing import EventDict, WrappedLogger

from kairo_core.observability.telemetry import build_resource

_TOKEN_IN_URL = re.compile(r"(token=)[^&\s\"]+")
_SEVERITIES = {
    "debug": ("DEBUG", 5),
    "info": ("INFO", 9),
    "warning": ("WARN", 13),
    "error": ("ERROR", 17),
    "critical": ("FATAL", 21),
}


def _hide_tokens(_logger: WrappedLogger, _method: str, event_dict: EventDict) -> EventDict:
    """Browsers can only send a WebSocket's token in its address, which the server logs."""
    event_dict["event"] = _TOKEN_IN_URL.sub(r"\1[hidden]", str(event_dict.get("event", "")))
    return event_dict


def _add_trace(_logger: WrappedLogger, _method: str, event_dict: EventDict) -> EventDict:
    context = trace.get_current_span().get_span_context()
    if context.is_valid:
        event_dict["trace_id"] = trace.format_trace_id(context.trace_id)
        event_dict["span_id"] = trace.format_span_id(context.span_id)
        event_dict["trace_flags"] = f"{context.trace_flags:02x}"
    return event_dict


class _RecordRenderer:
    def __init__(self, service: str) -> None:
        attributes = build_resource(service).attributes
        names = ("service.name", "service.version", "service.instance.id")
        self._resource = {name: attributes[name] for name in names}

    def __call__(self, _logger: WrappedLogger, _method: str, event_dict: EventDict) -> str:
        text, number = _SEVERITIES.get(event_dict.pop("level", ""), ("INFO", 9))
        record = {
            "timestamp": event_dict.pop("timestamp"),
            "severity_text": text,
            "severity_number": number,
            "body": event_dict.pop("event"),
        }
        for name in ("trace_id", "span_id", "trace_flags"):
            if name in event_dict:
                record[name] = event_dict.pop(name)
        record["resource"] = self._resource
        record["scope"] = {"name": event_dict.pop("logger", "")}
        if exception := event_dict.pop("exception", None):
            event_dict["exception.stacktrace"] = exception
        record["attributes"] = event_dict
        return json.dumps(record, default=str, ensure_ascii=False)


def configure_logging(level: str, as_json: bool | None, service: str) -> None:
    """Send Kairo's and the libraries' logs through one format.

    `as_json=None` chooses JSON unless a person is watching in a terminal.
    """
    if as_json is None:
        as_json = not sys.stderr.isatty()
    shared = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        _add_trace,
    ]
    structlog.configure(
        processors=[*shared, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    renderers = (
        [structlog.processors.format_exc_info, _RecordRenderer(service)]
        if as_json
        else [structlog.dev.ConsoleRenderer(colors=sys.stderr.isatty())]
    )
    handler = logging.StreamHandler()
    handler.setFormatter(
        structlog.stdlib.ProcessorFormatter(
            foreign_pre_chain=shared,
            processors=[
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                _hide_tokens,
                *renderers,
            ],
        )
    )
    logging.basicConfig(handlers=[handler], level=level.upper(), force=True)

    for name in ("uvicorn", "uvicorn.error"):
        logging.getLogger(name).handlers.clear()
        logging.getLogger(name).propagate = True
    # Traces and metrics cover this, and a line per request would bury what matters.
    logging.getLogger("uvicorn.access").disabled = True
    logging.getLogger("httpx").setLevel(logging.WARNING)
