# Telemetry

How Kairo's own services say what they are doing. All follow [OpenTelemetry](https://opentelemetry.io), so
any tool that understands it can be used. The same rules apply to every service, also to new ones.

## One trace for one action

Every request and every message gets a **trace ID**. Each service passes it on, so one ID finds
everything that belongs to one action:

| Step | Service | Span | Passes the trace on by |
| --- | --- | --- | --- |
| Someone sends a picture | gateway | `send_message` | The `traceparent` header |
| It is checked and saved | core | `POST /internal/messages`, and one span per database query | A field of the job in Redis |
| Its previews are made | worker | `make previews` | The `traceparent` header |
| Everyone is told | core | `POST /internal/previews/{attachment_id}/ready` | |

The ID uses the [W3C format](https://www.w3.org/TR/trace-context/). It also appears in:

- every log line written during the action
- the activity log in the administrators' dashboard
- the error message when something unexpected fails, so a person can report it

An open connection is not one long trace, because it stays open for hours. Each message sent through
it is a trace of its own. Live events that go to everyone carry no trace.

## Logs

One JSON object per line on standard error, with the fields of OpenTelemetry's
[log data model](https://opentelemetry.io/docs/specs/otel/logs/data-model/):

```json
{"timestamp": "2026-12-30T16:56:18.172877Z", "severity_text": "WARN", "severity_number": 13, "body": "login_failed", "trace_id": "5041f6dcd52d43bf45998249d4bacce9", "span_id": "47b032cc1ec880a3", "trace_flags": "01", "resource": {"service.name": "kairo-core", "service.version": "0.1.0", "service.instance.id": "a2338fae-3ff3-4e11-a0a2-5c3a5747e205"}, "scope": {"name": "kairo_core.modules.auth.service"}, "attributes": {}}
```

`resource` tells which copy of which service wrote it, `attributes` has the details. In a terminal the
services write readable lines instead; `LOG_JSON=true` or `false` decides it. `LOG_LEVEL` sets how
much is written.

The services do not store or send logs. Docker keeps them, and a collector of your choice can read
them. To find everything about one trace ID:

```shell
docker compose -f deploy/standard/compose.yaml logs --no-log-prefix | grep <trace ID>
```

## Metrics

| Name | Service | Measures |
| --- | --- | --- |
| `http.server.request.duration` | core | Requests by method, route and status |
| `http.client.request.duration` | gateway | What it asks core, by route and status |
| `kairo.connections.active` | gateway, or core without one | Open live connections |
| `kairo.messages.sent` | core | Messages saved in channels |
| `kairo.previews.duration` | worker, or core without one | Making the previews of one file |

Failures have an `error.type`. Prometheus writes the names with underscores and the unit, such as
`http_server_request_duration_seconds`.

## Where they go

Traces and metrics are sent by OTLP over HTTP, and only if the standard variables say where to:

| Variable | Meaning |
| --- | --- |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | Where to send both, such as `http://collector:4318` |
| `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`, `OTEL_EXPORTER_OTLP_METRICS_ENDPOINT` | A full address for each, instead |
| `OTEL_EXPORTER_OTLP_HEADERS` | Such as a key that the receiver asks for |
| `OTEL_SERVICE_NAME` | Instead of `kairo-core`, `kairo-worker` or `kairo-gateway` |

The other OTLP variables of OpenTelemetry work too. The
[monitoring setup](../../deploy/README.md#monitoring) sets them, and adds Jaeger, Prometheus and Grafana.

## What must never be in it

- What people write, search for or name their files
- Names, passwords, tokens, invite codes and visitors' addresses
- Whole addresses of requests. The route's pattern is recorded, `/api/rooms/{room_id}/messages`, which
  also keeps the number of time series small.
- Values of database queries. Only the statement is recorded, with placeholders.

People are named by their number where a log needs it. Tests check these rules.

The **activity log** in the dashboard is something else: it is for administrators, names people, and is
kept in the database for `AUDIT_DAYS`, 90 by default. It has no messages and no addresses either.

## In a new service

1. Name it `kairo-<name>`, and set `service.version` and `service.instance.id`.
2. Take the trace from `traceparent`, and pass it on with every request and job.
3. Write logs as above.
4. Use the names of the [semantic conventions](https://opentelemetry.io/docs/specs/semconv/), and
   `kairo.` for what they do not cover.
5. Add it to [test_telemetry.py](../../dev/tests/integration/test_telemetry.py).
