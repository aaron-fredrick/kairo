from fastapi import FastAPI


def add_tracing(app: FastAPI) -> None:
    """Export traces; the standard OTEL_EXPORTER_OTLP_* variables say where to."""
    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        from opentelemetry.sdk.resources import SERVICE_NAME, Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
    except ImportError as error:
        raise RuntimeError("OTEL_ENABLED needs the extra: uv sync --extra otel") from error

    provider = TracerProvider(resource=Resource.create({SERVICE_NAME: "kairo-core"}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(provider)
    FastAPIInstrumentor.instrument_app(app, excluded_urls="/health,/metrics,/ws")
