# Kairo gateway

Holds the live connections, delivers events and keeps track of who is online. It saves nothing and
decides nothing: it asks [core](../core/README.md). What it speaks is described in the
[event protocol](../../docs/architecture/protocol.md).

A server for a few friends does not need it, because core can do the same by itself. Use it to
grow: any number of copies can run side by side, and stopping one only makes its clients reconnect.

## Run it

It needs a running core and the same Redis. The quickest way to get everything is
[dev/run.py](../../dev/README.md).

```shell
cargo run
```

Settings are environment variables, or files with the lowercase name in `/run/secrets`:

| Setting | Meaning |
| --- | --- |
| `CORE_URL` | Required. Where the gateway reaches core, such as `http://core:8000` |
| `REDIS_URL` | Required. The same Redis as core |
| `INTERNAL_SECRET` | Required. The same as core's, at least 32 characters |
| `HOST`, `PORT` | Where to listen; `127.0.0.1` and `8100` by default |
| `ACCESS_RECHECK_SECONDS` | How often open connections are checked again; 30 by default, at most 45 |
| `LOG_LEVEL` | `info` by default |
| `LOG_JSON` | By default, readable lines in a terminal and JSON everywhere else |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | Where to send traces and metrics; nowhere by default. See [Telemetry](../../docs/architecture/telemetry.md) |

Browsers find the gateway in one of two ways:

- **Same address as core (recommended):** a reverse proxy sends `/ws` to the gateway and everything
  else to core.
- **Its own address:** set `REALTIME_URL` in core, such as `ws://192.168.1.20:8100`.

Keep core's `/internal` paths away from the internet in your proxy. They need the secret, but
nobody outside has any use for them.

`/health/live` says whether the process runs, `/health/ready` whether it can serve connections.

## Work on it

```shell
cargo fmt --check
cargo clippy --all-targets -- -D warnings
cargo test
```

`cargo test` leaves out the component tests in `tests`, which need a Redis.
[Testing](../../docs/testing.md) says how to run them, and how the gateway is tested with core.
