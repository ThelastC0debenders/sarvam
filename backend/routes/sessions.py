from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, Response, Body

import db
from config import settings
from services.sarvam import configured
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

AUDIO_EXTENSIONS = {".wav", ".mp3", ".webm", ".mp4"}
MAX_AUDIO_BYTES = 10 * 1024 * 1024


# Handlers are async on purpose: they share one event loop, which keeps the
# read-check-write steps in the orchestrator free of races.


@router.get("/mode")
async def mode() -> dict[str, bool]:
    return {"mock": settings.use_mock_sarvam, "configured": configured()}


@router.get("/audio/{audio_id}")
async def audio_clip(audio_id: str) -> Response:
    data = db.get_audio(audio_id)
    if data is None:
        raise HTTPException(404, "Clip unavailable")
    return Response(data, media_type="audio/wav", headers={"Cache-Control": "private, no-store"})


@router.post("/sessions/{session_id}/confirm", response_model=SessionDetail)
async def confirm(session_id: str, revision: Annotated[int, Body(embed=True, gt=0)]) -> Any:
    return await orchestrator.confirm_route(session_id, revision)


@router.get("/scenarios", response_model=list[Scenario])
async def list_scenarios() -> Any:
    if settings.use_mock_sarvam:
        return SCENARIOS
    example = SCENARIOS[1].session
    return [
        Scenario(
            id="tamil-english",
            title="Tamil to English",
            description="Check the second left and the blue gate on the right",
            session=example.model_copy(
                update={"order_id": "GG-1046", "rider_language": Language.ENGLISH}
            ),
            transcript="பஸ் ஸ்டாப்பில் இருந்து நேரா வாங்க. பச்சை மெடிக்கல் ஷாப் தாண்டி இரண்டாவது லெஃப்ட் எடுங்க. வலது பக்கம் நீல கேட் இருக்கு.",
        ),
        Scenario(
            id="english-tamil",
            title="English to Tamil",
            description="Listen for the red gate, temple and medical shop",
            session=example.model_copy(
                update={
                    "order_id": "GG-1047",
                    "customer_language": Language.ENGLISH,
                    "rider_language": Language.TAMIL,
                }
            ),
            transcript="From the bus stop, turn left at the red gate. Go straight past the temple. Stop opposite the medical shop.",
        ),
        *SCENARIOS,
    ]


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
    reply_to: Annotated[int | None, Form(gt=0)] = None,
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
            raise HTTPException(415, "Use WAV, MP3, WebM or MP4 audio")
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
        reply_to=reply_to,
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
