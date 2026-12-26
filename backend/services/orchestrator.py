"""Runs the delivery pipeline, owns every state transition, and broadcasts each change."""

import asyncio
import logging
import time
from collections import defaultdict
from typing import Any

from fastapi import WebSocket

import db
from config import settings
from services.sarvam import SarvamError
from models import (
    ExtractionResult,
    LANDMARK_COUNT,
    Language,
    PipelineStage,
    SessionDetail,
    SessionStatus,
)
from services.llm import clarify_cue, extract_landmarks
from services.stt import transcribe_audio
from services.translate import translate_cues
from services.tts import synthesize_cue
from services.voice_agent import initiate_outbound_call

logger = logging.getLogger(__name__)

DRAFT_STATES = {SessionStatus.NEEDS_CLARIFICATION, SessionStatus.AWAITING_CONFIRMATION}
CALLABLE_STATES = DRAFT_STATES | {SessionStatus.CREATED, SessionStatus.READY_FOR_RIDER}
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


def restore(session: dict[str, Any], tracker: StageTracker, error: Exception) -> None:
    # Never send provider headers, source audio, or internal exceptions to the browser.
    reason = str(error) if isinstance(error, SarvamError) else "Processing failed. Please retry."
    db.update_session(
        session["id"],
        status=session["status"],
        pipeline_stage=session["pipeline_stage"],
        trace=session["trace"],
    )
    db.log_event(session["id"], "PIPELINE_FAILED", {"stage": tracker.stage, "error": reason})


async def run_pipeline(
    session_id: str,
    transcript: str | None = None,
    audio: bytes | None = None,
    filename: str = "",
    customer_language: Language | None = None,
    rider_language: Language | None = None,
    reply_to: int | None = None,
) -> dict[str, Any]:
    """Collect typed or recorded directions. This endpoint never dials a phone."""
    session = load(session_id)
    if session["status"] not in CALLABLE_STATES:
        raise InvalidTransition(f"Cannot replace directions while {session['status']}")
    if reply_to is not None and (
        session["revision"] != reply_to or session["status"] not in DRAFT_STATES
    ):
        raise InvalidTransition("Those directions have changed. Review the current draft.")

    customer_language = Language(customer_language or session["customer_language"])
    rider_language = Language(rider_language or session["rider_language"])
    tracker = StageTracker(session_id)
    try:
        await tracker.start(PipelineStage.CALLING, SessionStatus.CALLING_CUSTOMER)
        seconds = 0
        if settings.use_mock_sarvam:
            call = await initiate_outbound_call(
                session["customer_phone"], session["customer_name"], customer_language
            )
            seconds = call.duration_seconds
            await tracker.finish(call.model_dump(mode="json"))
        else:
            await tracker.finish({"source": "recording" if audio else "text"}, "skipped")

        await tracker.start(PipelineStage.STT, SessionStatus.CALLING_CUSTOMER)
        if audio is not None:
            speech = await transcribe_audio(audio, filename, customer_language)
            transcript = speech.transcript
            await tracker.finish(speech.model_dump(mode="json"))
        else:
            await tracker.finish({"transcript": transcript}, "skipped")
        if reply_to is not None:
            transcript = f"{session['transcript']}\n{transcript}"
        if not transcript or len(transcript) > 4000:
            raise InvalidTransition("Please provide a fresh description under 4000 characters.")

        await tracker.start(PipelineStage.LANDMARK_EXTRACTION, SessionStatus.EXTRACTING_LANDMARKS)
        extraction = await extract_landmarks(transcript, customer_language)
        await tracker.finish(extraction.model_dump(mode="json"))
        if extraction.fallback_needed or not settings.use_mock_sarvam:
            status = (
                SessionStatus.NEEDS_CLARIFICATION
                if extraction.fallback_needed
                else SessionStatus.AWAITING_CONFIRMATION
            )
            db.replace_cues(session_id, [], [], [])
            db.update_session(
                session_id,
                status=status,
                transcript=transcript,
                trace=tracker.trace,
                customer_language=customer_language,
                rider_language=rider_language,
                confidence=extraction.confidence,
                fallback_needed=extraction.fallback_needed,
                fallback_reason=extraction.fallback_reason,
                current_cue_index=0,
            )
            return await broadcast(session_id)

        return await publish(
            session, tracker, extraction, transcript, customer_language, rider_language, seconds
        )
    except Exception as error:
        restore(session, tracker, error)
        await broadcast(session_id)
        raise


async def confirm_route(session_id: str, revision: int) -> dict[str, Any]:
    session = load(session_id)
    if session["status"] != SessionStatus.AWAITING_CONFIRMATION or revision != session["revision"]:
        raise InvalidTransition("Review the latest directions before confirming.")
    if settings.use_mock_sarvam:
        raise InvalidTransition("Switch back to Sarvam mode to confirm this route.")
    tracker = StageTracker(session_id)
    tracker.trace = dict(session["trace"])
    extraction = ExtractionResult.model_validate(
        tracker.trace[PipelineStage.LANDMARK_EXTRACTION]["output"]
    )
    try:
        return await publish(
            session,
            tracker,
            extraction,
            session["transcript"],
            Language(session["customer_language"]),
            Language(session["rider_language"]),
            0,
        )
    except Exception as error:
        restore(session, tracker, error)
        await broadcast(session_id)
        raise


async def publish(
    session: dict[str, Any],
    tracker: StageTracker,
    extraction: ExtractionResult,
    transcript: str,
    customer_language: Language,
    rider_language: Language,
    seconds: int,
) -> dict[str, Any]:
    if extraction.fallback_needed or len(extraction.landmarks) != LANDMARK_COUNT:
        raise InvalidTransition("The route needs clarification.")
    session_id = session["id"]
    await tracker.start(PipelineStage.TRANSLATION, SessionStatus.TRANSLATING_CUES)
    translation = await translate_cues([item.cue for item in extraction.landmarks], rider_language)
    await tracker.finish(translation.model_dump(mode="json"))

    await tracker.start(PipelineStage.TTS, SessionStatus.TRANSLATING_CUES)
    clips = await asyncio.gather(
        *(synthesize_cue(text, rider_language) for text in translation.translated_cues)
    )
    await tracker.finish([clip.model_dump(mode="json") for clip in clips])
    db.replace_cues(session_id, extraction.landmarks, translation.translated_cues, clips)
    tracker.trace[PipelineStage.READY] = {
        "status": "done",
        "duration_ms": 0,
        "output": {"cue_count": len(clips)},
    }
    db.log_event(session_id, "MOCK_CALL_COMPLETED" if seconds else "ROUTE_CONFIRMED")
    db.update_session(
        session_id,
        status=SessionStatus.READY_FOR_RIDER,
        pipeline_stage=PipelineStage.READY,
        trace=tracker.trace,
        transcript=transcript,
        customer_language=customer_language,
        rider_language=rider_language,
        confidence=extraction.confidence,
        fallback_needed=False,
        fallback_reason=None,
        current_cue_index=0,
        call_duration_seconds=session["call_duration_seconds"] + seconds,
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
    if not settings.use_mock_sarvam or session["cues"][0]["audio"]["provider"] != "mock":
        raise InvalidTransition("Pause navigation and verify the last known landmark.")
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
