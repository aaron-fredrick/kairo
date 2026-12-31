# Running and testing the services together

These scripts start core, the gateway, a worker and Redis as separate programs on your computer. You need
[uv](https://docs.astral.sh/uv/), [Rust](https://rustup.rs/) and, for the web app, Node.js 22. Docker
is not needed. Run every command from the repository's root.

## Run Kairo

```shell
uv run --project apps/core python dev/run.py
```

This opens core with the web app on <http://127.0.0.1:8000> and the gateway on port 8100. Build the
web app first, with `npm ci` and `npm run build` in `apps/web`. Data, logs and the generated admin
password are in `dev/data`; delete that folder to start over.

It uses SQLite and `redis_stand_in.py`, a small imitation of Redis that is only good for
development. To use real ones, set `KAIRO_DEV_DATABASE_URL` and `KAIRO_DEV_REDIS_URL`.

## Test

```shell
uv run --project apps/core pytest dev/tests
```

| Test | Checks |
| --- | --- |
| `test_protocol.py` | Core and the gateway both follow the [event protocol](../docs/architecture/protocol.md) |
| `test_failover.py` | Six people chat while a copy of the gateway, core or Redis is stopped or killed. Everyone must end up with every message exactly once. |
| `test_workers.py` | Someone shares pictures while a worker is stopped or killed. Every picture must get its previews. |
| `test_telemetry.py` | One message is one trace through the gateway, core and the worker, in the [format](../docs/architecture/telemetry.md) all services share. A worker with the wrong folder refuses to work. |

Tests with two copies of core need PostgreSQL and are skipped without it. Set
`KAIRO_TEST_POSTGRES_URL` to a server where databases may be created, and `KAIRO_TEST_REDIS_URL` to
test with a real Redis.

## Check a server

```shell
uv run --project apps/core python dev/check_setup.py http://localhost
```

This signs in to a running server, chats and shares a picture, as a visitor would. It leaves two
guests and a message behind.

## Measure

```shell
uv run --project apps/core python dev/load.py --people 200 --rate 10
```

With 200 people in one room, two gateways and 10 messages per second, a Windows 11 PC delivered all
20 000 events in December 2026, half of them within 37 ms and 99% within 128 ms. Each gateway used
27 MB of memory. The simulated people ran on the same computer.
