from collections.abc import Callable
from pathlib import Path

import pytest
from pydantic import ValidationError

from kairo_core.config import Settings

CLUSTER = {
    "kairo_mode": "cluster",
    "database_url": "postgresql://db/kairo",
    "redis_url": "redis://redis",
    "storage_backend": "s3",
    "s3_access_key": "key",
    "s3_secret_key": "secret",
}


@pytest.fixture
def make_settings() -> Callable[..., Settings]:
    required = {
        "jwt_secret": "test-secret-that-is-long-enough-to-use",
        "admin_password": "correct-horse-battery",
    }
    return lambda **overrides: Settings(_env_file=None, **(required | overrides))


@pytest.mark.parametrize("missing", ["jwt_secret", "admin_password"])
def test_secrets_are_required(make_settings, monkeypatch, missing):
    monkeypatch.delenv(missing.upper(), raising=False)
    with pytest.raises(ValidationError):
        make_settings(**{missing: ""} if missing == "jwt_secret" else {missing: None})


def test_a_cluster_needs_shared_services(make_settings):
    assert make_settings(**CLUSTER).should_auto_migrate is False
    make_settings(**CLUSTER | {"storage_backend": "local"})  # a shared folder, checked at start
    for name, value in (
        ("database_url", "sqlite:///x.db"),
        ("redis_url", None),
    ):
        with pytest.raises(ValidationError, match="KAIRO_MODE=cluster"):
            make_settings(**CLUSTER | {name: value})


@pytest.mark.parametrize("scheme", ["postgres", "postgresql", "postgresql+asyncpg"])
def test_usual_postgres_addresses_work(make_settings, scheme):
    settings = make_settings(database_url=f"{scheme}://user@db/kairo")
    assert settings.database_url.get_secret_value() == "postgresql+asyncpg://user@db/kairo"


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
    dockerfile = (Path(__file__).parents[2] / "Dockerfile").read_text(encoding="utf-8")
    for name in ("DATABASE_URL", "JWT_SECRET", "ADMIN_PASSWORD", "REDIS_URL", "S3_SECRET_KEY"):
        assert name not in dockerfile
