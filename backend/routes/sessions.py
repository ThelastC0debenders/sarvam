from pathlib import Path
from typing import Annotated, Any

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Body,
    File,
    Form,
    HTTPException,
    Response,
    UploadFile,
)

import db
from config import settings
from services.sarvam import configured
from services.voice_agent import calls_configured, receive_outcome
from models import (
    CallOutcome,
    CurrentCue,
    Language,
    Metrics,
    Scenario,
    SessionCreate,
    SessionDetail,
    SessionSummary,
    VoiceCommand,
)
from services import orchestrator
from utils.mock_data import SCENARIOS

router = APIRouter(prefix="/api")

# WhatsApp voice notes arrive as .ogg or .opus.
AUDIO_EXTENSIONS = {".wav", ".mp3", ".webm", ".mp4", ".m4a", ".ogg", ".opus"}
MAX_AUDIO_BYTES = 10 * 1024 * 1024


# Handlers are async on purpose: they share one event loop, which keeps the
# read-check-write steps in the orchestrator free of races.


@router.get("/mode")
async def mode() -> dict[str, bool | int | float]:
    return {
        "mock": settings.use_mock_sarvam,
        "configured": configured(),
        "baseline_call_seconds": settings.baseline_call_seconds,
        "calls": settings.use_mock_sarvam or calls_configured(),
        "min_snr_db": settings.min_snr_db,
    }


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
                update={
                    "order_id": "GG-1046",
                    "rider_language": Language.ENGLISH,
                    # Each sample needs its own address, or it would reuse another's cues.
                    "raw_address": "Flat 4, Kaveri Apartments, Adyar, Chennai",
                }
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
                    "raw_address": "Flat 9, Marina Residency, Mylapore, Chennai",
                }
            ),
            transcript="From the bus stop, turn left at the red gate. Go straight past the temple. Stop opposite the medical shop.",
        ),
        # Sample numbers are never dialled outside mock mode.
        *(scenario for scenario in SCENARIOS if not scenario.dial),
    ]


@router.post("/sessions", response_model=SessionDetail, status_code=201)
async def create_session(data: SessionCreate, background: BackgroundTasks) -> Any:
    """A cached address returns with cache_hit set and prepares its cues in the background."""
    session, route = orchestrator.start_session(data)
    if route:
        background.add_task(orchestrator.serve_cached_route, session, route)
    return session


@router.get("/sessions", response_model=list[SessionSummary])
async def list_sessions() -> Any:
    return db.list_sessions()


@router.get("/sessions/{session_id}", response_model=SessionDetail)
async def get_session(session_id: str) -> Any:
    return orchestrator.load(session_id)


async def read_audio(audio: UploadFile) -> tuple[bytes, str]:
    filename = audio.filename or ""
    if Path(filename).suffix.lower() not in AUDIO_EXTENSIONS:
        raise HTTPException(415, "Use WAV, MP3, WebM, MP4, M4A or OGG audio")
    data = await audio.read(MAX_AUDIO_BYTES + 1)
    if not data:
        raise HTTPException(422, "Audio file is empty")
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "Audio file is larger than 10 MB")
    return data, filename


@router.post("/sessions/{session_id}/call", response_model=SessionDetail, status_code=202)
async def call_customer(session_id: str, background: BackgroundTasks) -> Any:
    """Phone the customer. Progress and the outcome arrive as session updates."""
    session = await orchestrator.claim_call(session_id)
    background.add_task(orchestrator.call_customer, session)
    return await orchestrator.broadcast(session_id)


@router.post("/webhooks/calls/{token}", status_code=204)
async def call_outcome(token: str, outcome: CallOutcome) -> None:
    """Sarvam posts here when a call ends. The token is new for every call and works once."""
    if not receive_outcome(token, outcome):
        raise HTTPException(404, "No call is waiting for this outcome")


@router.post("/sessions/{session_id}/simulate-call", response_model=SessionDetail)
async def simulate_call(
    session_id: str,
    transcript: Annotated[str | None, Form(max_length=4000)] = None,
    audio: Annotated[UploadFile | None, File()] = None,
    customer_language: Annotated[Language | None, Form()] = None,
    rider_language: Annotated[Language | None, Form()] = None,
    reply_to: Annotated[int | None, Form(gt=0)] = None,
    snr_db: Annotated[float | None, Form(ge=0, le=100, allow_inf_nan=False)] = None,
) -> Any:
    """Send either `transcript` or `audio` as multipart form data."""
    transcript = (transcript or "").strip() or None
    if (transcript is None) == (audio is None):
        raise HTTPException(422, "Send either a transcript or an audio file")

    audio_bytes = None
    filename = ""
    if audio is not None:
        audio_bytes, filename = await read_audio(audio)

    return await orchestrator.run_pipeline(
        session_id,
        transcript=transcript,
        audio=audio_bytes,
        filename=filename,
        customer_language=customer_language,
        rider_language=rider_language,
        reply_to=reply_to,
        snr_db=snr_db,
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


@router.post("/sessions/{session_id}/doubt-call", response_model=SessionDetail, status_code=202)
async def doubt_call(
    session_id: str,
    background: BackgroundTasks,
    audio: Annotated[UploadFile, File()],
) -> Any:
    """Record a rider's spoken doubt and place one AI follow-up call to the customer."""
    data, filename = await read_audio(audio)
    session, prompt = await orchestrator.prepare_doubt_call(session_id, data, filename)
    background.add_task(orchestrator.run_doubt_call, session, prompt)
    return await orchestrator.broadcast(session_id)


@router.post("/sessions/{session_id}/resume", response_model=SessionDetail)
async def resume_navigation(session_id: str) -> Any:
    return await orchestrator.resume_navigation(session_id)


@router.post("/sessions/{session_id}/voice-command", response_model=VoiceCommand)
async def voice_command(session_id: str, audio: Annotated[UploadFile, File()]) -> Any:
    data, filename = await read_audio(audio)
    return {"command": await orchestrator.recognise_command(session_id, data, filename)}


@router.post("/sessions/{session_id}/complete", response_model=SessionDetail)
async def complete_session(session_id: str) -> Any:
    return await orchestrator.complete_session(session_id)


@router.get("/metrics", response_model=Metrics)
async def get_metrics() -> Any:
    return db.get_metrics()
