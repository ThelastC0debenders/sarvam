"""Runs the delivery pipeline, owns every state transition, and broadcasts each change."""

import asyncio
import logging
import re
import time
from collections import defaultdict
from typing import Any

from fastapi import WebSocket

import db
from config import settings
from services.sarvam import SarvamError
from models import (
    CueAction,
    ExtractedLandmark,
    ExtractionResult,
    LANDMARK_COUNT,
    MAX_CUE_WORDS,
    Language,
    PipelineStage,
    SessionCreate,
    SessionDetail,
    SessionStatus,
)
from services import delivery, landmark_cache
from services.contact import international, reachable_number, voice_note
from services.commands import Command, parse_command
from services.light import period
from services.llm import clarify_cue, extract_landmarks
from services.stt import NoSpeech, transcribe_audio
from services.translate import translate_cues, translate_text
from services.tts import synthesize_cue
from services.voice_agent import (
    calls_configured,
    dial_customer,
    opening_prompt,
    simulate_call,
)

logger = logging.getLogger(__name__)

DRAFT_STATES = {SessionStatus.NEEDS_CLARIFICATION, SessionStatus.AWAITING_CONFIRMATION}
# The customer may still answer the open question, by voice note if calls were missed.
REPLY_STATES = DRAFT_STATES | {SessionStatus.AWAITING_VOICE_NOTE}
DIAL_STATES = REPLY_STATES | {SessionStatus.CREATED}
CALLABLE_STATES = DIAL_STATES | {SessionStatus.READY_FOR_RIDER}
RIDER_STATES = {SessionStatus.READY_FOR_RIDER, SessionStatus.NAVIGATING}
# One question per set of directions, so a customer is never asked in a loop.
MAX_FOLLOW_UPS = 1
MAX_CALL_ATTEMPTS = 2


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
    if session.get("delivery_id"):
        await delivery.notify()
    for websocket in list(connections.get(session_id, ())):
        try:
            await websocket.send_json(message)
        except Exception:  # The socket closed mid-send; its route handler removes it.
            logger.debug("Dropped a broadcast to a closed socket for session %s", session_id)
    return session


def _fallback_extraction(transcript: str) -> ExtractionResult:
    """Turn any non-empty call transcript into 3 usable cues when strict extraction falls back."""
    parts = [p.strip() for p in re.split(r"[.!?\n]+", transcript) if p.strip()]
    if not parts:
        parts = [transcript.strip()]
    while len(parts) < LANDMARK_COUNT:
        parts.append(parts[-1])
    if len(parts) > LANDMARK_COUNT:
        parts = [parts[0], parts[1], ". ".join(parts[2:])]
    actions = (CueAction.PASS, CueAction.PASS, CueAction.STOP)
    landmarks = [
        ExtractedLandmark(
            position=i + 1,
            name=part[:40],
            action=actions[i],
            # The last part often ends with what to tell security, so keep its end.
            cue=" ".join(part.split()[-MAX_CUE_WORDS:] if i == 2 else part.split()[:MAX_CUE_WORDS]),
            is_placeholder=True,
        )
        for i, part in enumerate(parts)
    ]
    return ExtractionResult(
        landmarks=landmarks,
        confidence=0.6,
        fallback_needed=False,
        is_ambiguous=True,
        provider="transcript-fallback",
    )


def load(session_id: str) -> dict[str, Any]:
    session = db.get_session(session_id)
    if session is None:
        raise SessionNotFound(session_id)
    driver_phone = (
        international(session["customer_phone"])
        if session["clarify_count"] >= 1 and reachable_number(session["customer_phone"])
        else None
    )
    return session | {"voice_note": voice_note(session), "driver_call_phone": driver_phone}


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

    async def progress(self, output: Any) -> None:
        """Show what a long stage is doing while it runs."""
        self.trace[self.stage] = {"status": "running", "output": output}
        db.update_session(self.session_id, trace=self.trace)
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
        directions_started_at=session["directions_started_at"],
        cues_ready_at=session["cues_ready_at"],
    )
    db.log_event(session["id"], "PIPELINE_FAILED", {"stage": tracker.stage, "error": reason})


def start_session(data: SessionCreate) -> tuple[dict[str, Any], ExtractionResult | None]:
    """Create a session. A cached route is returned for serve_cached_route to prepare."""
    return prepare_session(db.create_session(data))


