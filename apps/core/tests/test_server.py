import asyncio
import logging
import os
import sqlite3
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from pydantic import ValidationError
from sqlalchemy import select
from starlette.websockets import WebSocketDisconnect

from kairo_core.__main__ import main
from kairo_core.config import Settings
from kairo_core.container import Container
from kairo_core.infra.database import Base
from kairo_core.infra.storage import LocalFileStorage
from kairo_core.modules.guild.models import Room
from kairo_core.observability.logging import configure_logging
from tests.conftest import join

_OLD_DATABASE = Path(__file__).parent / "fixtures" / "before_migrations.sql"

CLUSTER = {
    "kairo_mode": "cluster",
    "database_url": "postgresql://db/kairo",
    "redis_url": "redis://redis",
    "storage_backend": "s3",
    "s3_access_key": "key",
    "s3_secret_key": "secret",
}


def test_health(client):
    assert client.get("/health/live").status_code == 200
    ready = client.get("/health/ready")
    assert ready.status_code == 200
    assert ready.json()["checks"] == {"database": "ok", "storage": "ok"}


def test_health_reports_a_broken_dependency(client, monkeypatch):
    async def fail() -> None:
        raise ConnectionError("database password in here")

    monkeypatch.setattr(client.app.state.container.database, "ping", fail)
    response = client.get("/health/ready")
    assert response.status_code == 503
    assert response.json()["checks"]["database"] == "failed"
    assert "password" not in response.text
    assert client.get("/health/live").status_code == 200


@pytest.mark.parametrize("missing", ["jwt_secret", "admin_password"])
def test_secrets_are_required(make_settings, monkeypatch, missing):
    monkeypatch.delenv(missing.upper(), raising=False)
    with pytest.raises(ValidationError):
        make_settings(**{missing: ""} if missing == "jwt_secret" else {missing: None})


def test_a_cluster_needs_shared_services(make_settings):
    assert make_settings(**CLUSTER).should_auto_migrate is False
    for name, value in (
        ("database_url", "sqlite:///x.db"),
        ("redis_url", None),
        ("storage_backend", "local"),
    ):
        with pytest.raises(ValidationError, match="KAIRO_MODE=cluster"):
            make_settings(**CLUSTER | {name: value})


@pytest.mark.parametrize("scheme", ["postgres", "postgresql", "postgresql+asyncpg"])
def test_usual_postgres_addresses_work(make_settings, scheme):
    settings = make_settings(database_url=f"{scheme}://user@db/kairo")
    assert settings.database_url.get_secret_value() == "postgresql+asyncpg://user@db/kairo"


@pytest.mark.parametrize("filters", [{"ip_blocklist": "testclient"}, {"ip_allowlist": "10.0.0.1"}])
def test_the_ip_filter_covers_requests_and_connections(start, filters):
    client = start(**filters)
    assert client.get("/health/live").status_code == 403
    with pytest.raises(WebSocketDisconnect), client.websocket_connect("/ws"):
        pass


def test_metrics_do_not_grow_with_ids(start):
    client = start(metrics_enabled=True)
    guest = join(client)
    for room_id in (1, 777):
        guest.get(f"/api/rooms/{room_id}/messages")
    metrics = client.get("/metrics").text
    assert 'route="/api/rooms/{room_id}/messages"' in metrics
    assert "/rooms/777" not in metrics


def test_core_can_serve_the_web_app(start, tmp_path):
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<h1>Kairo</h1>")
    client = start(web_dir=web)
    assert "Kairo" in client.get("/").text
    assert client.get("/health/live").json() == {"status": "ok"}


@pytest.mark.parametrize("key", ["../x", "/x", "a/../../x", "..\\x", "C:/x", ""])
async def test_storage_keys_stay_inside(tmp_path, key):
    with pytest.raises(ValueError, match="unsafe"):
        await LocalFileStorage(tmp_path).get(key)


