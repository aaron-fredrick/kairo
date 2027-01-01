# Hosting Kairo

| Setup | For | Runs |
| --- | --- | --- |
| [Solo](#solo) | One computer, a group of friends | core with SQLite |
| [Standard](#standard) | One server, a larger group | core, gateway, worker, PostgreSQL, Redis, Caddy |
| [Swarm](#swarm) | Several servers | Two copies each of core, gateway and worker, with PostgreSQL, Redis, S3 storage and Caddy |

Start with Solo unless you know that you need more. All need Docker; to run without it, see the
[README](../README.md#try-it). Run every command from the repository's root.

The images are made for x86 processors. On others, such as a Raspberry Pi, add `--build` to the `up`
commands to build them from this folder.

## Solo

```shell
sh deploy/setup.sh solo
docker compose -f deploy/solo/compose.yaml up -d
```

On Windows, the first line is `pwsh deploy/setup.ps1 solo`. It writes new secrets to
`deploy/solo/.env`. Open <http://localhost:8000> and sign in as `admin`, with the password from that
file. `HTTP_PORT` in the same file changes the port.

The database and everyone's files are in a Docker volume. For a folder instead, see
[Where files are kept](#where-files-are-kept).

## Standard

```shell
sh deploy/setup.sh standard
docker compose -f deploy/standard/compose.yaml up -d
```

Open <http://localhost>. For HTTPS, point a domain name at the server, open ports 80 and 443, and add
`KAIRO_ADDRESS=chat.example.org` to `deploy/standard/.env`. Caddy gets the certificate itself.

If another program already uses port 80 or 443, set `HTTP_PORT` and `HTTPS_PORT` in the same file. For
Swarm, set them in the shell that runs `docker stack deploy`.

More copies of the services that do the work:

```shell
docker compose -f deploy/standard/compose.yaml up -d --scale worker=3 --scale gateway=2
```

Core stays a single copy here; for several, use Swarm.

### Monitoring

Add `GRAFANA_PASSWORD=<password>` to `deploy/standard/.env`, then:

```shell
docker compose -f deploy/standard/compose.yaml -f deploy/monitoring/compose.yaml up -d
```

Grafana is on <http://127.0.0.1:3000>, on the server only. It shows the metrics of all services from
Prometheus, and their traces from Jaeger. There are no ready-made dashboards yet. To send both
somewhere else, see [Telemetry](../docs/architecture/telemetry.md#where-they-go).

Who is online and who did what is in Kairo itself: sign in as an administrator and choose *Dashboard*
in the menu beside the server's name.

## Swarm

For a group too large for one server, or when a server may fail without ending the chat. You need two
or more Linux servers with [Docker Engine](https://docs.docker.com/engine/install/); Docker Desktop
cannot take part. The first one keeps the database and the files, and visitors connect to it.

**1. Open the ports.** The servers must reach each other on these:

| Port | For |
| --- | --- |
| 2377 TCP | Managing the Swarm. Needed on the first server, and on every other manager if you add some. |
| 7946 TCP and UDP | Finding each other |
| 4789 UDP | Everything Kairo's services send each other |

Open them only between the servers, never to the internet: port 4789 has no protection of its own, and
messages pass through it unencrypted. Use a private network or a VPN between them. Visitors need only
80 and 443 on the first server.

**2. Join the servers.** On the first one, with the address the others reach it at:

```shell
docker swarm init --advertise-addr <address>
```

It prints a `docker swarm join` command. Run that on every other server. `docker node ls` on the first
one then lists them all.

**3. Start Kairo.** On the first server, in this repository:

```shell
docker node update --label-add kairo.data=true <first server>
sh deploy/swarm/create-secrets.sh
docker stack deploy -c deploy/swarm/stack.yaml kairo
```

`docker node ls` shows the servers' names. Give only one of them this label, because the database and
the files exist only there. The second command shows the password for `admin` once. Core restarts until the `migrate` job has
prepared the database, which is normal on the first start. `docker service ls` shows when every copy
runs, and `docker stack ps kairo` on which server.

### When a server fails

| Server | What happens |
| --- | --- |
| Any other than the first | Nothing is lost. People connected through it reconnect within about a minute, and the remaining servers start the missing copies. |
| The first | Kairo stops until it is back, because the database, the files, Redis and the proxy run only there |

To survive losing the first one too, use a database, Redis and S3 storage of your own: change the
addresses in `stack.yaml`, and create the `kairo_database_url`, `kairo_s3_access_key` and
`kairo_s3_secret_key` secrets with your values. You then also need three managers and a proxy or load
balancer that does not depend on one server.

### More copies

Change `replicas` in `stack.yaml` and run `docker stack deploy` again. After adding a server, this
spreads the running copies over it:

```shell
docker service update --force kairo_gateway
```

People reconnect by themselves. The same works for `kairo_core` and `kairo_worker`.

## Where files are kept

Pictures, avatars and other files can be in a folder or in S3-compatible storage. Core and all
workers must use the same one.

| Setup | By default | Can be changed to |
| --- | --- | --- |
| Solo | A Docker volume, with the database | A folder on the same computer: `DATA_DIR=/srv/kairo` in `deploy/solo/.env` |
| Standard | A Docker volume | A folder, also on a NAS: `FILES_DIR=/mnt/nas/kairo` in `deploy/standard/.env` |
| Swarm | S3 storage that runs in the stack | Your own S3 storage, or one NAS folder mounted at `/data` in core and the worker, with `STORAGE_BACKEND=local` |

- **Mount a NAS on the server first,** and write the path as it is there. Every server that runs core
  or a worker needs the same folder.
- **Kairo must be able to write to it.** It runs as user 10001: `sudo chown 10001 /mnt/nas/kairo`.
- **Do not put Solo's folder on a NAS.** Its SQLite database can be damaged there. Use Standard, which
  keeps the database apart from the files.

Kairo checks this. On the first start, core leaves the file `kairo-storage-id` in the storage and
remembers it. If a service later finds another storage, or an empty folder because the NAS is not
mounted, it does not start and says so in its log. If the folder disappears while core runs,
`/health/ready` answers 503.

To move the files, stop Kairo, copy everything, change the setting and start again. Only if
`kairo-storage-id` was lost on the way, accept the new place first:

```shell
docker compose -f deploy/standard/compose.yaml run --rm core python -m kairo_core accept-storage
```

## Your own proxy

Kairo works behind any proxy that supports WebSocket. [proxy/nginx.conf](proxy/nginx.conf) is an
example for Nginx. Three things matter:

- `/ws` goes to the gateway, or to core in the Solo setup.
- `/internal` is not reachable from outside.
- `X-Forwarded-For` is replaced, not passed on, and `TRUSTED_PROXIES` names the proxy's address.

## Update

[Make a backup](backup.md) first. Then:

```shell
docker compose -f deploy/standard/compose.yaml pull
docker compose -f deploy/standard/compose.yaml up -d
```

For Solo, use its file instead. Core updates its database when it starts. With Swarm, run
`docker stack deploy` again.