def prepare_session(session_id: str) -> tuple[dict[str, Any], ExtractionResult | None]:
    session = load(session_id)
    route = landmark_cache.find(session)
    if route is None:
        return session, None
    # Claim the session now so nobody starts a customer call while the audio is prepared.
    skipped = {"status": "skipped", "output": {"source": "landmark_cache"}}
    db.update_session(
        session["id"],
        status=SessionStatus.TRANSLATING_CUES,
        cache_hit=True,
        directions_started_at=db.now(),
        trace={
            PipelineStage.CALLING: skipped,
            PipelineStage.STT: skipped,
            PipelineStage.LANDMARK_EXTRACTION: {
                "status": "skipped",
                "output": route.model_dump(mode="json"),
            },
        },
    )
    return load(session["id"]), route


async def serve_cached_route(session: dict[str, Any], route: ExtractionResult) -> None:
    """Translate and voice a cached route. On failure the normal customer flow takes over."""
    session_id = session["id"]
    tracker = StageTracker(session_id)
    tracker.trace = dict(session["trace"])
    try:
        await publish(
            session,
            tracker,
            route,
            None,
            Language(session["customer_language"]),
            Language(session["rider_language"]),
            0,
            cache_hit=True,
        )
    except Exception as error:
        logger.warning("Cached route failed for session %s: %s", session_id, type(error).__name__)
        fresh = {"status": SessionStatus.CREATED, "pipeline_stage": None, "trace": {}}
        restore(session | fresh | {"directions_started_at": None}, tracker, error)
        db.update_session(session_id, cache_hit=False)
        await broadcast(session_id)
    else:
        landmark_cache.count_hit(session)


# --- Automatic last-mile activation ---

# asyncio keeps only weak references to tasks, so hold them until they finish.
last_mile_tasks: set[asyncio.Task[None]] = set()


def schedule_accept_call(session_id: str) -> None:
    """Start a consented customer call as soon as the rider accepts so cues are ready early."""
    task = asyncio.create_task(begin_on_accept(session_id))
    last_mile_tasks.add(task)
    task.add_done_callback(last_mile_tasks.discard)


async def begin_on_accept(session_id: str) -> None:
    """Check cached landmarks or call the consented customer right after accept."""
    try:
        if load(session_id)["status"] != SessionStatus.CREATED:
            return
        db.update_session(session_id, light=period())
        session, route = prepare_session(session_id)
        if route:
            await serve_cached_route(session, route)
        elif (
            session.get("call_consent")
            and (settings.use_mock_sarvam or calls_configured())
            and reachable_number(session["customer_phone"])
        ):
            claimed = await claim_call(session_id)
            await broadcast(session_id)
            await call_customer(claimed)
            await request_directions(session_id)
        await broadcast(session_id)
    except Exception as error:
        logger.warning("Accept preparation failed for session %s: %s", session_id, type(error).__name__)


async def activate_due() -> None:
    """Start guidance for every rider who has just come within the activation radius."""
    claimed = delivery.claim_due()
    for session_id in claimed:
        task = asyncio.create_task(begin_last_mile(session_id))
        last_mile_tasks.add(task)
        task.add_done_callback(last_mile_tasks.discard)
    if claimed:
        await delivery.notify()


async def begin_last_mile(session_id: str) -> None:
    """Use confirmed directions if there are any. Otherwise ask the customer for them."""
    try:
        db.log_event(session_id, "LAST_MILE_STARTED")
        # Directions shared early are already prepared or on their way.
        if load(session_id)["status"] == SessionStatus.CREATED:
            # It may have become dark since the rider accepted.
            db.update_session(session_id, light=period())
            session, route = prepare_session(session_id)
            if route:
                await serve_cached_route(session, route)
            elif session.get("call_consent") and (settings.use_mock_sarvam or calls_configured()) and reachable_number(session["customer_phone"]):
                claimed = await claim_call(session_id)
                await broadcast(session_id)
                await call_customer(claimed)
                await request_directions(session_id)
            else:
                await request_directions(session_id)
        await broadcast(session_id)
    except Exception as error:
        logger.warning("Last mile failed for session %s: %s", session_id, type(error).__name__)


