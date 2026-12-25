import asyncio
from uuid import uuid4

from config import settings
from models import AudioResult, Language


async def synthesize_cue(text: str, language: Language) -> AudioResult:
    """Synthesize one cue. The mock returns metadata only; the browser speaks the text."""
    if not settings.use_mock_sarvam:
        # TODO: Plug in Sarvam Bulbul v4 Flash
        # SDK: AsyncSarvamAI(api_subscription_key=settings.sarvam_api_key).text_to_speech.convert(...)
        # POST https://api.sarvam.ai/text-to-speech
        # Header: api-subscription-key: settings.sarvam_api_key
        # JSON: {
        #   "text": text, "language_code": language, "model": "bulbul:v4-flash",
        #   "speaker": <a v4-flash voice that suits the language, see the Voices guide>,
        #   "output_audio_codec": "mp3"
        # }
        # Response: {"request_id", "audios": ["<base64 audio>"]}
        # Decode audios[0], store it, and return its public address as audio_url.
        raise NotImplementedError("Sarvam text-to-speech adapter is not implemented yet")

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
