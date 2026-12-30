# Contributing to Kairo

First off, thank you for considering contributing to Kairo! It's people like you that make Kairo such a great tool.

## Code of Conduct

By participating in this project, you are expected to uphold our Code of Conduct. Please be respectful and considerate of others.

## How Can I Contribute?

### Reporting Bugs

This section guides you through submitting a bug report for Kairo. Following these guidelines helps maintainers and the community understand your report, reproduce the behavior, and find related reports.

* Use the Bug Report issue template.
* Explain the problem and include additional details to help maintainers reproduce the problem.
* Include screenshots and animated GIFs in your pull request whenever possible.

### Suggesting Enhancements

This section guides you through submitting an enhancement suggestion for Kairo, including completely new features and minor improvements to existing functionality.

* Use the Feature Request issue template.
* Provide a clear and descriptive title for the issue.
* Provide a step-by-step description of the suggested enhancement.

### Pull Requests

* Start a branch from `dev`, named after its purpose, such as `feat/voice` or `fix/upload-limit`.
* Open the pull request into `dev`. Do not include issue numbers in the title.
* Say what changes, how you tested it, and what you could not test.
* Include screenshots when the interface changes.
* Update the documentation in the same pull request.

## Branches

| Branch | Holds | Changes through |
| --- | --- | --- |
| `main` | What is released. Every merge publishes the `latest` images. | A pull request from `dev`, as a merge commit |
| `dev` | The next release | A pull request that is up to date with `dev` |
| `feat/…`, `fix/…`, `docs/…`, `ci/…` | One piece of work | Anything; deleted after merging |

`main` and `dev` cannot be deleted, force-pushed or pushed to directly. A pull request needs
**CI passed** and **Security passed**, and no open review comments. The repository's owner can merge
without them in an emergency. The rules are in [.github/rulesets](.github/rulesets); GitHub does not
read these files, so import them again after changing them.

## Checks

| Workflow | Checks |
| --- | --- |
| [Core](.github/workflows/service-core.yml) | Lint, types, tests on SQLite and PostgreSQL, image |
| [Gateway](.github/workflows/service-gateway.yml) | Lint, Clippy, tests, image |
| [Web](.github/workflows/service-web.yml) | Lint, types, tests, build |
| [Integration](.github/workflows/integration.yml) | Event protocol, failover, workers, and every setup in [deploy](deploy/README.md) |
| [Security](.github/workflows/security.yml) | Code scan, vulnerable dependencies, leaked secrets; also every Monday |
| [Release](.github/workflows/release.yml) | All of CI, then publishes the images; only on `main` and version tags |

[CI](.github/workflows/ci.yml) runs the first four. To run the same checks before pushing:

```shell
cd apps/core && uv run ruff check . ../../dev && uv run pyright && uv run pytest
cd apps/gateway && cargo clippy --all-targets -- -D warnings && cargo test
cd apps/web && npm run lint && npm run check && npm test
```

## Styleguides

### Git Commit Messages

* Use the present tense ("Add feature" not "Added feature").
* Use the imperative mood ("Move cursor to..." not "Moves cursor to...").
* Limit the first line to 72 characters or less.
* Reference issues and pull requests liberally after the first line.

### Coding Guidelines

#### Backend (Python / FastAPI)
- We follow PEP 8 standards.
- Use type hints (`typing` module).
- Ensure all models inherit from the common SQLAlchemy `Base`.
- Add docstrings to functions and classes.

#### Frontend (Svelte / JavaScript)
- Use functional programming patterns where possible.
- Organize components cleanly.
- Keep CSS modular (component-scoped).
