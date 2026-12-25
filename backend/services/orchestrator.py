"""Runs the delivery pipeline, owns every state transition, and broadcasts each change."""

import asyncio
import logging
import time
from collections import defaultdict
from typing import Any

from fastapi import WebSocket

import db
from models import Language, PipelineStage, SessionDetail, SessionStatus
from services.llm import clarify_cue, extract_landmarks
from services.stt import transcribe_audio
from services.translate import translate_cues
from services.tts import synthesize_cue
from services.voice_agent import initiate_outbound_call

logger = logging.getLogger(__name__)

CALLABLE_STATES = {
    SessionStatus.CREATED,
    SessionStatus.READY_FOR_RIDER,
    SessionStatus.NAVIGATING,
}
RIDER_STATES = {SessionStatus.READY_FOR_RIDER, SessionStatus.NAVIGATING}


class SessionNotFound(Exception):
    pass


class InvalidTransition(Exception):
    pass


# --- WebSocket broadcasting ---

connections: dict[str, set[WebSocket]] = defaultdict(set)


def add_connection(session_id: str, websocket: WebSocket) -> None:
    connections[session_id].add(websocket)


def remove_connection(session_id: str, websocket: WebSocket) -> None:
    connections[session_id].discard(websocket)
    if not connections[session_id]:
        del connections[session_id]


def session_message(session: dict[str, Any]) -> dict[str, Any]:
    return {"type": "session", "session": SessionDetail(**session).model_dump(mode="json")}


async def broadcast(session_id: str) -> dict[str, Any]:
    """Send the latest session to every listener and return it."""
    session = load(session_id)
    message = session_message(session)
    for websocket in list(connections.get(session_id, ())):
        try:
            await websocket.send_json(message)
        except Exception:  # The socket closed mid-send; its route handler removes it.
            logger.debug("Dropped a broadcast to a closed socket for session %s", session_id)
    return session


def load(session_id: str) -> dict[str, Any]:
    session = db.get_session(session_id)
    if session is None:
        raise SessionNotFound(session_id)
    return session


# --- Customer call pipeline ---


class StageTracker:
    """Records the status, output and timing of each pipeline stage in the session trace."""

    def __init__(self, session_id: str):
        self.session_id = session_id
        self.trace: dict[str, Any] = {}
        self.stage: PipelineStage | None = None
        self.started = 0.0

    async def start(self, stage: PipelineStage, status: SessionStatus) -> None:
        self.stage = stage
        self.started = time.perf_counter()
        self.trace[stage] = {"status": "running"}
        db.update_session(self.session_id, status=status, pipeline_stage=stage, trace=self.trace)
        await broadcast(self.session_id)

    async def finish(self, output: Any, status: str = "done") -> None:
        self.trace[self.stage] = {
            "status": status,
            "duration_ms": round((time.perf_counter() - self.started) * 1000),
            "output": output,
        }
        db.update_session(self.session_id, trace=self.trace)
        await broadcast(self.session_id)


async def run_pipeline(
    session_id: str,
    transcript: str | None = None,
    audio: bytes | None = None,
    filename: str = "",
    customer_language: Language | None = None,
    rider_language: Language | None = None,
) -> dict[str, Any]:
    """Call the customer and turn their directions into spoken cues for the rider."""
    session = load(session_id)
    if session["status"] not in CALLABLE_STATES:
        raise InvalidTransition(f"Cannot call the customer while the session is {session['status']}")

    customer_language = Language(customer_language or session["customer_language"])
    rider_language = Language(rider_language or session["rider_language"])
    tracker = StageTracker(session_id)
    try:
        # No await between the status check above and start()'s write, so a second
        # concurrent request always sees CALLING_CUSTOMER and is rejected.
        await tracker.start(PipelineStage.CALLING, SessionStatus.CALLING_CUSTOMER)
        call = await initiate_outbound_call(
            session["customer_phone"], session["customer_name"], customer_language
        )
        if call.status != "completed":
            raise RuntimeError(f"Customer call ended with status {call.status}")
        await tracker.finish(call.model_dump(mode="json"))

        await tracker.start(PipelineStage.STT, SessionStatus.CALLING_CUSTOMER)
        if audio is not None:
            speech = await transcribe_audio(audio, filename, customer_language)
            transcript = speech.transcript
            await tracker.finish(speech.model_dump(mode="json") | {"filename": filename})
        else:
            await tracker.finish(
                {"transcript": transcript, "note": "Typed transcript, STT not needed"}, "skipped"
            )

        await tracker.start(PipelineStage.LANDMARK_EXTRACTION, SessionStatus.EXTRACTING_LANDMARKS)
        extraction = await extract_landmarks(transcript)
        await tracker.finish(extraction.model_dump(mode="json"))

        await tracker.start(PipelineStage.TRANSLATION, SessionStatus.TRANSLATING_CUES)
        translation = await translate_cues(
            [landmark.cue for landmark in extraction.landmarks], rider_language
        )
        await tracker.finish(translation.model_dump(mode="json"))

        await tracker.start(PipelineStage.TTS, SessionStatus.TRANSLATING_CUES)
        clips = await asyncio.gather(
            *(synthesize_cue(text, rider_language) for text in translation.translated_cues)
        )
        await tracker.finish([clip.model_dump(mode="json") for clip in clips])
    except Exception as error:
        # Put the session back where it was so the call can be retried.
        tracker.trace[tracker.stage] = {"status": "error", "output": {"error": str(error)}}
        db.update_session(session_id, status=session["status"], trace=tracker.trace)
        db.log_event(session_id, "PIPELINE_FAILED", {"stage": tracker.stage, "error": str(error)})
        await broadcast(session_id)
        raise

    db.replace_cues(session_id, extraction.landmarks, translation.translated_cues, clips)
    tracker.trace[PipelineStage.READY] = {
        "status": "done",
        "duration_ms": 0,
        "output": {"cue_count": len(clips), "fallback_needed": extraction.fallback_needed},
    }
    db.log_event(
        session_id,
        "CALL_COMPLETED",
        {"duration_seconds": call.duration_seconds, "confidence": extraction.confidence},
    )
    db.update_session(
        session_id,
        status=SessionStatus.READY_FOR_RIDER,
        pipeline_stage=PipelineStage.READY,
        trace=tracker.trace,
        transcript=transcript,
        customer_language=customer_language,
        rider_language=rider_language,
        confidence=extraction.confidence,
        fallback_needed=extraction.fallback_needed,
        fallback_reason=extraction.fallback_reason,
        current_cue_index=0,
        call_duration_seconds=session["call_duration_seconds"] + call.duration_seconds,
    )
    return await broadcast(session_id)


