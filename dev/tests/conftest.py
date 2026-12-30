import asyncio
import os
import sys
import uuid
from collections.abc import Iterator
from pathlib import Path

import asyncpg
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Set these to test with real services. Without PostgreSQL, tests of several copies of core skip.
POSTGRES_URL = os.environ.get("KAIRO_TEST_POSTGRES_URL")
REDIS_URL = os.environ.get("KAIRO_TEST_REDIS_URL")


@pytest.fixture
def postgres_database() -> Iterator[str]:
    if POSTGRES_URL is None:
        pytest.skip("needs KAIRO_TEST_POSTGRES_URL")
    name = f"kairo_test_{uuid.uuid4().hex}"
    asyncio.run(_run(f"CREATE DATABASE {name}"))
    yield f"{POSTGRES_URL.rpartition('/')[0]}/{name}"
    asyncio.run(_run(f"DROP DATABASE {name} WITH (FORCE)"))


async def _run(statement: str) -> None:
    connection = await asyncpg.connect(POSTGRES_URL)
    await connection.execute(statement)
    await connection.close()
