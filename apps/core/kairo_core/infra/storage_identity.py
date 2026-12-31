"""Makes sure that every service uses the same file storage.

A folder on a NAS that is not mounted looks like an empty folder. Without this, files would
end up on the wrong disk, and nobody would notice until they are missing.
"""

import uuid

from kairo_core.infra.storage import FileStorage

_KEY = "kairo-storage-id"


class WrongStorageError(Exception):
    pass


async def read_storage_id(storage: FileStorage) -> str | None:
    try:
        return (await storage.get(_KEY)).decode().strip()
    except FileNotFoundError:
        return None


async def label_storage(storage: FileStorage, storage_id: str | None = None) -> str:
    """Leave an ID in the storage, and return it."""
    storage_id = storage_id or uuid.uuid4().hex
    await storage.put(_KEY, storage_id.encode())
    return storage_id


async def require_storage(storage: FileStorage, expected_id: str) -> None:
    found = await read_storage_id(storage)
    if found != expected_id:
        problem = "is empty or not mounted" if found is None else "belongs to another server"
        raise WrongStorageError(
            f"The file storage {problem}. Core and all workers must use the same folder "
            "(DATA_DIR) or the same S3 bucket. If the files really moved here, run "
            "`python -m kairo_core accept-storage` with core's settings."
        )
