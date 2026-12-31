# Backup and restore

A backup has three parts, and all of them are needed: the **database**, people's **files**, and the
**`.env`** with the secrets. Make the first two while Kairo is stopped, so they fit together.

Run every command from the repository's root. They write to the folder `backup`, and work in a Linux
or macOS shell and in PowerShell. Copy that folder to another computer afterwards, and keep it
private: it holds every message and the secrets.

## Solo

Database and files are in one place, so one archive has both.

```shell
mkdir backup
docker compose -f deploy/solo/compose.yaml stop
docker compose -f deploy/solo/compose.yaml run --rm --user root -v "$PWD/backup:/backup" --entrypoint tar core -C /data -cf /backup/files.tar .
docker compose -f deploy/solo/compose.yaml start
cp deploy/solo/.env backup/solo.env
```

To restore on a new server, before its first start:

```shell
cp backup/solo.env deploy/solo/.env
docker compose -f deploy/solo/compose.yaml run --rm --user root -v "$PWD/backup:/backup" --entrypoint tar core -C /data -xf /backup/files.tar
docker compose -f deploy/solo/compose.yaml up -d
```

## Standard

Only the database keeps running, because it writes its own backup.

```shell
mkdir backup
docker compose -f deploy/standard/compose.yaml stop proxy gateway worker core
docker compose -f deploy/standard/compose.yaml exec postgres pg_dump -U kairo -Fc -f /tmp/database.dump kairo
docker compose -f deploy/standard/compose.yaml cp postgres:/tmp/database.dump backup/database.dump
docker compose -f deploy/standard/compose.yaml run --rm --no-deps --user root -v "$PWD/backup:/backup" --entrypoint tar core -C /data -cf /backup/files.tar .
docker compose -f deploy/standard/compose.yaml start
cp deploy/standard/.env backup/standard.env
```

To restore on a new server, before its first start. If `FILES_DIR` in the `.env` names a folder,
create or mount it first.

```shell
cp backup/standard.env deploy/standard/.env
docker compose -f deploy/standard/compose.yaml up -d --wait postgres
docker compose -f deploy/standard/compose.yaml cp backup/database.dump postgres:/tmp/database.dump
docker compose -f deploy/standard/compose.yaml exec postgres pg_restore -U kairo -d kairo /tmp/database.dump
docker compose -f deploy/standard/compose.yaml run --rm --no-deps --user root -v "$PWD/backup:/backup" --entrypoint tar core -C /data -xf /backup/files.tar
docker compose -f deploy/standard/compose.yaml up -d
```

Redis needs no backup, because it holds nothing that must last.

## Without Docker

Stop core, and copy `apps/core/data` and `apps/core/.env`. To restore, put them back before starting.

## Swarm

There is no tested guide for the database and storage inside the stack yet. If your messages matter,
use a PostgreSQL and S3 storage that are backed up on their own, as described in
[Swarm](README.md#swarm).

## Try your backup

Restore it on another computer once, and look for a picture you know. A backup that was never restored
is only a hope. CI does the same with the commands above for every pull request.
