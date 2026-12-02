"""Kanał zdarzeń: wss://{host}/api/v1/ws (rozdz. 4.5.6)."""
import asyncio
import contextlib

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from .. import clock
from .. import domain as d
from ..db import SessionLocal
from ..errors import ApiError
from ..events import Client, hub
from ..models import Room, User
from ..security import decode_token

router = APIRouter()


@router.websocket("/ws")
async def events_socket(ws: WebSocket):
    token = ws.query_params.get("token", "")
    try:
        payload = decode_token(token, touch=False)
    except ApiError:
        await ws.close(code=4401)
        return
    with SessionLocal() as db:
        user = db.get(User, int(payload["sub"]))
        if user is None or not user.active:
            await ws.close(code=4401)
            return
        room_ids = None
        if user.role == d.NAJEMCA:
            room_ids = {r.id for r in db.query(Room).filter(Room.unit_id == (user.unit_id or -1)).all()}
    await ws.accept()
    client = Client(queue=asyncio.Queue(maxsize=1000), room_ids=room_ids, alarms=room_ids is None)
    hub.clients.add(client)
    await ws.send_json({"type": "hello", "time": clock.iso(clock.now()), "data": {"role": payload.get("role")}})

    async def sender():
        while True:
            msg = await client.queue.get()
            await ws.send_json(msg)

    task = asyncio.create_task(sender())
    try:
        while True:
            await ws.receive_text()  # klient może wysyłać „ping”
    except WebSocketDisconnect:
        pass
    finally:
        hub.clients.discard(client)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await task
