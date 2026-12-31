# Kairo

A chat server that friends host themselves, on a home network or over the internet. It starts on one
computer without a database server, and is designed to grow to several.

![A channel with messages, a picture and reactions](docs/images/chat.png)

**Status:** text chat works, with channels, roles, invites, files, reactions and search. It is new, so
[back up](deploy/backup.md) what matters to you. Voice calls and apps for desktop and Android are
[planned](docs/plan/README.md).

## Try it

You need Git and [Docker](https://docs.docker.com/get-started/get-docker/).

```shell
git clone https://github.com/aaron-fredrick/kairo.git
cd kairo
sh deploy/setup.sh solo
docker compose -f deploy/solo/compose.yaml up -d
```

On Windows, the third line is `pwsh deploy/setup.ps1 solo`.

Open <http://localhost:8000> and sign in as `admin`, with the password from `deploy/solo/.env`.
"Invite people" makes a link for your friends. On your home network, they open port 8000 of your
computer's address. Before opening it to the internet, make the server invite-only in its settings
and add HTTPS.

[Hosting Kairo](deploy/README.md) has the other setups, HTTPS and updates.

### Without Docker

You need [uv](https://docs.astral.sh/uv/) and Node.js 22.

```shell
cd apps/web
npm ci
npm run build
cd ../core
uv run python -m kairo_core init
```

`init` writes a `.env` file with new secrets. Add these lines to it, so core serves the web app and
others on your network can join:

```shell
WEB_DIR=../web/dist
HOST=0.0.0.0
```

Then start it with `uv run python -m kairo_core`.

## Find your way

| | |
| --- | --- |
| [docs/](docs/README.md) | The plan, the architecture and its diagrams |
| [apps/core](apps/core/README.md) | The server: accounts, roles, channels, messages, files |
| [apps/gateway](apps/gateway/README.md) | Live connections, for servers that outgrow one process |
| [deploy](deploy/README.md) | Setups for one computer, one server or several |
| [CONTRIBUTING](CONTRIBUTING.md) | How to report a problem or make a change |
| [dev](dev/README.md) | Running and testing the services together on your computer |
| [apps/web](apps/web/README.md) | The interface in the browser |
