//! Logs, traces and metrics, following OpenTelemetry.
//!
//! Traces and metrics are sent only if the standard variables `OTEL_EXPORTER_OTLP_ENDPOINT`, or
//! its `_TRACES_` and `_METRICS_` variants, say where to. Trace IDs exist either way, because the
//! logs contain them. Core does the same; docs/architecture/telemetry.md describes it.

use std::{collections::HashMap, env, fmt, io::IsTerminal, sync::LazyLock, time::Duration};

use anyhow::{Context as _, Result};
use axum::http::HeaderMap;
use opentelemetry::{
    Context, KeyValue, global,
    metrics::{Histogram, UpDownCounter},
    trace::{TraceContextExt, TracerProvider},
};
use opentelemetry_otlp::{MetricExporter, SpanExporter};
use opentelemetry_sdk::{
    Resource, metrics::SdkMeterProvider, propagation::TraceContextPropagator,
    trace::SdkTracerProvider,
};
use serde_json::{Map, Value, json};
use tracing::{
    Dispatch, Event, Level, Span, Subscriber, dispatcher,
    field::{Field, Visit},
};
use tracing_opentelemetry::{OpenTelemetrySpanExt, get_otel_context};
use tracing_subscriber::{
    EnvFilter, Layer,
    filter::Targets,
    fmt::{
        FmtContext, FormatEvent, FormatFields,
        format::Writer,
        time::{FormatTime, SystemTime},
    },
    layer::SubscriberExt,
    registry::LookupSpan,
    util::SubscriberInitExt,
};
use uuid::Uuid;

use crate::config::Config;

const NAME: &str = "kairo-gateway";
const TRACE_HEADERS: [&str; 2] = ["traceparent", "tracestate"];
/// The ones OpenTelemetry recommends for the duration of requests, in seconds.
const DURATION_BUCKETS: [f64; 14] = [
    0.005, 0.01, 0.025, 0.05, 0.075, 0.1, 0.25, 0.5, 0.75, 1.0, 2.5, 5.0, 7.5, 10.0,
];

// Used only after `Telemetry::start`: before it, they would measure nothing for good.
static CONNECTIONS: LazyLock<UpDownCounter<i64>> = LazyLock::new(|| {
    global::meter("kairo_gateway")
        .i64_up_down_counter("kairo.connections.active")
        .with_unit("{connection}")
        .with_description("Open live connections.")
        .build()
});
static CORE_REQUESTS: LazyLock<Histogram<f64>> = LazyLock::new(|| {
    global::meter("kairo_gateway")
        .f64_histogram("http.client.request.duration")
        .with_unit("s")
        .with_description("Duration of HTTP client requests.")
        .with_boundaries(DURATION_BUCKETS.to_vec())
        .build()
});

/// What sends traces and metrics. Stop it before the process ends, or the last ones are lost.
pub struct Telemetry {
    tracer: SdkTracerProvider,
    meter: Option<SdkMeterProvider>,
}

impl Telemetry {
    pub fn start(config: &Config) -> Result<Self> {
        let service = Service::identify();
        let resource = Resource::builder()
            .with_attributes(service.attributes())
            .build();

        let mut tracer = SdkTracerProvider::builder().with_resource(resource.clone());
        if is_sent("TRACES") {
            tracer = tracer.with_batch_exporter(SpanExporter::builder().with_http().build()?);
        }
        let tracer = tracer.build();
        let meter = if is_sent("METRICS") {
            let exporter = MetricExporter::builder().with_http().build()?;
            let provider = SdkMeterProvider::builder()
                .with_resource(resource)
                .with_periodic_exporter(exporter)
                .build();
            global::set_meter_provider(provider.clone());
            Some(provider)
        } else {
            None
        };
        global::set_text_map_propagator(TraceContextPropagator::new());

        let filter =
            EnvFilter::try_new(&config.log_level).context("LOG_LEVEL has an invalid value")?;
        let logs = tracing_subscriber::fmt::layer().with_writer(std::io::stderr);
        let as_json = config
            .log_json
            .unwrap_or_else(|| !std::io::stderr().is_terminal());
        let logs = if as_json {
            logs.event_format(JsonLines { service }).boxed()
        } else {
            logs.boxed()
        };
        // Its own filter: traces must not end where LOG_LEVEL hides details.
        let traces = tracing_opentelemetry::layer()
            .with_tracer(tracer.tracer("kairo_gateway"))
            .with_filter(Targets::new().with_target("kairo_gateway", Level::INFO));
        tracing_subscriber::registry()
            .with(traces)
            .with(logs.with_filter(filter))
            .init();
        Ok(Self { tracer, meter })
    }

