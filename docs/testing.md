# Testing

Tests are sorted by how much of Kairo has to run for them. The less that is, the faster a test is, and
the clearer it is what broke. So a problem gets its test at the lowest level that can show it.

## Levels

| Level | What runs | What it should find | Where |
| --- | --- | --- | --- |
| Unit | One function or class. No database, network or other service. | Wrong rules and calculations, odd input | `apps/core/tests/unit`, `#[cfg(test)]` in `apps/gateway/src`, `*.test.js` in `apps/web/src` |
| Component | One whole service, used the way others use it, with stand-ins for the other services | A service that breaks its own promises: access, errors, what is saved | `apps/core/tests/component`, `apps/gateway/tests`, `*.component.test.js` in `apps/web/src` |
| Integration | Services with a real PostgreSQL and Redis, and with each other | Services that misunderstand each other or their database | `apps/core/tests/component` again, `dev/tests/integration` |
| Smoke | Kairo installed from its images, once per setup in [deploy](../deploy/README.md), then backed up and restored | An installation that does not start or misses a part, and a backup that is not complete | `dev/check_setup.py` |
| End to end | Browsers using an installed Kairo | What people notice: a broken page, a missing preview, a barrier for keyboards or screen readers | `dev/tests/e2e` |

Failover belongs to integration, but takes longer: services are stopped and killed during a chat, and
no message may be lost or doubled.

## What runs when

| | Push to a branch | Pull request to `dev` | Pull request to `main`, and release |
| --- | --- | --- | --- |
| Lint and static analysis | yes | yes | yes |
| Unit and component | yes | yes | yes |
| Integration | | yes | yes, with failover |
| Images: build, scan for vulnerabilities | | yes | yes |
| Smoke | | Solo, Standard | Solo, Standard |
| Swarm: three servers, one is unplugged during a chat | | yes | yes |
| End to end | | Chromium | Chromium, Firefox, WebKit |
| [Security](../.github/workflows/security.yml) | | yes | yes, and every Monday |
| Workflow | [branch.yml](../.github/workflows/branch.yml) | [pull-request-dev.yml](../.github/workflows/pull-request-dev.yml) | [pull-request-main.yml](../.github/workflows/pull-request-main.yml), [release.yml](../.github/workflows/release.yml) |

- A pull request is tested as if it were already merged, so it repeats the quick checks: they can
  fail there even if they passed on the branch.
- The images are built once per run. Smoke and end-to-end tests use exactly those.
- **CI passed** is the one check the branch rules ask for, next to **Security passed**. It exists only
  in the pull request workflows. A push must never report it, or the quick checks alone would allow a
  merge.

Each workflow above lists its levels. How a level works is in a file named after it, such as
[integration.yml](../.github/workflows/integration.yml), and what is checked per service in
`service-core.yml`, `service-gateway.yml` and `service-web.yml`.

## Run them yourself

From `apps/core`:

```shell
uv run pytest tests/unit
uv run pytest tests/component -n auto --dist loadgroup
```

From `apps/gateway`. The component tests need a Redis whose address is in `KAIRO_TEST_REDIS_URL`:

```shell
cargo test --bins
cargo test --test component -- --ignored
```

From `apps/web`:

```shell
npm run test:unit
npm run test:component
```

From the repository's root. The browser tests start Kairo themselves, and need the web app to be
built and a browser to be installed once with
`uv run --project apps/core --group e2e playwright install chromium`:

```shell
uv run --project apps/core pytest dev/tests/integration
uv run --project apps/core --group e2e pytest dev/tests/e2e
```

- To use a real PostgreSQL and Redis, set `KAIRO_TEST_POSTGRES_URL` to a server where databases may be
  created, and `KAIRO_TEST_REDIS_URL` to a Redis database that may be emptied. Tests that cannot do
  without PostgreSQL are skipped otherwise.
- To run the browser tests against a server that is already running, set `KAIRO_URL` and
  `KAIRO_ADMIN_PASSWORD`. They leave guests, messages and an account behind, so use a new server.