async def request_directions(session_id: str) -> None:
    """Send the spoken question to the customer's app. This never dials a phone."""
    session = load(session_id)
    if session["status"] not in (SessionStatus.CREATED, SessionStatus.AWAITING_VOICE_NOTE):
        return
    language = Language(session["customer_language"])
    prompt = opening_prompt(session["customer_name"], language, session["light"])
    audio_url = None
    try:
        clip = await asyncio.wait_for(synthesize_cue(prompt, language), 8)
        if clip.content:
            db.save_audio(session_id, clip)
            audio_url = clip.audio_url
    except Exception as error:  # The app still shows the question and can read it aloud.
        logger.warning("No voice for the request in %s: %s", session_id, type(error).__name__)
    if load(session_id)["status"] in (SessionStatus.CREATED, SessionStatus.AWAITING_VOICE_NOTE):
        db.log_event(
            session_id, "DIRECTIONS_REQUESTED", {"prompt": prompt, "audio_url": audio_url}
        )


async def claim_call(session_id: str) -> dict[str, Any]:
    """Reserve the session for a call and return it as it was, ready for call_customer."""
    session = load(session_id)
    if session["status"] not in DIAL_STATES:
        raise InvalidTransition(f"Cannot call the customer while {session['status']}")
    if not session.get("call_consent") and (session.get("delivery_id") or not settings.use_mock_sarvam):
        raise InvalidTransition("Customer has not consented to a call.")
    if not settings.use_mock_sarvam:
        if not calls_configured():
            raise InvalidTransition("Calls are not set up. Add the VOICE_AGENT values to backend/.env.")
        if not reachable_number(session["customer_phone"]):
            raise InvalidTransition(
                "This is a sample number or has no country code, so it will not be called."
            )
    # Claim it before responding so a second click cannot place a second call.
    session["light"] = period()
    db.update_session(
        session_id,
        status=SessionStatus.CALLING_CUSTOMER,
        pipeline_stage=PipelineStage.CALLING,
        light=session["light"],
        trace={PipelineStage.CALLING: {"status": "running"}},
    )
    return session


async def call_customer(session: dict[str, Any]) -> None:
    """Call, retry once, then ask for a voice note. Runs in the background after claim_call."""
    session_id = session["id"]
    language = Language(session["customer_language"])
    phone = international(session["customer_phone"]) or session["customer_phone"]
    question = session["follow_up_question"]
    prompt = question or opening_prompt(session["customer_name"], language, session["light"])
    wait = settings.call_retry_seconds
    if settings.use_mock_sarvam:
        wait = min(wait, settings.mock_latency_seconds * 8)  # Nobody watches a demo for 45 seconds.

    tracker = StageTracker(session_id)
    attempts: list[dict[str, Any]] = []
    try:
        await tracker.start(PipelineStage.CALLING, SessionStatus.CALLING_CUSTOMER)
        while True:
            call = await dial_customer(phone, session["customer_name"], language, prompt)
            attempt = call.model_dump(mode="json", include={"status", "failure_reason"})
            attempts.append(attempt)
            db.log_event(session_id, "CALL_ATTEMPTED", attempt | {"attempt": len(attempts)})
            # After an unknown outcome the first call may still be going on, so never dial again.
            if call.status in ("completed", "unknown") or len(attempts) == MAX_CALL_ATTEMPTS:
                break
            await tracker.progress({"attempts": attempts, "retry_in_seconds": round(wait)})
            await asyncio.sleep(wait)
            await tracker.progress({"attempts": attempts})

        if call.status != "completed":
            await tracker.finish({"attempts": attempts}, "error")
            db.log_event(session_id, "VOICE_NOTE_REQUESTED")
            db.update_session(
                session_id, status=SessionStatus.AWAITING_VOICE_NOTE, pipeline_stage=None
            )
            await broadcast(session_id)
            return
        await tracker.finish(call.model_dump(mode="json") | {"attempts": attempts})
    except Exception as error:
        logger.warning("Call failed for session %s: %s", session_id, type(error).__name__)
        restore(session, tracker, error)
        await broadcast(session_id)
        return

    try:
        await process_directions(
            session,
            tracker,
            transcript=call.transcript,
            reply=bool(question),
            seconds=call.duration_seconds,
        )
    except Exception as error:
        # process_directions has restored the session. Keep the customer's words for a retry.
        logger.warning("Call directions failed for %s: %s", session_id, type(error).__name__)
        words = f"{session['transcript']}\n{call.transcript}" if question else call.transcript
        db.update_session(session_id, transcript=words)
        await broadcast(session_id)


