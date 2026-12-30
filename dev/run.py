"""Run core, the gateway and a worker together on this computer, for development.

    uv run --project apps/core python dev/run.py

Everything it saves is in dev/data. Set KAIRO_DEV_DATABASE_URL or KAIRO_DEV_REDIS_URL to use
your own PostgreSQL or Redis; without them it uses SQLite and a small stand-in for Redis.
"""

import contextlib
import json
import os
import secrets
import time
from pathlib import Path

from stack import DEV, ROOT, Stack

CORE_PORT = 8000
GATEWAY_PORT = 8100


def main() -> None:
    web = ROOT / "apps" / "web" / "dist"
    if not (web / "index.html").exists():
        print("The web app is not built yet: run `npm ci` and `npm run build` in apps/web.")
    folder = DEV / "data"
    settings = _load_secrets(folder / "secrets.json")
    if web.exists():
        settings["WEB_DIR"] = str(web)

    stack = Stack(
        folder,
        workers=1,
        database_url=os.environ.get("KAIRO_DEV_DATABASE_URL"),
        redis_url=os.environ.get("KAIRO_DEV_REDIS_URL"),
        core_port=CORE_PORT,
        gateway_port=GATEWAY_PORT,
        settings=settings,
    )
    with stack, contextlib.suppress(KeyboardInterrupt):
        print(f"Kairo:    {stack.core_url}")
        print(f"Gateway:  {stack.gateway_url}")
        print(f"Admin:    user 'admin', password in {folder / 'secrets.json'}")
        print(f"Logs:     {folder}")
        print("Press Ctrl+C to stop.", flush=True)
        while all(service.is_running() for service in stack.services):
            time.sleep(1)
        stopped = [service.name for service in stack.services if not service.is_running()]
        print(f"Stopped by itself: {', '.join(stopped)}. See the logs.")


def _load_secrets(path: Path) -> dict[str, str]:
    """Kept between runs, so nobody is signed out by a restart."""
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        new = {"JWT_SECRET": secrets.token_hex(32), "ADMIN_PASSWORD": secrets.token_hex(12)}
        path.write_text(json.dumps(new, indent=2), encoding="utf-8")
    return json.loads(path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
