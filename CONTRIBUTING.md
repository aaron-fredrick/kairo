# Contributing to Kairo

Reports, ideas and changes are welcome. Please be kind to each other.

- **Something is broken:** open a [bug report](https://github.com/aaron-fredrick/kairo/issues/new/choose).
- **A security problem:** report it [privately](SECURITY.md).
- **An idea:** open a feature request before you build something large, so we can agree on it first.
  The [plan](docs/plan/README.md) shows what is coming.

## Start here

[Architecture](docs/architecture/README.md) explains the applications and the rules between them.
[dev](dev/README.md) starts everything on your computer. Each application's README says how to work
on it.

## Make a change

1. Start a branch from `dev`, named after its purpose, such as `feat/voice` or `fix/upload-limit`.
2. Make the change, with a test and the documentation it affects.
3. Run the [checks](#checks).
4. Open a pull request into `dev`. Say what changes, how you tested it, and what you could not test.
   Add screenshots when the interface changes.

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

Pushing to a branch runs the quick checks. A pull request adds the slower tests, and one into `main`
runs everything. [Testing](docs/testing.md) says what runs when, and how to run it yourself.

A change comes with a test at the lowest level that can show the problem. Before pushing:

```shell
cd apps/core && uv run ruff check . ../../dev && uv run pyright && uv run pytest tests/unit
cd apps/gateway && cargo clippy --all-targets -- -D warnings && cargo test
cd apps/web && npm run lint && npm run check && npm test
```

## Code

The linters check the format. Beyond that:

- **Core:** `router.py` handles HTTP, and `service.py` has the rules. A module uses another one's
  tables only through its service.
- **Gateway:** no `unwrap()` outside tests. A problem with one connection must not stop the others.
- **Web:** follow the [design rules](docs/design/README.md). Every rule that protects something is in
  core as well, because anyone can change what runs in their browser.
- **Comments** give reasons that the code cannot show.
- **Text for people** says what happened and what to do, in plain words.

## Commits

Start with the kind of change and what it touches, then say what it does, in at most 72 characters:

```text
fix(web): keep people signed in with several tabs open
```

The kinds are `feat`, `fix`, `perf`, `refactor`, `test`, `docs`, `ci` and `chore`. If the reason is not
obvious, explain it below, after an empty line.
