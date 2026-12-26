import asyncio
import re

from config import settings
from services.sarvam import client, SarvamError
from models import Language, TranslationResult
from utils.mock_data import (
    CLARIFY_TEMPLATE,
    CUE_TEMPLATES,
    EN,
    GENERIC_CLARIFICATION,
    GENERIC_CUES,
    localise_landmark,
)


class MissingStop(SarvamError):
    """The translated arrival instruction has no stop verb."""


def check_tamil_cue(cue: str, text: str) -> None:
    # The translation API has turned "Stop" into "don't stop" in real responses.
    if re.search(r"ாதீ|ாதே|வேண்டாம்|கூடாது|வேணாம்", text):
        raise SarvamError(
            "Tamil translation added a negative instruction. Please review the route."
        )
    # "Bus stop" is a landmark. Only an imperative requires a stop verb.
    if re.match(r"^(?:please )?stop\b", cue.strip(), re.I) and not re.search(
        r"நிறுத்து|நிறுத்தவ|நிறுத்துங்க|நிற்க|நில்ல|ஸ்டாப் பண்ண", text
    ):
        raise MissingStop("Tamil translation omitted the stop instruction. Please retry confirmation.")
    for word, pattern in (
        ("left", "இடது|இடப்ப|லெஃப்ட்|லெப்ட்"),
        ("right", "வலது|வலப்ப|ரைட்"),
        ("opposite", "எதிர"),
        ("past", "கடந்து|தாண்டி|பிறகு"),
        ("second", "இரண்டா|ரெண்டா|2வது|2-வது"),
    ):
        if re.search(rf"\b{word}\b", cue, re.I) and not re.search(pattern, text):
            raise SarvamError(
                f"Tamil translation could not verify “{word}”. Review the directions."
            )


async def translate_cues(
    cues: list[str], target_language: Language, source_language: Language = EN
) -> TranslationResult:
    """Translate cues in order. The result always has one translation per input cue."""
    if not settings.use_mock_sarvam:
        if source_language == target_language:
            return TranslationResult(
                translated_cues=cues,
                source_language=source_language,
                target_language=target_language,
                provider="identity",
            )
        async with client("Translation") as api:

            async def request_translation(cue: str, source: str) -> str:
                result = await api.text.translate(
                    input=source,
                    source_language_code=source_language.value,
                    target_language_code=target_language.value,
                    model="mayura:v1",
                    mode="formal" if target_language == Language.TAMIL else "modern-colloquial",
                    output_script="fully-native",
                    numerals_format="international",
                )
                text = result.translated_text.strip()
                if not text or re.findall(r"\d+", cue) != re.findall(r"\d+", text):
                    raise SarvamError("Translation lost a number or cue. Review the directions.")
                if target_language == Language.TAMIL:
                    check_tamil_cue(cue, text)
                return text

            async def translate(cue: str) -> str:
                if target_language != Language.TAMIL:
                    return await request_translation(cue, cue)
                # "Go straight past X" can translate as "go through X".
                source = re.sub(
                    r"^(?:go |continue )?straight past (.+?)[.]?$",
                    r"Pass \1 and continue straight",
                    cue.strip(),
                    flags=re.I,
                )
                # Mayura can read lowercase "stop opposite ..." as a place name.
                if re.match(r"^stop\s", source, re.I):
                    source = "Stop" + source[4:].rstrip(".!?") + "."
                    try:
                        return await request_translation(cue, source)
                    except MissingStop:
                        source = "Please stop" + source[4:]
                return await request_translation(cue, source)

            translated = await asyncio.gather(*(translate(cue) for cue in cues))
            return TranslationResult(
                translated_cues=translated,
                source_language=source_language,
                target_language=target_language,
                provider="mayura:v1",
            )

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
