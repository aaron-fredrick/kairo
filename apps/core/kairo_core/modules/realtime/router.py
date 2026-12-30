from fastapi import APIRouter, WebSocket, status

from kairo_core.dependencies import ContainerDep
from kairo_core.errors import KairoError
from kairo_core.modules.realtime.connection import LiveConnection

router = APIRouter()


@router.websocket("/ws")
async def connect(websocket: WebSocket, container: ContainerDep, token: str = "") -> None:
    try:
        # Not a request-scoped dependency: that would hold a database connection until hang-up.
        async with container.open_services() as services:
            user, session_id = await services.auth.authenticate(token)
            rooms = await services.guild.list_visible_rooms(user)
    except KairoError:
        await websocket.close(status.WS_1008_POLICY_VIOLATION)
        return
    connection = LiveConnection(websocket, container, user, session_id)
    await connection.run({room.id for room in rooms})
