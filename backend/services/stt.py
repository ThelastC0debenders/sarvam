import asyncio

from config import settings
from models import Language, TranscriptResult
from utils.mock_data import STT_SAMPLES


async def transcribe_audio(audio: bytes, filename: str, language: Language) -> TranscriptResult:
    """Transcribe customer speech. The mock ignores the audio and returns a sample transcript."""
    if not audio:
        raise ValueError("Audio file is empty")

    if not settings.use_mock_sarvam:
        # TODO: Plug in Sarvam Saaras v4
        # SDK: AsyncSarvamAI(api_subscription_key=settings.sarvam_api_key).speech_to_text.transcribe(...)
        # POST https://api.sarvam.ai/speech-to-text  (multipart/form-data)
        # Header: api-subscription-key: settings.sarvam_api_key
        # Form: file=(filename, audio), model="saaras:v4", mode="codemix", language_code=language
        # Response: {"request_id", "transcript", "language_code", "language_probability", ...}
        # Map language_probability -> confidence.
        raise NotImplementedError("Sarvam speech-to-text adapter is not implemented yet")

    await asyncio.sleep(settings.mock_latency_seconds)
    return TranscriptResult(
        transcript=STT_SAMPLES[language],
        language_code=language,
        confidence=0.93,
        provider="mock",
    )