# --- Rider playback ---


def load_for_rider(session_id: str) -> dict[str, Any]:
    session = load(session_id)
    if session["status"] not in RIDER_STATES:
        raise InvalidTransition(f"No cues to play while the session is {session['status']}")
    return session


def begin_navigation(session: dict[str, Any]) -> None:
    """The rider's first action moves the session to NAVIGATING."""
    if session["status"] == SessionStatus.READY_FOR_RIDER:
        db.log_event(session["id"], "NAVIGATION_STARTED")
        db.update_session(session["id"], status=SessionStatus.NAVIGATING)


async def start_navigation(session_id: str) -> dict[str, Any]:
    begin_navigation(load_for_rider(session_id))
    return await broadcast(session_id)


async def next_cue(session_id: str) -> dict[str, Any]:
    session = load_for_rider(session_id)
    index = session["current_cue_index"] + 1
    if index >= len(session["cues"]):
        raise InvalidTransition("Already at the last cue")
    begin_navigation(session)
    db.log_event(session_id, "CUE_ADVANCED", {"step": index + 1})
    db.update_session(session_id, current_cue_index=index)
    return await broadcast(session_id)


async def repeat_cue(session_id: str) -> dict[str, Any]:
    session = load_for_rider(session_id)
    begin_navigation(session)
    db.log_event(session_id, "CUE_REPEATED", {"step": session["current_cue_index"] + 1})
    db.update_session(session_id, repeat_count=session["repeat_count"] + 1)
    return await broadcast(session_id)


async def request_clarification(session_id: str) -> dict[str, Any]:
    """Call the customer again about the current landmark and replace the cue."""
    session = load_for_rider(session_id)
    index = session["current_cue_index"]
    cue = session["cues"][index]
    landmark = session["landmarks"][index]
    language = Language(session["rider_language"])

    begin_navigation(session)
    db.log_event(session_id, "CLARIFICATION_REQUESTED", {"step": index + 1})
    db.update_session(session_id, clarify_count=session["clarify_count"] + 1)
    await broadcast(session_id)

    call = await initiate_outbound_call(
        session["customer_phone"],
        session["customer_name"],
        Language(session["customer_language"]),
        missing_landmark=None if landmark["is_placeholder"] else landmark["name"],
    )
    english_text = await clarify_cue(landmark["name"], landmark["is_placeholder"])
    translation = await translate_cues([english_text], language)
    text = translation.translated_cues[0]
    clip = await synthesize_cue(text, language)

    db.update_cue(cue["id"], english_text, text, clip)
    db.log_event(
        session_id,
        "CUE_CLARIFIED",
        {"step": index + 1, "agent_prompt": call.agent_prompt, "cue": english_text},
    )
    # Reload: the rider may have used other buttons while the call was running.
    latest = load(session_id)
    db.update_session(
        session_id,
        call_duration_seconds=latest["call_duration_seconds"] + call.duration_seconds,
    )
    return await broadcast(session_id)


async def complete_session(session_id: str) -> dict[str, Any]:
    load_for_rider(session_id)
    db.log_event(session_id, "DELIVERED")
    db.update_session(session_id, status=SessionStatus.COMPLETED, completed_at=db.now())
    return await broadcast(session_id)