def test_databases_from_before_migrations_are_upgraded(start, tmp_path, database_url):
    if not database_url.startswith("sqlite"):
        pytest.skip("those versions only created SQLite databases")
    old = sqlite3.connect(tmp_path / "kairo.db")
    old.executescript(_OLD_DATABASE.read_text())
    old.close()

    client = start()
    guest = join(client)
    assert [room["name"] for room in guest.get("/api/rooms").json()] == ["public"]
    (message,) = guest.get("/api/rooms/1/messages").json()
    assert message["content"] == "from before"
    assert message["attachments"][0]["filename"] == "old.txt"


def test_migrations_match_the_models(client):
    def compare(connection) -> list:
        differences = compare_metadata(MigrationContext.configure(connection), Base.metadata)
        if connection.dialect.name == "sqlite":
            # SQLite does not report what an added column's foreign key does on deletion.
            return [found for found in differences if found[0] not in ("remove_fk", "add_fk")]
        return differences

    async def find_differences() -> list:
        async with client.app.state.container.database.engine.connect() as connection:
            return await connection.run_sync(compare)

    assert client.portal.call(find_differences) == []


def test_init_writes_secrets_once(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["kairo_core", "init"])
    assert main() == 0
    written = (tmp_path / ".env").read_text()
    settings = Settings(_env_file=tmp_path / ".env")
    assert settings.admin_password.get_secret_value() not in capsys.readouterr().out
    assert main() == 1
    assert (tmp_path / ".env").read_text() == written


def test_a_missing_secret_is_explained(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("JWT_SECRET", raising=False)
    monkeypatch.setattr("sys.argv", ["kairo_core"])
    assert main() == 1
    assert "JWT_SECRET: Field required" in capsys.readouterr().err


@pytest.mark.parametrize("as_json", [True, False])
def test_logs_do_not_contain_tokens(capsys, as_json):
    configure_logging("INFO", as_json)
    logging.getLogger("uvicorn.error").info('"WebSocket %s" [accepted]', "/ws?token=se.cr.et")
    logged = capsys.readouterr().err
    assert "/ws?token=[hidden]" in logged
    assert "se.cr.et" not in logged


@pytest.mark.skipif(
    "KAIRO_TEST_POSTGRES_URL" not in os.environ, reason="only PostgreSQL can have several copies"
)
async def test_several_copies_can_start_on_an_empty_database(make_settings):
    settings = make_settings()
    first, second = await Container.open(settings), await Container.open(settings)

    async def prepare(container: Container) -> None:
        async with container.open_services() as services:
            await services.guild.prepare_new_server()

    try:
        await asyncio.gather(*(prepare(copy) for copy in (first, second) * 3))
        async with first.database.sessions() as db:
            names = await db.scalars(select(Room.name).order_by(Room.name))
        assert list(names) == ["moderators", "public"]
    finally:
        await first.close()
        await second.close()


def test_the_database_address_can_be_a_secret_file(tmp_path, monkeypatch):
    monkeypatch.setitem(Settings.model_config, "secrets_dir", tmp_path)
    monkeypatch.setenv("JWT_SECRET", "a-secret-that-is-long-enough-to-use")
    monkeypatch.setenv("ADMIN_PASSWORD", "password")
    monkeypatch.setenv("DATA_DIR", "/data")
    monkeypatch.delenv("DATABASE_URL", raising=False)

    def database_url() -> str:
        return Settings(_env_file=None).database_url.get_secret_value()

    assert database_url() == "sqlite+aiosqlite:////data/db/kairo.db"
    (tmp_path / "database_url").write_text("postgresql://user:password@host/kairo\n")
    assert database_url() == "postgresql+asyncpg://user:password@host/kairo"


def test_the_image_leaves_settings_that_may_be_secret_files_alone():
    """A variable set in the image would win over the file."""
    dockerfile = (Path(__file__).parents[1] / "Dockerfile").read_text(encoding="utf-8")
    for name in ("DATABASE_URL", "JWT_SECRET", "ADMIN_PASSWORD", "REDIS_URL", "S3_SECRET_KEY"):
        assert name not in dockerfile
