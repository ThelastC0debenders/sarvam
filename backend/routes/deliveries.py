from fastapi import APIRouter, BackgroundTasks, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

from models import Language
from services import delivery, orchestrator

router = APIRouter()


class Profile(BaseModel):
    online: bool
    language: Language


@router.get("/api/v1/dispatch")
def dispatch():
    return delivery.snapshot()


@router.post("/api/v1/orders", status_code=201)
async def place(data: delivery.Checkout):
    order_id = await delivery.checkout(data)
    await delivery.notify()
    return {"id": order_id}


@router.post("/api/v1/riders/{rider}")
async def update_driver(rider: str, profile: Profile):
    delivery.set_driver(rider, profile.online, profile.language)
    await delivery.notify()
    return {"id": rider}


@router.post("/api/v1/orders/{order_id}")
async def update(order_id: int, cmd: delivery.Action, tasks: BackgroundTasks):
    session_id = delivery.change(order_id, cmd)
    if cmd.action == "accept":
        session, route = orchestrator.prepare_session(session_id)
        if route:
            tasks.add_task(orchestrator.serve_cached_route, session, route)
    if cmd.action == "deliver":
        await orchestrator.broadcast(session_id)
    else:
        await delivery.notify()
    return {"id": order_id, "session": session_id}


@router.websocket("/ws/deliveries")
async def stream(ws: WebSocket):
    await ws.accept()
    delivery.listeners.add(ws)
    try:
        await ws.send_text("connected")
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        delivery.listeners.discard(ws)
