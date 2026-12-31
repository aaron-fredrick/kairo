"""Traces and metrics, following OpenTelemetry.

They are sent only if the standard variables OTEL_EXPORTER_OTLP_ENDPOINT, or its _TRACES_ and
_METRICS_ variants, say where to. Trace IDs exist either way, because the logs contain them.
"""

import os
import uuid
from functools import cache
from typing import Any

from opentelemetry import metrics, propagate, trace
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from sqlalchemy import Engine, event

from kairo_core import VERSION

_FLUSH_MILLISECONDS = 3000
_INSTANCE_ID = str(uuid.uuid4())

_tracer = trace.get_tracer("kairo_core.database")


@cache
def build_resource(service: str) -> Resource:
    """What tells this process from all others."""
    return Resource.create(
        {
            "service.name": os.environ.get("OTEL_SERVICE_NAME") or service,
            "service.version": VERSION,
            "service.instance.id": _INSTANCE_ID,
        }
    )


def start_telemetry(service: str) -> None:
    resource = build_resource(service)
    # A process can set each of these only once.
    if not isinstance(trace.get_tracer_provider(), TracerProvider):
        tracer_provider = TracerProvider(resource=resource)
        if _is_sent("TRACES"):
            tracer_provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
        trace.set_tracer_provider(tracer_provider)
    if not isinstance(metrics.get_meter_provider(), MeterProvider) and _is_sent("METRICS"):
        reader = PeriodicExportingMetricReader(OTLPMetricExporter())
        metrics.set_meter_provider(MeterProvider(resource=resource, metric_readers=[reader]))


def flush_telemetry() -> None:
    """Send what is waiting, before the process ends."""
    for provider in (trace.get_tracer_provider(), metrics.get_meter_provider()):
        if isinstance(provider, TracerProvider | MeterProvider):
            provider.force_flush(_FLUSH_MILLISECONDS)


def _is_sent(signal: str) -> bool:
    names = ("OTEL_EXPORTER_OTLP_ENDPOINT", f"OTEL_EXPORTER_OTLP_{signal}_ENDPOINT")
    return any(os.environ.get(name) for name in names)


def trace_headers() -> dict[str, str]:
    """What another service needs to continue the current trace."""
    headers: dict[str, str] = {}
    propagate.inject(headers)
    return headers


def trace_queries(engine: Engine) -> None:
    """Add a span for each query of a request. Values are never part of it, only the statement."""
    system = {"sqlite": "sqlite", "postgresql": "postgresql"}[engine.dialect.name]

    def start(_connection, _cursor, statement: str, _values, context: Any, _many) -> None:
        # Regular checks belong to no trace, and would each start one of their own.
        if not trace.get_current_span().is_recording():
            return
        operation = statement.split(maxsplit=1)[0].upper()
        context.kairo_span = _tracer.start_span(
            operation,
            kind=trace.SpanKind.CLIENT,
            attributes={
                "db.system.name": system,
                "db.operation.name": operation,
                "db.query.text": statement,
            },
        )

    def finish(_connection, _cursor, _statement, _values, context: Any, _many) -> None:
        if span := getattr(context, "kairo_span", None):
            span.end()

    def fail(problem: Any) -> None:
        if span := getattr(problem.execution_context, "kairo_span", None):
            # Not the message: it can repeat values from the query.
            span.set_attribute("error.type", type(problem.original_exception).__name__)
            span.set_status(trace.StatusCode.ERROR)
            span.end()

    event.listen(engine, "before_cursor_execute", start)
    event.listen(engine, "after_cursor_execute", finish)
    event.listen(engine, "handle_error", fail)