    /// Send what is waiting. Blocks for a few seconds at most.
    pub fn stop(&self) {
        let patience = Duration::from_secs(3);
        let traces = self.tracer.shutdown_with_timeout(patience);
        let metrics = self
            .meter
            .as_ref()
            .map_or(Ok(()), |meter| meter.shutdown_with_timeout(patience));
        if let Err(error) = traces.and(metrics) {
            tracing::warn!(%error, "could not send the last traces and metrics");
        }
    }
}

fn is_sent(signal: &str) -> bool {
    [
        "OTEL_EXPORTER_OTLP_ENDPOINT".to_owned(),
        format!("OTEL_EXPORTER_OTLP_{signal}_ENDPOINT"),
    ]
    .iter()
    .any(|name| env::var(name).is_ok_and(|value| !value.is_empty()))
}

/// Counts a connection for as long as it is kept.
pub struct CountedConnection(());

impl CountedConnection {
    pub fn start() -> Self {
        CONNECTIONS.add(1, &[]);
        Self(())
    }
}

impl Drop for CountedConnection {
    fn drop(&mut self) {
        CONNECTIONS.add(-1, &[]);
    }
}

pub fn record_core_request(action: &str, status: Option<u16>, duration: Duration) {
    let mut attributes = vec![
        KeyValue::new("http.request.method", "POST"),
        KeyValue::new("url.template", format!("/internal/{action}")),
    ];
    match status {
        Some(status) => {
            attributes.push(KeyValue::new(
                "http.response.status_code",
                i64::from(status),
            ));
        }
        None => attributes.push(KeyValue::new("error.type", "unavailable")),
    }
    CORE_REQUESTS.record(duration.as_secs_f64(), &attributes);
}

/// Make the span part of the trace that the request belongs to, if it names one.
pub fn continue_trace(span: &Span, headers: &HeaderMap) {
    let carrier: HashMap<String, String> = TRACE_HEADERS
        .iter()
        .filter_map(|name| {
            let value = headers.get(*name)?.to_str().ok()?;
            Some(((*name).to_owned(), value.to_owned()))
        })
        .collect();
    let parent = global::get_text_map_propagator(|propagator| propagator.extract(&carrier));
    if parent.span().span_context().is_valid() {
        // Fails only where nothing records traces, and then there is nothing to continue.
        let _ = span.set_parent(parent);
    }
}

/// What core needs to continue the span's trace.
pub fn trace_headers(span: &Span) -> HashMap<String, String> {
    let mut carrier = HashMap::new();
    global::get_text_map_propagator(|propagator| {
        propagator.inject_context(&span.context(), &mut carrier);
    });
    carrier
}

/// What tells this process from all others.
struct Service {
    name: String,
    instance: String,
}

impl Service {
    fn identify() -> Self {
        Self {
            name: env::var("OTEL_SERVICE_NAME")
                .ok()
                .filter(|name| !name.is_empty())
                .unwrap_or_else(|| NAME.to_owned()),
            instance: Uuid::new_v4().to_string(),
        }
    }

    fn attributes(&self) -> [KeyValue; 3] {
        [
            KeyValue::new("service.name", self.name.clone()),
            KeyValue::new("service.version", env!("CARGO_PKG_VERSION")),
            KeyValue::new("service.instance.id", self.instance.clone()),
        ]
    }
}

/// One JSON object per line, with the fields of OpenTelemetry's log data model.
struct JsonLines {
    service: Service,
}

