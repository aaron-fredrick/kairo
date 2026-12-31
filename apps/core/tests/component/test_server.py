import asyncio
import os
import sqlite3
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import select
from starlette.websockets import WebSocketDisconnect

from kairo_core.__main__ import main
from kairo_core.config import Settings
from kairo_core.container import Container
from kairo_core.infra.database import Base
from kairo_core.modules.guild.models import Room
from tests.component.conftest import join

_OLD_DATABASE = Path(__file__).parent / "fixtures" / "before_migrations.sql"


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


@pytest.mark.parametrize("filters", [{"ip_blocklist": "testclient"}, {"ip_allowlist": "10.0.0.1"}])
def test_the_ip_filter_covers_requests_and_connections(start, filters):
    client = start(**filters)
    assert client.get("/health/live").status_code == 403
    with pytest.raises(WebSocketDisconnect), client.websocket_connect("/ws"):
        pass


def test_core_can_serve_the_web_app(start, tmp_path):
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<h1>Kairo</h1>")
    client = start(web_dir=web)
    assert "Kairo" in client.get("/").text
    assert client.get("/health/live").json() == {"status": "ok"}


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
