from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

import db
from models import (
    CurrentCue,
    Language,
    Metrics,
    Scenario,
    SessionCreate,
    SessionDetail,
    SessionSummary,
)
from services import orchestrator
from utils.mock_data import SCENARIOS

router = APIRouter(prefix="/api")

AUDIO_EXTENSIONS = {".wav", ".mp3"}
MAX_AUDIO_BYTES = 10 * 1024 * 1024


# Handlers are async on purpose: they share one event loop, which keeps the
# read-check-write steps in the orchestrator free of races.


@router.get("/scenarios", response_model=list[Scenario])
async def list_scenarios() -> Any:
    return SCENARIOS


@router.post("/sessions", response_model=SessionDetail, status_code=201)
async def create_session(data: SessionCreate) -> Any:
    return orchestrator.load(db.create_session(data))


@router.get("/sessions", response_model=list[SessionSummary])
async def list_sessions() -> Any:
    return db.list_sessions()


@router.get("/sessions/{session_id}", response_model=SessionDetail)
async def get_session(session_id: str) -> Any:
    return orchestrator.load(session_id)


@router.post("/sessions/{session_id}/simulate-call", response_model=SessionDetail)
async def simulate_call(
    session_id: str,
    transcript: Annotated[str | None, Form(max_length=4000)] = None,
    audio: Annotated[UploadFile | None, File()] = None,
    customer_language: Annotated[Language | None, Form()] = None,
    rider_language: Annotated[Language | None, Form()] = None,
) -> Any:
    """Send either `transcript` or `audio` as multipart form data."""
    transcript = (transcript or "").strip() or None
    if (transcript is None) == (audio is None):
        raise HTTPException(422, "Send either a transcript or an audio file")

    audio_bytes = None
    filename = ""
    if audio is not None:
        filename = audio.filename or ""
        if Path(filename).suffix.lower() not in AUDIO_EXTENSIONS:
            raise HTTPException(415, "Audio must be a .wav or .mp3 file")
        audio_bytes = await audio.read(MAX_AUDIO_BYTES + 1)
        if not audio_bytes:
            raise HTTPException(422, "Audio file is empty")
        if len(audio_bytes) > MAX_AUDIO_BYTES:
            raise HTTPException(413, "Audio file is larger than 10 MB")

    return await orchestrator.run_pipeline(
        session_id,
        transcript=transcript,
        audio=audio_bytes,
        filename=filename,
        customer_language=customer_language,
        rider_language=rider_language,
    )


@router.get("/sessions/{session_id}/current-cue", response_model=CurrentCue)
async def current_cue(session_id: str) -> Any:
    session = orchestrator.load_for_rider(session_id)
    index = session["current_cue_index"]
    total = len(session["cues"])
    return {
        "session_id": session_id,
        "status": session["status"],
        "step": index + 1,
        "total_steps": total,
        "is_last": index == total - 1,
        "cue": session["cues"][index],
    }


@router.post("/sessions/{session_id}/start", response_model=SessionDetail)
async def start_navigation(session_id: str) -> Any:
    return await orchestrator.start_navigation(session_id)


@router.post("/sessions/{session_id}/next", response_model=SessionDetail)
async def next_cue(session_id: str) -> Any:
    return await orchestrator.next_cue(session_id)


@router.post("/sessions/{session_id}/repeat", response_model=SessionDetail)
async def repeat_cue(session_id: str) -> Any:
    return await orchestrator.repeat_cue(session_id)


@router.post("/sessions/{session_id}/clarify", response_model=SessionDetail)
async def clarify_cue(session_id: str) -> Any:
    return await orchestrator.request_clarification(session_id)


@router.post("/sessions/{session_id}/complete", response_model=SessionDetail)
async def complete_session(session_id: str) -> Any:
    return await orchestrator.complete_session(session_id)


@router.get("/metrics", response_model=Metrics)
async def get_metrics() -> Any:
    return db.get_metrics()