impl<S, N> FormatEvent<S, N> for JsonLines
where
    S: Subscriber + for<'a> LookupSpan<'a>,
    N: for<'a> FormatFields<'a> + 'static,
{
    fn format_event(
        &self,
        _context: &FmtContext<'_, S, N>,
        mut writer: Writer<'_>,
        event: &Event<'_>,
    ) -> fmt::Result {
        let mut timestamp = String::new();
        SystemTime.format_time(&mut Writer::new(&mut timestamp))?;
        let (severity, number) = match *event.metadata().level() {
            Level::TRACE => ("TRACE", 1),
            Level::DEBUG => ("DEBUG", 5),
            Level::INFO => ("INFO", 9),
            Level::WARN => ("WARN", 13),
            Level::ERROR => ("ERROR", 17),
        };
        let mut fields = Fields::default();
        event.record(&mut fields);

        let mut record = json!({
            "timestamp": timestamp,
            "severity_text": severity,
            "severity_number": number,
            "body": fields.body,
            "resource": {
                "service.name": self.service.name,
                "service.version": env!("CARGO_PKG_VERSION"),
                "service.instance.id": self.service.instance,
            },
            "scope": { "name": event.metadata().target() },
            "attributes": fields.attributes,
        });
        if let Some(context) = dispatcher::get_default(current_context) {
            let span = context.span().span_context().clone();
            if span.is_valid() {
                record["trace_id"] = json!(span.trace_id().to_string());
                record["span_id"] = json!(span.span_id().to_string());
                record["trace_flags"] = json!(format!("{:02x}", span.trace_flags().to_u8()));
            }
        }
        writeln!(writer, "{record}")
    }
}

/// Asks the registry, because the logs' own filter can hide the span from them.
fn current_context(dispatch: &Dispatch) -> Option<Context> {
    let span = dispatch.current_span();
    get_otel_context(span.id()?, dispatch)
}

#[derive(Default)]
struct Fields {
    body: String,
    attributes: Map<String, Value>,
}

impl Fields {
    fn add(&mut self, field: &Field, value: Value) {
        self.attributes.insert(field.name().to_owned(), value);
    }
}

impl Visit for Fields {
    fn record_debug(&mut self, field: &Field, value: &dyn fmt::Debug) {
        if field.name() == "message" {
            self.body = format!("{value:?}");
        } else {
            self.add(field, format!("{value:?}").into());
        }
    }

    fn record_str(&mut self, field: &Field, value: &str) {
        if field.name() == "message" {
            value.clone_into(&mut self.body);
        } else {
            self.add(field, value.into());
        }
    }

    fn record_i64(&mut self, field: &Field, value: i64) {
        self.add(field, value.into());
    }

    fn record_u64(&mut self, field: &Field, value: u64) {
        self.add(field, value.into());
    }

    fn record_f64(&mut self, field: &Field, value: f64) {
        self.add(field, value.into());
    }

    fn record_bool(&mut self, field: &Field, value: bool) {
        self.add(field, value.into());
    }
}

#[cfg(test)]
mod tests {
    use std::{
        io::{self, Write},
        sync::{Arc, Mutex},
    };

    use super::*;

    #[derive(Clone, Default)]
    struct Buffer(Arc<Mutex<Vec<u8>>>);

    impl Write for Buffer {
        fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
            self.0.lock().expect("not poisoned").write(bytes)
        }

        fn flush(&mut self) -> io::Result<()> {
            Ok(())
        }
    }

    /// The only test that may set up logging: a process can do it once.
    #[test]
    fn each_log_line_is_a_record_with_its_trace() {
        global::set_text_map_propagator(TraceContextPropagator::new());
        let tracer = SdkTracerProvider::builder().build();
        let buffer = Buffer::default();
        let writer = buffer.clone();
        let logs = tracing_subscriber::fmt::layer()
            .with_writer(move || writer.clone())
            .event_format(JsonLines {
                service: Service::identify(),
            })
            // Hides the span itself.
            .with_filter(EnvFilter::new("warn"));
        tracing_subscriber::registry()
            .with(tracing_opentelemetry::layer().with_tracer(tracer.tracer("test")))
            .with(logs)
            .init();

        let trace_id = "0af7651916cd43dd8448eb211c80319c";
        let mut headers = HeaderMap::new();
        let parent = format!("00-{trace_id}-b7ad6b7169203331-01");
        headers.insert("traceparent", parent.parse().expect("valid header"));
        let span = tracing::info_span!("request");
        continue_trace(&span, &headers);
        span.in_scope(|| tracing::warn!(attempts = 3, "said \"no\"\ntwice"));
        assert!(trace_headers(&span)["traceparent"].contains(trace_id));

        let written = buffer.0.lock().expect("not poisoned").clone();
        let text = String::from_utf8(written).expect("text");
        assert_eq!(text.lines().count(), 1, "{text}");
        let record: Value = serde_json::from_str(&text).expect("JSON");
        assert_eq!(record["trace_id"], trace_id);
        assert_eq!(record["severity_text"], "WARN");
        assert_eq!(record["body"], "said \"no\"\ntwice");
        assert_eq!(record["attributes"]["attempts"], 3);
        assert_eq!(record["resource"]["service.name"], NAME);
    }
}