async def run_pipeline(
    session_id: str,
    transcript: str | None = None,
    audio: bytes | None = None,
    filename: str = "",
    customer_language: Language | None = None,
    rider_language: Language | None = None,
    reply_to: int | None = None,
    snr_db: float | None = None,
) -> dict[str, Any]:
    """Collect typed or recorded directions. This endpoint never dials a phone."""
    session = load(session_id)
    # A rider who asked for help is stationary, so dispatch may re-ask the customer.
    waiting_for_help = (
        session["status"] == SessionStatus.NAVIGATING and session["help_requested"]
    )
    if session["status"] not in CALLABLE_STATES and not waiting_for_help:
        raise InvalidTransition(f"Cannot replace directions while {session['status']}")
    if reply_to is not None and (
        session["revision"] != reply_to or session["status"] not in REPLY_STATES
    ):
        raise InvalidTransition("Those directions have changed. Review the current draft.")

    return await process_directions(
        session | {"light": period()},
        StageTracker(session_id),
        transcript=transcript,
        audio=audio,
        filename=filename,
        customer_language=customer_language,
        rider_language=rider_language,
        reply=reply_to is not None,
        snr_db=snr_db,
    )


async def process_directions(
    session: dict[str, Any],
    tracker: StageTracker,
    transcript: str | None = None,
    audio: bytes | None = None,
    filename: str = "",
    customer_language: Language | None = None,
    rider_language: Language | None = None,
    reply: bool = False,
    snr_db: float | None = None,
    seconds: int = 0,
) -> dict[str, Any]:
    """Turn directions into a draft or a ready route. `seconds` is set after a real or mock call."""
    session_id = session["id"]
    customer_language = Language(customer_language or session["customer_language"])
    rider_language = Language(rider_language or session["rider_language"])
    follow_ups = session["pushback_count"] if reply else 0
    called = PipelineStage.CALLING in tracker.trace
    noisy = audio is not None and snr_db is not None and snr_db < settings.min_snr_db
    noisy_recordings = session["noisy_recordings"] + 1 if noisy else 0
    try:
        started = session["directions_started_at"] if reply else None
        db.update_session(
            session_id,
            directions_started_at=started or db.now(),
            cues_ready_at=None,
            light=session["light"],
        )
        if not called:
            await tracker.start(PipelineStage.CALLING, SessionStatus.CALLING_CUSTOMER)
            if session["status"] == SessionStatus.AWAITING_VOICE_NOTE:
                await tracker.finish({"source": "voice_note" if audio else "text"}, "skipped")
            elif settings.use_mock_sarvam:
                call = await simulate_call(
                    session["customer_name"], customer_language, light=session["light"]
                )
                seconds = call.duration_seconds
                await tracker.finish(call.model_dump(mode="json"))
            else:
                await tracker.finish({"source": "recording" if audio else "text"}, "skipped")

        await tracker.start(PipelineStage.STT, SessionStatus.CALLING_CUSTOMER)
        if audio is not None:
            speech = await transcribe_audio(audio, filename, customer_language, noisy)
            transcript = speech.transcript
            await tracker.finish(
                speech.model_dump(mode="json") | {"snr_db": snr_db, "noisy": noisy}
            )
        else:
            await tracker.finish({"transcript": transcript}, "skipped")
        if reply and session["transcript"]:
            transcript = f"{session['transcript']}\n{transcript}"
        if not transcript or len(transcript) > 4000:
            raise InvalidTransition("Please provide a fresh description under 4000 characters.")

        await tracker.start(PipelineStage.LANDMARK_EXTRACTION, SessionStatus.EXTRACTING_LANDMARKS)
        extraction = await extract_landmarks(
            transcript,
            customer_language,
            final_turn=called or follow_ups >= MAX_FOLLOW_UPS,
            night=session["light"] == "night",
            noisy=noisy,
        )
        await tracker.finish(extraction.model_dump(mode="json"))
        if called and extraction.fallback_needed:
            extraction = _fallback_extraction(transcript)
        if extraction.fallback_needed or (not settings.use_mock_sarvam and not called):
            status = (
                SessionStatus.NEEDS_CLARIFICATION
                if extraction.fallback_needed
                else SessionStatus.AWAITING_CONFIRMATION
            )
            if extraction.follow_up_question:
                follow_ups += 1
                db.log_event(
                    session_id, "FOLLOW_UP_ASKED", {"question": extraction.follow_up_question}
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
                follow_up_question=extraction.follow_up_question,
                pushback_count=follow_ups,
                cache_hit=False,
                help_requested=False,
                noisy_recordings=noisy_recordings,
                current_cue_index=0,
                # A mock call is counted once its cues are published.
                call_duration_seconds=session["call_duration_seconds"]
                + (seconds if called else 0),
            )
            return await broadcast(session_id)

        return await publish(
            session,
            tracker,
            extraction,
            transcript,
            customer_language,
            rider_language,
            seconds,
            # Nobody reviews a phone call's cues, so one bad translation must not lose them all.
            keep_unverified=called,
        )
    except Exception as error:
        restore(session, tracker, error)
        if noisy or isinstance(error, NoSpeech):
            db.update_session(session_id, noisy_recordings=session["noisy_recordings"] + 1)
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
    transcript: str | None,
    customer_language: Language,
    rider_language: Language,
    seconds: int,
    cache_hit: bool = False,
    keep_unverified: bool = False,
) -> dict[str, Any]:
    if extraction.fallback_needed or len(extraction.landmarks) != LANDMARK_COUNT:
        raise InvalidTransition("The route needs clarification.")
    session_id = session["id"]
    await tracker.start(PipelineStage.TRANSLATION, SessionStatus.TRANSLATING_CUES)
    translation = await translate_cues(
        [item.cue for item in extraction.landmarks],
        rider_language,
        keep_unverified=keep_unverified,
    )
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
    if cache_hit:
        db.log_event(session_id, "CACHED_ROUTE_SERVED")
    else:
        mock_event = "MOCK_CALL_COMPLETED" if seconds else "MOCK_ROUTE_READY"
        db.log_event(session_id, mock_event if settings.use_mock_sarvam else "ROUTE_CONFIRMED")
        if not extraction.is_ambiguous:
            landmark_cache.save(session, extraction, customer_language)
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
        follow_up_question=None,
        cache_hit=cache_hit,
        help_requested=False,
        noisy_recordings=0,
        cues_ready_at=db.now(),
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
        if session.get("delivery_id"):
            delivery.resume_held(session["id"])


