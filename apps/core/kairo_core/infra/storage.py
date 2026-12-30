"""File storage on local disk or any S3-compatible service."""

import asyncio
import os
import uuid
from pathlib import Path, PurePosixPath
from typing import Protocol

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from pydantic import SecretStr

from kairo_core.config import StorageBackend, StorageSettings

_MISSING_CODES = {"404", "NoSuchKey", "NoSuchBucket", "NotFound"}


class FileStorage(Protocol):
    async def put(self, key: str, data: bytes) -> None: ...

    async def get(self, key: str) -> bytes:
        """Return the stored bytes; raise FileNotFoundError if there are none."""
        ...

    async def delete(self, key: str) -> None:
        """Remove the file; do nothing if it does not exist."""
        ...

    async def ping(self) -> None: ...


def _validate_key(key: str) -> str:
    """Reject keys that could point outside the storage area."""
    path = PurePosixPath(key)
    if not key or path.is_absolute() or ".." in path.parts or "\\" in key or ":" in key:
        raise ValueError(f"unsafe storage key: {key!r}")
    return key


class LocalFileStorage:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    def _path(self, key: str) -> Path:
        return self._root / _validate_key(key)

    async def put(self, key: str, data: bytes) -> None:
        await asyncio.to_thread(_write_atomically, self._path(key), data)

    async def get(self, key: str) -> bytes:
        return await asyncio.to_thread(self._path(key).read_bytes)

    async def delete(self, key: str) -> None:
        await asyncio.to_thread(self._path(key).unlink, missing_ok=True)

    async def ping(self) -> None:
        await asyncio.to_thread(self._root.mkdir, parents=True, exist_ok=True)


def _write_atomically(path: Path, data: bytes) -> None:
    """Write beside the target and rename, so readers never see a partial file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(f"{path.name}.{uuid.uuid4().hex}.part")
    partial.write_bytes(data)
    os.replace(partial, path)


class S3FileStorage:
    def __init__(self, client, bucket: str, region: str) -> None:
        self._client = client
        self._bucket = bucket
        self._region = region

    async def put(self, key: str, data: bytes) -> None:
        await asyncio.to_thread(
            self._client.put_object, Bucket=self._bucket, Key=_validate_key(key), Body=data
        )

    async def get(self, key: str) -> bytes:
        return await asyncio.to_thread(self._read, _validate_key(key))

    def _read(self, key: str) -> bytes:
        try:
            return self._client.get_object(Bucket=self._bucket, Key=key)["Body"].read()
        except ClientError as error:
            if _error_code(error) in _MISSING_CODES:
                raise FileNotFoundError(key) from error
            raise

    async def delete(self, key: str) -> None:
        await asyncio.to_thread(
            self._client.delete_object, Bucket=self._bucket, Key=_validate_key(key)
        )

    async def ping(self) -> None:
        await asyncio.to_thread(self._client.head_bucket, Bucket=self._bucket)

    async def ensure_bucket(self) -> None:
        try:
            await self.ping()
        except ClientError as error:
            if _error_code(error) not in _MISSING_CODES:
                raise
            options = {}
            if self._region != "us-east-1":
                options["CreateBucketConfiguration"] = {"LocationConstraint": self._region}
            await asyncio.to_thread(self._client.create_bucket, Bucket=self._bucket, **options)


def _error_code(error: ClientError) -> str:
    return error.response.get("Error", {}).get("Code", "")


def _reveal(secret: SecretStr | None) -> str | None:
    return secret.get_secret_value() if secret else None


async def open_storage(settings: StorageSettings) -> FileStorage:
    if settings.storage_backend is StorageBackend.LOCAL:
        storage = LocalFileStorage(settings.data_dir)
        await storage.ping()
        return storage

    client = boto3.client(
        "s3",
        region_name=settings.s3_region,
        endpoint_url=settings.s3_endpoint_url,
        aws_access_key_id=_reveal(settings.s3_access_key),
        aws_secret_access_key=_reveal(settings.s3_secret_key),
        # Self-hosted services rarely support bucket names as subdomains.
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path" if settings.s3_endpoint_url else "auto"},
        ),
    )
    storage = S3FileStorage(client, settings.s3_bucket, settings.s3_region)
    await storage.ensure_bucket()
    return storage
