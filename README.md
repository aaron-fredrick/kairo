# Kairo

A chat server that friends host themselves, on a home network or over the internet. It starts on one
computer without a database server, and is designed to grow to several.

**Status:** being rebuilt. Text chat works: channels, roles, invites, files, reactions and
search. Voice calls and the apps for desktop and Android are [planned](docs/plan/README.md).

## Try it

You need [uv](https://docs.astral.sh/uv/) and Node.js 22.

```shell
cd apps/web
npm ci
npm run build

cd ../core
uv run python -m kairo_core init
```

`init` writes a `.env` file with new secrets. Add this line to it, so core serves the web app:

```shell
WEB_DIR=../web/dist
```

Then start it:

```shell
uv run python -m kairo_core
```

Open <http://127.0.0.1:8000> and sign in as `admin`, with the password from `.env`. "Invite people"
makes a link for your friends. To let others on your network join, add `HOST=0.0.0.0` too. Before
opening it to the internet, make the server invite-only in its settings
and put a reverse proxy with HTTPS in front.

That is a complete server. [dev/run.py](dev/README.md) also starts the gateway, which larger
servers use for live connections.

With Docker instead, from the repository's root:

```shell
docker build -f apps/core/Dockerfile -t kairo-core .
docker run -p 8000:8000 -v kairo:/data -e JWT_SECRET=<at least 32 random characters> -e ADMIN_PASSWORD=<password> kairo-core
```

## Find your way

| | |
| --- | --- |
| [docs/](docs/README.md) | The plan, the architecture and its diagrams |
| [apps/core](apps/core/README.md) | The server: accounts, roles, channels, messages, files |
| [apps/gateway](apps/gateway/README.md) | Live connections, for servers that outgrow one process |
| [dev](dev/README.md) | Running and testing the services together on your computer |
| [apps/web](apps/web) | The interface in the browser |

`infra/`, `scripts/`, `tests/`, `database/`, `packages/`, `shared/`, `migrations/`, `apps/ws` and the
`apps/*-worker` folders belong to the previous design and do not work with this one.
