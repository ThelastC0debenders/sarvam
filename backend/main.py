import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

import db
from config import settings
from routes.sessions import router
from routes import deliveries
from services import orchestrator
from services.sarvam import SarvamError

logger = logging.getLogger(__name__)
SESSION_NOT_FOUND_CODE = 4404


async def watch_last_mile() -> None:
    """Simulated riders move between requests, so check for arrivals on a timer too."""
    while True:
        await asyncio.sleep(1)
        try:
            await orchestrator.activate_due()
        except Exception:  # One bad tick must not stop guidance for later deliveries.
            logger.exception("Last-mile check failed")


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_db()
    watcher = asyncio.create_task(watch_last_mile())
    yield
    watcher.cancel()


app = FastAPI(title="GaliGuide API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router)
app.include_router(deliveries.router)


@app.exception_handler(orchestrator.SessionNotFound)
async def session_not_found(_: Request, __: Exception) -> JSONResponse:
    return JSONResponse({"detail": "Session not found"}, status_code=404)


@app.exception_handler(orchestrator.InvalidTransition)
async def invalid_transition(_: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=409)


@app.exception_handler(SarvamError)
async def sarvam_error(_: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=502)


@app.get("/health")
async def health() -> dict[str, str | bool]:
    return {"status": "ok", "mock_mode": settings.use_mock_sarvam}


@app.websocket("/ws/sessions/{session_id}")
async def session_socket(websocket: WebSocket, session_id: str) -> None:
    await websocket.accept()
    try:
        session = orchestrator.load(session_id)
    except orchestrator.SessionNotFound:
        await websocket.close(code=SESSION_NOT_FOUND_CODE, reason="Session not found")
        return

    orchestrator.add_connection(session_id, websocket)
    try:
        await websocket.send_json(orchestrator.session_message(session))
        while True:
            await websocket.receive_text()  # Only used to notice the disconnect.
    except WebSocketDisconnect:
        pass
    finally:
        orchestrator.remove_connection(session_id, websocket)
