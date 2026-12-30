import asyncio

from alembic import context
from sqlalchemy.engine import Connection

from kairo_core.config import Settings
from kairo_core.infra.database import Base, Database
from kairo_core.modules.auth import models as _auth  # noqa: F401
from kairo_core.modules.guild import models as _guild  # noqa: F401
from kairo_core.modules.media import models as _media  # noqa: F401
from kairo_core.modules.message import models as _message  # noqa: F401


def _run(connection: Connection) -> None:
    context.configure(
        connection=connection, target_metadata=Base.metadata, compare_server_default=False
    )
    with context.begin_transaction():
        context.run_migrations()


async def _run_from_command_line() -> None:
    database = Database(Settings().database_url.get_secret_value())
    async with database.engine.begin() as connection:
        await connection.run_sync(_run)
    await database.close()


if context.is_offline_mode():
    raise RuntimeError("Offline migrations are not supported")

# Core passes its own connection when it migrates at startup.
if (shared_connection := context.config.attributes.get("connection")) is not None:
    _run(shared_connection)
else:
    asyncio.run(_run_from_command_line())
