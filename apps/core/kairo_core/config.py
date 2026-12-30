"""Settings, read from environment variables, `.env` and mounted secret files.

Precedence: environment, then `.env`, then `/run/secrets/<name>`.
"""

from enum import StrEnum
from functools import cached_property
from pathlib import Path
from typing import Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_SECRETS_DIR = Path("/run/secrets")
_MIN_SECRET_LENGTH = 32


class DeploymentMode(StrEnum):
    SOLO = "solo"
    CLUSTER = "cluster"


class StorageBackend(StrEnum):
    LOCAL = "local"
    S3 = "s3"


def _require_strong_secret(value: SecretStr | None) -> SecretStr | None:
    if value is not None and len(value.get_secret_value()) < _MIN_SECRET_LENGTH:
        raise ValueError(
            f"must be at least {_MIN_SECRET_LENGTH} characters; "
            "generate one with `openssl rand -hex 32`"
        )
    return value


class StorageSettings(BaseSettings):
    """What every application that opens files needs to know."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        secrets_dir=_SECRETS_DIR if _SECRETS_DIR.is_dir() else None,
        extra="ignore",
    )

    storage_backend: StorageBackend = StorageBackend.LOCAL
    data_dir: Path = Path("data")
    s3_bucket: str = "kairo"
    s3_region: str = "us-east-1"
    s3_endpoint_url: str | None = None
    s3_access_key: SecretStr | None = None
    s3_secret_key: SecretStr | None = None

    log_level: str = "INFO"
    log_json: bool = False

    @model_validator(mode="after")
    def _check_storage(self) -> Self:
        if self.storage_backend is StorageBackend.S3 and not (
            self.s3_access_key and self.s3_secret_key
        ):
            raise ValueError("STORAGE_BACKEND=s3 requires S3_ACCESS_KEY and S3_SECRET_KEY")
        return self


class WorkerSettings(StorageSettings):
    """Settings of the separate worker, which needs none of core's own secrets."""

    core_url: str
    redis_url: SecretStr
    internal_secret: SecretStr
    # After this time another worker takes over a job that was not finished.
    job_retry_seconds: float = Field(default=60, gt=0)

    _strong_secrets = field_validator("internal_secret")(_require_strong_secret)


class Settings(StorageSettings):
    kairo_mode: DeploymentMode = DeploymentMode.SOLO
    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=0, le=65535)

    # Required: there is deliberately no default, so a server cannot start with a known secret.
    jwt_secret: SecretStr
    admin_password: SecretStr

    # Unset: a SQLite file in DATA_DIR.
    database_url: SecretStr = SecretStr("")
    auto_migrate: bool | None = None
    redis_url: SecretStr | None = None

    # Shared with the gateway and the worker. Without it, core has no internal API.
    internal_secret: SecretStr | None = None
    # Where browsers reach the gateway, such as wss://chat.example.org. Unset: the same address
    # as core, which is right for a single server and behind a reverse proxy.
    realtime_url: str | None = None
    access_recheck_seconds: float = Field(default=30, gt=0, le=45)

    # Leave previews to separate workers (`python -m kairo_core worker`).
    external_worker: bool = False
    upload_max_size_mb: int = Field(default=50, ge=1)

    server_password: SecretStr | None = None
    # New guests and accounts per address and hour; 0 means no limit.
    joins_per_hour: int = Field(default=60, ge=0)
    guest_limit: int | None = Field(default=None, ge=1)
    # Proxies whose word is taken for where a visitor comes from. Limits count per address.
    trusted_proxies: str = "127.0.0.1,::1"
    ip_allowlist: str = ""
    ip_blocklist: str = ""
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    access_token_minutes: int = Field(default=15, ge=1)
    session_days: int = Field(default=30, ge=1)

    # Folder holding a built web app; when set, core serves the UI itself.
    web_dir: Path | None = None

    metrics_enabled: bool = False
    otel_enabled: bool = False

    _strong_secrets = field_validator("jwt_secret", "internal_secret")(_require_strong_secret)

    @field_validator("database_url")
    @classmethod
    def _use_async_driver(cls, value: SecretStr) -> SecretStr:
        url = value.get_secret_value()
        for prefix in ("postgresql://", "postgres://"):
            if url.startswith(prefix):
                return SecretStr("postgresql+asyncpg://" + url.removeprefix(prefix))
        if url.startswith("sqlite://"):
            return SecretStr("sqlite+aiosqlite://" + url.removeprefix("sqlite://"))
        return value

    @model_validator(mode="after")
    def _check_deployment(self) -> Self:
        """Refuse combinations that would lose or split data between copies of core."""
        if not self.database_url.get_secret_value():
            path = (self.data_dir / "db" / "kairo.db").as_posix()
            self.database_url = SecretStr(f"sqlite+aiosqlite:///{path}")
        problems = []
        if self.kairo_mode is DeploymentMode.CLUSTER:
            if self.uses_sqlite:
                problems.append("DATABASE_URL must point to PostgreSQL")
            if self.redis_url is None:
                problems.append("REDIS_URL is required")
            if self.storage_backend is not StorageBackend.S3:
                problems.append("STORAGE_BACKEND must be s3 so every copy sees the same files")
        if self.internal_secret and self.redis_url is None:
            raise ValueError(
                "INTERNAL_SECRET is for the gateway and the worker, which need REDIS_URL"
            )
        if self.external_worker and self.internal_secret is None:
            raise ValueError("EXTERNAL_WORKER needs REDIS_URL and INTERNAL_SECRET")
        if problems:
            raise ValueError("KAIRO_MODE=cluster: " + "; ".join(problems))
        return self

    @property
    def uses_sqlite(self) -> bool:
        return self.database_url.get_secret_value().startswith("sqlite")

    @property
    def should_auto_migrate(self) -> bool:
        """Solo servers upgrade themselves; clusters run migrations as a separate step."""
        if self.auto_migrate is not None:
            return self.auto_migrate
        return self.kairo_mode is DeploymentMode.SOLO

    @property
    def upload_max_bytes(self) -> int:
        return self.upload_max_size_mb * 1024 * 1024

    @cached_property
    def cors_origin_list(self) -> list[str]:
        return _split_csv(self.cors_origins)

    @cached_property
    def allowed_ips(self) -> frozenset[str]:
        return frozenset(_split_csv(self.ip_allowlist))

    @cached_property
    def blocked_ips(self) -> frozenset[str]:
        return frozenset(_split_csv(self.ip_blocklist))


def _split_csv(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]
