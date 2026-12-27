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


class WrongInstruction(SarvamError):
    """The translation reversed or dropped an instruction. Rewording the cue can fix it."""


# Mayura has turned "stop" into "don't stop" in real Tamil, Hindi and Kannada responses.
# Cues are always positive, so any negative wording is wrong.
NEGATIVE_WORDS = {
    Language.HINDI: r"(?<!\S)(?:मत|नहीं|नही|ना|न)(?=[\s।.,!]|$)|बंद कर",
    Language.TAMIL: r"ாதீ|ாதே|வேண்டாம்|கூடாது|வேணாம்",
    Language.TELUGU: r"కండి|వద్దు|కూడదు",
    Language.KANNADA: r"ಬೇಡ|ಬ್ಯಾಡ|ಬಾರದು|ಕೂಡದು",
    Language.MALAYALAM: r"രുത്|വേണ്ട",
}


def check_not_negative(text: str, language: Language) -> None:
    pattern = NEGATIVE_WORDS.get(language)
    if pattern and re.search(pattern, text):
        raise WrongInstruction(
            f"{language.name.title()} translation added a negative instruction. "
            "Please review the route."
        )


def source_wordings(cue: str, language: Language) -> tuple[str, str]:
    """Return the wording Mayura translates most reliably, and another to try if it fails."""
    # "Go straight past X" can translate as "go through X" or "go from X".
    source = re.sub(
        r"^(?:go |continue )?straight past (.+?)[.]?$",
        r"Pass \1 and continue straight",
        cue.strip(),
        flags=re.I,
    )
    source = re.sub(
        r"\b(?:STOP|LEFT|RIGHT|STRAIGHT|PASS)\b", lambda match: match[0].lower(), source
    )
    source = source.rstrip(".!?") + "."
    if language != Language.TAMIL and re.match(r"stop\s", source, re.I):
        # "Stop opposite X" can translate as "do not stop" or "stop stopping". "Halt" does not.
        return f"Please halt {source[5:]}", f"Stop there, {source[5:]}"
    # Mayura can read lowercase "stop opposite ..." as a place name.
    return source[0].upper() + source[1:], f"Please {source[0].lower()}{source[1:]}"


def check_tamil_cue(cue: str, text: str) -> None:
    check_not_negative(text, Language.TAMIL)
    # "Bus stop" is a landmark. Only an imperative requires a stop verb.
    if re.match(r"^(?:please )?stop\b", cue.strip(), re.I) and not re.search(
        r"நிறுத்து|நிறுத்தவ|நிறுத்துங்க|நிற்க|நில்ல|ஸ்டாப் பண்ண", text
    ):
        raise WrongInstruction("Tamil translation omitted the stop instruction. Please retry confirmation.")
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
                check_not_negative(text, target_language)
                if target_language == Language.TAMIL:
                    check_tamil_cue(cue, text)
                return text

            async def translate(cue: str) -> str:
                source, alternative = source_wordings(cue, target_language)
                try:
                    return await request_translation(cue, source)
                except WrongInstruction:
                    return await request_translation(cue, alternative)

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