async def start_navigation(session_id: str) -> dict[str, Any]:
    begin_navigation(load_for_rider(session_id))
    return await broadcast(session_id)


async def next_cue(session_id: str) -> dict[str, Any]:
    session = load_for_rider(session_id)
    if session["help_requested"]:
        raise InvalidTransition("Find the landmark first, then continue.")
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
    """Pause the rider and alert dispatch. Mock mode also simulates re-asking the customer."""
    session = load_for_rider(session_id)
    if session["help_requested"]:
        return session
    index = session["current_cue_index"]
    cue = session["cues"][index]
    landmark = session["landmarks"][index]
    language = Language(session["rider_language"])

    begin_navigation(session)
    # These cues have just failed a rider, so the next delivery must ask the customer.
    landmark_cache.forget(session)
    db.log_event(session_id, "CLARIFICATION_REQUESTED", {"step": index + 1})
    db.update_session(
        session_id, clarify_count=session["clarify_count"] + 1, help_requested=True
    )
    alerted = await broadcast(session_id)
    if not settings.use_mock_sarvam or cue["audio"]["provider"] != "mock":
        return alerted  # No live phone line: dispatch re-asks the customer for directions.

    call = await simulate_call(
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
        help_requested=False,
    )
    return await broadcast(session_id)


async def prepare_doubt_call(
    session_id: str, audio: bytes, filename: str
) -> tuple[dict[str, Any], str]:
    """Transcribe a rider's spoken doubt and reserve the session for one AI follow-up call."""
    session = load_for_rider(session_id)
    if session["clarify_count"] >= 1:
        raise InvalidTransition(
            "You have already used your AI doubt call. Please call the customer directly."
        )
    if not session.get("call_consent") and (session.get("delivery_id") or not settings.use_mock_sarvam):
        raise InvalidTransition("Customer has not consented to a call.")
    if not settings.use_mock_sarvam:
        if not calls_configured():
            raise InvalidTransition("Calls are not set up. Add the VOICE_AGENT values to backend/.env.")
        if not reachable_number(session["customer_phone"]):
            raise InvalidTransition(
                "This is a sample number or has no country code, so it will not be called."
            )

    rider_language = Language(session["rider_language"])
    customer_language = Language(session["customer_language"])
    speech = await transcribe_audio(audio, filename, rider_language)
    doubt = speech.transcript.strip()
    if not doubt:
        raise InvalidTransition("Could not hear your doubt. Please speak clearly and try again.")

    if rider_language != customer_language:
        prompt = await translate_text(doubt, rider_language, customer_language)
    else:
        prompt = doubt

    db.log_event(session_id, "DOUBT_CALL_REQUESTED", {"doubt": doubt})
    db.update_session(
        session_id,
        clarify_count=session["clarify_count"] + 1,
        status=SessionStatus.CALLING_CUSTOMER,
        pipeline_stage=PipelineStage.CALLING,
        help_requested=False,
    )
    return session, prompt


