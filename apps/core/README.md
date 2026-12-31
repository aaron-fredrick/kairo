# Kairo core

Accounts, roles, channels, messages, files and live connections: the server that everything else talks to.
See [Architecture](../../docs/architecture/README.md) for its place in Kairo and the rules between
its modules.

## Run it

You need [uv](https://docs.astral.sh/uv/). In this folder:

```shell
uv run python -m kairo_core init   # once: writes .env with new secrets
uv run python -m kairo_core
```

Core now runs on <http://127.0.0.1:8000>, with a SQLite database and uploads in `data/`. The API is
described at `/docs`. All settings are in [.env.example](.env.example).

To use the web app, start it as well (`npm ci && npm run dev` in [apps/web](../web)), or build it
and set `WEB_DIR=../web/dist`.

PDF previews need Poppler's `pdftoppm` on the PATH. Without it, PDFs get a plain tile.

## Behind a reverse proxy

If the proxy runs on another computer or in another container, set `TRUSTED_PROXIES` to its address
or network. Core limits sign-in attempts per address, and would otherwise count all visitors as one.

## With separate workers

Core makes previews itself unless `EXTERNAL_WORKER=true`. Then start any number of workers with
`python -m kairo_core worker`. They need `CORE_URL`, the same `REDIS_URL` and `INTERNAL_SECRET` as
core, and the same files: a shared `DATA_DIR` or the same S3 settings. If one stops in the middle of
a job, another finishes it.

Core marks its storage with an ID. A worker, or core itself, that finds other files than expected
does not start. After moving the files without the marker, run `python -m kairo_core accept-storage`.

## With the gateway

Core holds live connections itself unless you add the [gateway](../gateway/README.md). Then set the
same `REDIS_URL` and `INTERNAL_SECRET` for both, and `REALTIME_URL` if browsers reach the gateway at
an address of its own. [dev/run.py](../../dev/README.md) does all of this on your computer.

## Test it

```shell
uv run pytest
uv run ruff check . && uv run ruff format --check .
uv run pyright
```

The tests use SQLite. To run them on PostgreSQL, set `KAIRO_TEST_POSTGRES_URL` to a server where
they may create databases, such as `postgresql://postgres:password@localhost/postgres`. `KAIRO_TEST_REDIS_URL` does the same
for Redis; the database it names is emptied.

## Change the database

1. Change the module's `models.py`.
2. `uv run alembic revision --autogenerate -m "what changes"`, then read and correct the result.
3. Run the tests. One of them fails while models and migrations differ.

A single server updates its database when it starts. In a cluster, run
`python -m kairo_core migrate` once before starting the new version.

## Logs, traces and metrics

Core writes a line for what matters and follows each request with a trace ID.
[Telemetry](../../docs/architecture/telemetry.md) describes the format, what is measured, how to send it
somewhere, and what must never be in it.

## Health

`/health/live` answers while the process runs. `/health/ready` also checks the database, storage
and Redis, and answers 503 if one fails; use it for load balancers.
