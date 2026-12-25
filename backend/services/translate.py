import asyncio
import re

from config import settings
from models import Language, TranslationResult
from utils.mock_data import (
    CLARIFY_TEMPLATE,
    CUE_TEMPLATES,
    EN,
    GENERIC_CLARIFICATION,
    GENERIC_CUES,
    localise_landmark,
)


async def translate_cues(
    cues: list[str], target_language: Language, source_language: Language = EN
) -> TranslationResult:
    """Translate cues in order. The result always has one translation per input cue."""
    if not settings.use_mock_sarvam:
        # TODO: Plug in Sarvam Mayura / Translate
        # SDK: AsyncSarvamAI(api_subscription_key=settings.sarvam_api_key).text.translate(...)
        # POST https://api.sarvam.ai/translate  (one request per cue; asyncio.gather them)
        # Header: api-subscription-key: settings.sarvam_api_key
        # JSON: {
        #   "input": cue, "source_language_code": source_language,
        #   "target_language_code": target_language, "model": "mayura:v1",
        #   "mode": "modern-colloquial", "output_script": "fully-native"
        # }
        # Response: {"request_id", "translated_text", "source_language_code"}
        # Skip the call when source and target match.
        raise NotImplementedError("Sarvam translation adapter is not implemented yet")

    await asyncio.sleep(settings.mock_latency_seconds)
    return TranslationResult(
        translated_cues=[_mock_translate(cue, target_language) for cue in cues],
        source_language=source_language,
        target_language=target_language,
        provider="mock",
    )


def _mock_translate(cue: str, language: Language) -> str:
    if language == EN:
        return cue
    for phrase in [*GENERIC_CUES, GENERIC_CLARIFICATION]:
        if cue == phrase[EN]:
            return phrase[language]
    for template in [*CUE_TEMPLATES.values(), CLARIFY_TEMPLATE]:
        match = re.fullmatch(re.escape(template[EN]).replace(r"\{\}", "(.+)"), cue)
        if match:
            return template[language].format(localise_landmark(match.group(1), language))
    raise ValueError(f"The mock translator does not know this cue: {cue!r}")
