import asyncio
import io
import os
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import asyncpg
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from kairo_core.app import create_app
from kairo_core.config import Settings

ADMIN_PASSWORD = "correct-horse-battery"
PASSWORD = "a-good-long-password"


@dataclass
class Person:
    """A signed-in user, with shortcuts for what tests do most."""

    client: TestClient
    username: str
    token: str
    refresh_token: str

    @property
    def id(self) -> int:
        return self.get("/api/users/me").json()["id"]

    def request(self, method: str, path: str, **options):
        headers = {"Authorization": f"Bearer {self.token}"}
        return self.client.request(method, path, headers=headers, **options)

    def get(self, path: str, **options):
        return self.request("GET", path, **options)

    def post(self, path: str, **options):
        return self.request("POST", path, **options)

    def put(self, path: str, **options):
        return self.request("PUT", path, **options)

    def patch(self, path: str, **options):
        return self.request("PATCH", path, **options)

    def delete(self, path: str, **options):
        return self.request("DELETE", path, **options)

    def upload(self, name: str, data: bytes) -> str:
        response = self.post("/api/data/upload/file", files={"file": (name, data)})
        assert response.status_code == 201, response.text
        return response.json()["upload_id"]

    def send(self, room_id: int, content: str = "", upload_ids: tuple[str, ...] = ()) -> dict:
        response = self.post(
            f"/api/rooms/{room_id}/messages",
            json={
                "content": content,
                "attachments": [{"upload_id": upload_id} for upload_id in upload_ids],
            },
        )
        assert response.status_code == 201, response.text
        return response.json()

    def connect(self):
        return self.client.websocket_connect(f"/ws?token={self.token}")


# Set to a PostgreSQL server's address to run the tests there instead of on SQLite.
_POSTGRES_URL = os.environ.get("KAIRO_TEST_POSTGRES_URL")


@pytest.fixture
def database_url(tmp_path: Path) -> Iterator[str]:
    if _POSTGRES_URL is None:
        yield f"sqlite:///{(tmp_path / 'kairo.db').as_posix()}"
        return
    name = f"kairo_test_{uuid.uuid4().hex}"
    asyncio.run(_run_on_postgres(f"CREATE DATABASE {name}"))
    yield f"{_POSTGRES_URL.rpartition('/')[0]}/{name}"
    asyncio.run(_run_on_postgres(f"DROP DATABASE {name} WITH (FORCE)"))


async def _run_on_postgres(statement: str) -> None:
    connection = await asyncpg.connect(_POSTGRES_URL)
    await connection.execute(statement)
    await connection.close()


@pytest.fixture
def make_settings(tmp_path: Path, database_url: str) -> Callable[..., Settings]:
    def make(**overrides) -> Settings:
        values = {
            "jwt_secret": "test-secret-that-is-long-enough-to-use",
            "admin_password": ADMIN_PASSWORD,
            "database_url": database_url,
            "data_dir": tmp_path / "data",
            "log_level": "WARNING",
            "joins_per_hour": 0,
        }
        return Settings(_env_file=None, **(values | overrides))

    return make


@pytest.fixture
def start(make_settings) -> Iterator[Callable[..., TestClient]]:
    """Start core with some settings changed."""
    running = []

    def start_core(**overrides) -> TestClient:
        client = TestClient(create_app(make_settings(**overrides)))
        client.__enter__()
        running.append(client)
        return client

    yield start_core
    for client in running:
        client.__exit__(None, None, None)


@pytest.fixture
def client(start) -> TestClient:
    return start()


def join(client: TestClient, **body) -> Person:
    return _to_person(client, client.post("/auth/join", json=body))


def register(client: TestClient, username: str, **body) -> Person:
    details = {"username": username, "password": PASSWORD, **body}
    return _to_person(client, client.post("/auth/register", json=details))


def login(client: TestClient, username: str, password: str) -> Person:
    credentials = {"username": username, "password": password}
    return _to_person(client, client.post("/auth/login", json=credentials))


def _to_person(client: TestClient, response) -> Person:
    assert response.is_success, response.text
    body = response.json()
    return Person(client, body["username"], body["access_token"], body["refresh_token"])


@pytest.fixture
def guest(client) -> Person:
    return join(client)


@pytest.fixture
def other_guest(client) -> Person:
    return join(client)


@pytest.fixture
def admin(client) -> Person:
    return login(client, "admin", ADMIN_PASSWORD)


@pytest.fixture
def member(client) -> Person:
    """Someone with an account but no role."""
    return register(client, "mia")


@pytest.fixture
def moderator(client, admin) -> Person:
    person = register(client, "max")
    give_role(admin, person, "Moderator")
    return person


def give_role(admin: Person, person: Person, *names: str) -> None:
    ids = {role["name"]: role["id"] for role in admin.get("/api/state").json()["roles"]}
    path = f"/api/members/{person.id}/roles"
    response = admin.request("PUT", path, json={"role_ids": [ids[name] for name in names]})
    assert response.status_code == 204, response.text


@pytest.fixture
def rooms(admin) -> dict[str, int]:
    """Channel IDs by name: one for everyone, one for moderators, one for administrators only."""
    created = admin.post("/api/rooms", json={"name": "admins", "is_private": True})
    assert created.status_code == 201, created.text
    return {room["name"]: room["id"] for room in admin.get("/api/rooms").json()}


def make_image(image_format: str = "PNG", size: tuple[int, int] = (40, 20), **options) -> bytes:
    output = io.BytesIO()
    Image.new("RGB", size, "red").save(output, format=image_format, **options)
    return output.getvalue()
