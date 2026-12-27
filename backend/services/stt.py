import asyncio

from config import settings
from services.sarvam import client, SarvamError
from models import Language, TranscriptResult
from utils.mock_data import STT_SAMPLES


class NoSpeech(SarvamError):
    """The recording holds no recognisable words."""


async def transcribe_audio(
    audio: bytes, filename: str, language: Language, noisy: bool = False
) -> TranscriptResult:
    """Transcribe speech. The mock ignores the audio and returns a sample, cut short by noise."""
    if not audio:
        raise ValueError("Audio file is empty")

    if not settings.use_mock_sarvam:
        async with client("Transcription") as api:
            result = await api.speech_to_text.transcribe(
                file=(filename, audio),
                model="saaras:v4",
                mode="codemix",
                language_code=language.value,
            )
            if not result.transcript.strip():
                raise NoSpeech("No speech detected. Please record your directions again.")
            return TranscriptResult(
                transcript=result.transcript.strip(),
                language_code=language,
                confidence=result.language_probability,
                provider="saaras:v4",
            )

    await asyncio.sleep(settings.mock_latency_seconds)
    return TranscriptResult(
        transcript=STT_SAMPLES[language].split(". ")[0] if noisy else STT_SAMPLES[language],
        language_code=language,
        confidence=0.93,
        provider="mock",
    )