async def run_doubt_call(session: dict[str, Any], prompt: str) -> None:
    """Place one AI doubt call with the rider's spoken question and add the answer to the current cue."""
    session_id = session["id"]
    customer_language = Language(session["customer_language"])
    phone = international(session["customer_phone"]) or session["customer_phone"]
    tracker = StageTracker(session_id)
    tracker.trace = dict(session["trace"])
    try:
        await tracker.start(PipelineStage.CALLING, SessionStatus.CALLING_CUSTOMER)
        call = await dial_customer(phone, session["customer_name"], customer_language, prompt)
        attempt = call.model_dump(mode="json", include={"status", "failure_reason"})
        db.log_event(session_id, "CALL_ATTEMPTED", attempt | {"attempt": 1, "doubt_call": True})
        if call.status != "completed" or not call.transcript:
            await tracker.finish({"attempts": [attempt]}, "error")
            db.update_session(
                session_id,
                status=session["status"],
                pipeline_stage=session["pipeline_stage"],
                help_requested=False,
            )
            await broadcast(session_id)
            return
        await tracker.finish(call.model_dump(mode="json") | {"attempts": [attempt]})
    except Exception as error:
        logger.warning("Doubt call failed for session %s: %s", session_id, type(error).__name__)
        restore(session, tracker, error)
        await broadcast(session_id)
        return

    try:
        await add_doubt_answer(session, call.transcript, call.duration_seconds)
    except Exception as error:
        logger.warning("Doubt call cues failed for %s: %s", session_id, type(error).__name__)
        restore(session, tracker, error)
    await broadcast(session_id)


async def add_doubt_answer(session: dict[str, Any], answer: str, seconds: int) -> None:
    """Keep the three checked cues and the rider's place, and add what the customer just said."""
    session_id = session["id"]
    language = Language(session["rider_language"])
    cue = session["cues"][session["current_cue_index"]]
    note = f"The customer says: {answer.strip()[:300]}"
    try:
        spoken = await translate_text(note, Language.ENGLISH, language)
    except SarvamError:
        spoken = note  # English is better than losing the answer to the only doubt call.
    text = f"{cue['text'].rstrip(' .')}. {spoken}"
    clip = await synthesize_cue(text, language)
    db.update_cue(cue["id"], f"{cue['english_text'].rstrip(' .')}. {note}", text, clip)
    # The saved directions were not enough for this rider, so the next order must ask again.
    landmark_cache.forget(session)
    db.log_event(session_id, "DOUBT_ANSWERED", {"step": session["current_cue_index"] + 1})
    db.update_session(
        session_id,
        status=session["status"],
        pipeline_stage=session["pipeline_stage"],
        transcript=f"{session['transcript']}\n{answer}",
        call_duration_seconds=session["call_duration_seconds"] + seconds,
        help_requested=False,
    )


async def resume_navigation(session_id: str) -> dict[str, Any]:
    """The rider found the landmark, so continue from the same cue."""
    session = load_for_rider(session_id)
    if session["help_requested"]:
        db.log_event(session_id, "HELP_RESOLVED", {"step": session["current_cue_index"] + 1})
        db.update_session(session_id, help_requested=False)
    return await broadcast(session_id)


async def recognise_command(session_id: str, audio: bytes, filename: str) -> Command | None:
    """Recognise a spoken command. The rider's device then acts on it like a button press."""
    session = load(session_id)
    if session["status"] != SessionStatus.NAVIGATING:
        raise InvalidTransition("Voice commands work only while navigating.")
    if settings.use_mock_sarvam:
        raise InvalidTransition("Voice commands need Sarvam mode. Use the buttons or keys.")
    try:
        speech = await transcribe_audio(audio, filename, Language(session["rider_language"]))
    except NoSpeech:
        return None
    return parse_command(speech.transcript)


async def complete_session(session_id: str) -> dict[str, Any]:
    load_for_rider(session_id)
    if delivery.finish_linked(session_id):
        return await broadcast(session_id)
    db.log_event(session_id, "DELIVERED")
    db.update_session(
        session_id,
        status=SessionStatus.COMPLETED,
        completed_at=db.now(),
        help_requested=False,
    )
    return await broadcast(session_id)
