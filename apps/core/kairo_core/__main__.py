"""Command line: `python -m kairo_core [init | migrate | worker]`."""

import argparse
import asyncio
import secrets
import sys
from pathlib import Path

import uvicorn
from pydantic import ValidationError

from kairo_core.config import Settings, WorkerSettings
from kairo_core.infra.database import Database
from kairo_core.worker import run_worker

_ENV_FILE = Path(".env")
# Messages are at most 4000 characters; files go through HTTP.
_MAX_WEBSOCKET_BYTES = 64 * 1024


def main() -> int:
    parser = argparse.ArgumentParser(prog="kairo_core", description="Kairo core")
    parser.add_argument(
        "command",
        nargs="?",
        default="serve",
        choices=["serve", "init", "migrate", "worker"],
        help="serve (default); init: write a .env with new secrets; migrate: update the database; "
        "worker: make previews for core",
    )
    command = parser.parse_args().command
    if command == "init":
        return _write_env_file()
    try:
        # The checker cannot know that missing values are read from the environment.
        if command == "worker":
            asyncio.run(run_worker(WorkerSettings()))  # pyright: ignore[reportCallIssue]
            return 0
        settings = Settings()  # pyright: ignore[reportCallIssue]
    except ValidationError as error:
        _explain(error)
        return 1
    if command == "migrate":
        asyncio.run(_migrate(settings))
        return 0
    uvicorn.run(
        "kairo_core.app:create_app",
        factory=True,
        host=settings.host,
        port=settings.port,
        forwarded_allow_ips=settings.trusted_proxies,
        ws_max_size=_MAX_WEBSOCKET_BYTES,
        log_config=None,
    )
    return 0


def _write_env_file() -> int:
    admin_password = secrets.token_urlsafe(12)
    try:
        # Private from the start, so nobody can read the secrets before its mode is changed.
        _ENV_FILE.touch(mode=0o600, exist_ok=False)
        with _ENV_FILE.open("w", encoding="utf-8") as env_file:
            env_file.write(f"JWT_SECRET={secrets.token_hex(32)}\nADMIN_PASSWORD={admin_password}\n")
    except FileExistsError:
        print(f"{_ENV_FILE.resolve()} already exists; nothing was changed.", file=sys.stderr)
        return 1
    print(f"Wrote {_ENV_FILE.resolve()}.")
    print("Sign in as 'admin' with the ADMIN_PASSWORD in that file.")
    return 0


async def _migrate(settings: Settings) -> None:
    database = Database(settings.database_url.get_secret_value())
    try:
        await database.migrate()
    finally:
        await database.close()


def _explain(error: ValidationError) -> None:
    print("Kairo cannot start with these settings:", file=sys.stderr)
    for problem in error.errors(include_input=False):
        name = "".join(str(part).upper() for part in problem["loc"])
        print(f"  {name + ': ' if name else ''}{problem['msg']}", file=sys.stderr)
    print("For a new server, `python -m kairo_core init` creates the secrets.", file=sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
