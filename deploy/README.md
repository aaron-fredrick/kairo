# Hosting Kairo

| Setup | For | Runs |
| --- | --- | --- |
| [Solo](#solo) | One computer, a group of friends | core with SQLite |
| [Standard](#standard) | One server, a larger group | core, gateway, worker, PostgreSQL, Redis, Caddy |
| [Swarm](#swarm) | Several servers | Two copies each of core, gateway and worker, with PostgreSQL, Redis, S3 storage and Caddy |

Start with Solo unless you know that you need more. All need Docker; to run without it, see the
[README](../README.md#try-it). Run every command from the repository's root.

The images are published from the first release on. Until then, add `--build` to the `up` commands to
build them from this folder.

## Solo

```shell
sh deploy/setup.sh solo
docker compose -f deploy/solo/compose.yaml up -d
```

On Windows, the first line is `pwsh deploy/setup.ps1 solo`. It writes new secrets to
`deploy/solo/.env`. Open <http://localhost:8000> and sign in as `admin`, with the password from that
file. `HTTP_PORT` in the same file changes the port.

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

Core stays a single copy here, because its files are in a local folder.

### Monitoring

Add `GRAFANA_PASSWORD=<password>` to `deploy/standard/.env`, then:

```shell
docker compose -f deploy/standard/compose.yaml -f deploy/monitoring/compose.yaml up -d
```

Grafana is on <http://127.0.0.1:3000>, on the server only, with Prometheus as its data source. There
are no ready-made dashboards yet.

## Swarm

On a manager, choose the server that keeps the database and the files, then create the secrets and
start:

```shell
docker node update --label-add kairo.data=true <server>
sh deploy/swarm/create-secrets.sh
docker stack deploy -c deploy/swarm/stack.yaml kairo
```

Core restarts until the `migrate` job has prepared the database, which is normal on the first start.
Any copy of core, the gateway or the worker can be stopped without losing a message. The database,
the storage, Redis and the proxy run once each, so the server that holds them must stay up. To avoid
that, use a database, Redis and S3 storage of your own: change the addresses in `stack.yaml`, and
create the `kairo_database_url`, `kairo_s3_access_key` and `kairo_s3_secret_key` secrets with your
values.

## Your own proxy

Kairo works behind any proxy that supports WebSocket. [proxy/nginx.conf](proxy/nginx.conf) is an
example for Nginx. Three things matter:

- `/ws` goes to the gateway, or to core in the Solo setup.
- `/internal` and `/metrics` are not reachable from outside.
- `X-Forwarded-For` is replaced, not passed on, and `TRUSTED_PROXIES` names the proxy's address.

## Update

```shell
docker compose -f deploy/standard/compose.yaml pull
docker compose -f deploy/standard/compose.yaml up -d
```

Core updates its database when it starts. With Swarm, run `docker stack deploy` again. Make a backup
first.
