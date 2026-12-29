from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator

MAX_CUE_WORDS = 16
LANDMARK_COUNT = 3


class Language(StrEnum):
    HINDI = "hi-IN"
    TAMIL = "ta-IN"
    ENGLISH = "en-IN"
    TELUGU = "te-IN"
    KANNADA = "kn-IN"
    MALAYALAM = "ml-IN"


class SessionStatus(StrEnum):
    CREATED = "CREATED"
    CALLING_CUSTOMER = "CALLING_CUSTOMER"
    EXTRACTING_LANDMARKS = "EXTRACTING_LANDMARKS"
    TRANSLATING_CUES = "TRANSLATING_CUES"
    AWAITING_VOICE_NOTE = "AWAITING_VOICE_NOTE"
    NEEDS_CLARIFICATION = "NEEDS_CLARIFICATION"
    AWAITING_CONFIRMATION = "AWAITING_CONFIRMATION"
    READY_FOR_RIDER = "READY_FOR_RIDER"
    NAVIGATING = "NAVIGATING"
    COMPLETED = "COMPLETED"
    # The delivery failed or was cancelled.
    CLOSED = "CLOSED"


class PipelineStage(StrEnum):
    """Finer-grained than SessionStatus; drives the frontend stepper."""

    CALLING = "CALLING"
    STT = "STT"
    LANDMARK_EXTRACTION = "LANDMARK_EXTRACTION"
    TRANSLATION = "TRANSLATION"
    TTS = "TTS"
    READY = "READY"


class CueAction(StrEnum):
    LEFT = "LEFT"
    RIGHT = "RIGHT"
    STRAIGHT = "STRAIGHT"
    BEHIND = "BEHIND"
    OPPOSITE = "OPPOSITE"
    NEAR = "NEAR"
    FIND = "FIND"
    PASS = "PASS"
    STOP = "STOP"


# --- Adapter contracts (services/*.py) ---


class CallResult(BaseModel):
    call_id: str
    # "unknown" means no outcome arrived in time, so the call may still be going on.
    status: Literal["completed", "no_answer", "busy", "failed", "unknown"]
    duration_seconds: int
    agent_prompt: str
    agent_closing: str
    transcript: str | None = None
    failure_reason: str | None = None
    provider: str


class CallTurn(BaseModel):
    role: str
    en_text: str | None = None


class CallOutcome(BaseModel):
    """The parts of Sarvam's instant outbound webhook that GaliGuide uses."""

    status: Literal["connected", "no_answer", "busy", "failed"]
    duration: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    failure_reason: str | None = None
    interaction_transcript: list[CallTurn] | None = None


class TranscriptResult(BaseModel):
    transcript: str
    language_code: Language
    confidence: float | None = Field(ge=0, le=1)
    provider: str


class ExtractedLandmark(BaseModel):
    name: str
    action: CueAction
    cue: str
    turn_number: int | None = Field(default=None, ge=1)
    destination_side: Literal["LEFT", "RIGHT"] | None = None
    evidence: str | None = None
    is_placeholder: bool = False

    @field_validator("cue")
    @classmethod
    def cue_must_be_short(cls, value: str) -> str:
        if not 1 <= len(value.split()) <= MAX_CUE_WORDS:
            raise ValueError(f"cue must be 1-{MAX_CUE_WORDS} words")
        return value


class ExtractionResult(BaseModel):
    landmarks: list[ExtractedLandmark] = Field(
        max_length=LANDMARK_COUNT
    )
    confidence: float = Field(ge=0, le=1)
    fallback_needed: bool
    fallback_reason: str | None = None
    is_ambiguous: bool = False
    follow_up_question: str | None = None
    readback: str | None = None
    provider: str


class TranslationResult(BaseModel):
    translated_cues: list[str]
    source_language: Language
    target_language: Language
    provider: str
    # Shown to dispatch. The cue is usable but a name or colour may have changed.
    warnings: list[str] = []


class AudioResult(BaseModel):
    content: bytes | None = Field(default=None, exclude=True, repr=False)
    audio_id: str
    audio_url: str | None = None
    language: Language
    speaker: str
    codec: str
    duration_ms: int
    provider: str


# --- API schemas ---

ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class SessionCreate(BaseModel):
    order_id: ShortText
    customer_name: ShortText
    customer_phone: Annotated[
        str, StringConstraints(strip_whitespace=True, pattern=r"^\+?[0-9][0-9 \-]{7,15}$")
    ]
    customer_language: Language
    call_consent: bool = False
    rider_name: ShortText
    rider_language: Language
    raw_address: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
    ]
    # Optional. Together they let every flat in one building share its cached cues.
    building_name: ShortText | None = None
    pin_code: Annotated[
        str, StringConstraints(strip_whitespace=True, pattern=r"^[1-9][0-9]{5}$")
    ] | None = None

    @field_validator("building_name", "pin_code", mode="before")
    @classmethod
    def blank_is_missing(cls, value: Any) -> Any:
        return None if isinstance(value, str) and not value.strip() else value


class LandmarkOut(BaseModel):
    position: int
    name: str
    action: CueAction
    is_placeholder: bool


class CueOut(BaseModel):
    id: int
    position: int
    english_text: str
    text: str
    language: Language
    audio: AudioResult
    clarified: bool


class EventOut(BaseModel):
    event_type: str
    detail: dict[str, Any]
    created_at: str


class SessionSummary(SessionCreate):
    customer_phone: str = Field(exclude=True)
    id: str
    status: SessionStatus
    confidence: float | None
    fallback_needed: bool
    fallback_reason: str | None
    follow_up_question: str | None
    pushback_count: int
    cache_hit: bool
    help_requested: bool
    # Noisy recordings in a row. Clean directions reset it.
    noisy_recordings: int
    # When the current directions were collected or served.
    light: Literal["day", "night"]
    current_cue_index: int
    repeat_count: int
    clarify_count: int
    call_duration_seconds: int
    # Increases on every write so clients can discard out-of-order updates.
    revision: int
    created_at: str
    updated_at: str
    completed_at: str | None
    # Directions first submitted, and cues ready to play. Drives the time-saved estimate.
    directions_started_at: str | None
    cues_ready_at: str | None


class VoiceNoteRequest(BaseModel):
    message: str
    # Missing in mock mode and for the sample phone numbers.
    whatsapp_url: str | None
    sms_url: str | None


class SessionDetail(SessionSummary):
    transcript: str | None
    pipeline_stage: PipelineStage | None
    trace: dict[str, Any]
    landmarks: list[LandmarkOut]
    cues: list[CueOut]
    events: list[EventOut]
    voice_note: VoiceNoteRequest | None = None
    driver_call_phone: str | None = None


class CurrentCue(BaseModel):
    session_id: str
    status: SessionStatus
    step: int
    total_steps: int
    is_last: bool
    cue: CueOut


class VoiceCommand(BaseModel):
    command: Literal["next", "repeat", "help"] | None


class LanguagePair(BaseModel):
    customer_language: Language
    rider_language: Language
    count: int


class Metrics(BaseModel):
    total_sessions: int
    deliveries_navigated: int
    avg_minutes_saved: float
    cue_repeat_count: int
    cue_repeat_rate: float
    clarify_count: int
    languages_covered: list[Language]
    language_pairs: list[LanguagePair]


class Scenario(BaseModel):
    id: str
    title: str
    description: str
    session: SessionCreate
    transcript: str
    # Start by calling the customer instead of submitting the transcript.
    dial: bool = False
