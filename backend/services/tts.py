import asyncio
import base64
import io
import wave
from uuid import uuid4

from config import settings
from services.sarvam import client, SarvamError
from models import AudioResult, Language


SPEAKERS = {
    Language.HINDI: "simran_hi_assistant",
    Language.ENGLISH: "simran_en_customer",
    Language.TAMIL: "vijay_ta_narration",
    Language.KANNADA: "chaitra_kn_conversation",
    Language.TELUGU: "pooja_te_conversation",
    Language.MALAYALAM: "shubh_enhi_ads",
}


async def synthesize_cue(text: str, language: Language) -> AudioResult:
    """Synthesize one cue. The mock returns metadata only; the browser speaks the text."""
    if not settings.use_mock_sarvam:
        async with client("Audio generation") as api:
            result = await api.text_to_speech.convert(
                text=text,
                model="bulbul:v4-flash",
                language_code=language.value,
                speaker=SPEAKERS[language],
                output_audio_codec="wav",
            )
            content = base64.b64decode(result.audios[0], validate=True)
            try:
                with wave.open(io.BytesIO(content)) as wav:
                    if not wav.getnframes() or not wav.getframerate():
                        raise wave.Error()
                    duration = round(1000 * wav.getnframes() / wav.getframerate())
            except (EOFError, wave.Error):
                raise SarvamError("Bulbul returned invalid WAV audio. Retry synthesis.") from None
            audio_id = uuid4().hex
            return AudioResult(
                audio_id=audio_id,
                audio_url=f"/api/audio/{audio_id}",
                content=content,
                language=language,
                speaker=SPEAKERS[language],
                codec="wav",
                duration_ms=duration,
                provider="bulbul:v4-flash",
            )

    await asyncio.sleep(settings.mock_latency_seconds)
    return AudioResult(
        audio_id=f"mock-audio-{uuid4().hex[:8]}",
        audio_url=None,
        language=language,
        speaker="mock-voice",
        codec="mp3",
        duration_ms=400 + 380 * len(text.split()),
        provider="mock",
    )
