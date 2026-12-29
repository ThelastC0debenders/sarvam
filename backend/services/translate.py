import asyncio
import re
import unicodedata

from config import settings
from services.names import lock_names, restore_names
from services.route_draft import FILLER_RIGHT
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


class LostName(WrongInstruction):
    """The translation dropped or repeated a locked name."""


# How each colour may appear in a translation, including the English word in native script.
COLOUR_WORDS = {
    "red": {
        Language.HINDI: "लाल|रेड", Language.TAMIL: "சிவப்பு|சிகப்பு|சிவந்த|ரெட்",
        Language.TELUGU: "ఎరుపు|ఎర్ర|రెడ్", Language.KANNADA: "ಕೆಂಪು|ರೆಡ್",
        Language.MALAYALAM: "ചുവന്ന|ചുവപ്പ|റെഡ്",
    },
    "blue": {
        Language.HINDI: "नील|ब्लू", Language.TAMIL: "நீல|ப்ளூ|புளூ",
        Language.TELUGU: "నీల|బ్లూ", Language.KANNADA: "ನೀಲಿ|ಬ್ಲೂ",
        Language.MALAYALAM: "നീല|ബ്ലൂ",
    },
    "green": {
        Language.HINDI: "हरे|हरी|हरा|ग्रीन", Language.TAMIL: "பச்சை|கிரீன்",
        Language.TELUGU: "పచ్చ|గ్రీన్", Language.KANNADA: "ಹಸಿರು|ಗ್ರೀನ್",
        Language.MALAYALAM: "പച്ച|ഗ്രീൻ",
    },
    "yellow": {
        Language.HINDI: "पील|येलो|यलो", Language.TAMIL: "மஞ்சள்|யெல்லோ",
        Language.TELUGU: "పసుపు|ఎల్లో|యెల్లో", Language.KANNADA: "ಹಳದಿ|ಯೆಲ್ಲೋ",
        Language.MALAYALAM: "മഞ്ഞ|യെല്ലോ",
    },
    "white": {
        Language.HINDI: "सफ़?ेद|व्हाइट", Language.TAMIL: "வெள்ளை|வைட்|ஒயிட்",
        Language.TELUGU: "తెల్ల|తెలుపు|వైట్", Language.KANNADA: "ಬಿಳಿ|ವೈಟ್",
        Language.MALAYALAM: "വെള്ള|വെളുത്ത|വൈറ്റ്",
    },
    "black": {
        Language.HINDI: "काल|ब्लैक", Language.TAMIL: "கருப்பு|கறுப்பு|பிளாக்|ப்ளாக்",
        Language.TELUGU: "నల్ల|నలుపు|బ్లాక్", Language.KANNADA: "ಕಪ್ಪು|ಬ್ಲ್ಯಾಕ್|ಬ್ಲಾಕ್",
        Language.MALAYALAM: "കറുത്ത|കറുപ്പ|ബ്ലാക്ക്",
    },
}


def colour_warnings(cue: str, text: str, language: Language) -> list[str]:
    """Colours that cannot be seen in the translation. Only a warning: the list has gaps."""
    text = unicodedata.normalize("NFC", text)
    return [
        f"Check the colour “{colour}” in the {language.name.title()} cue."
        for colour, words in COLOUR_WORDS.items()
        if re.search(rf"\b{colour}\b", cue, re.I)
        and not re.search(unicodedata.normalize("NFC", words[language]), text)
    ]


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


# How each side and turn number may appear, including the English word in native script.
# Tamil has its own checks below. Have native speakers review these.
DIRECTION_WORDS = {
    Language.HINDI: {
        "left": r"(?<![ऀ-ॿ])बा[ँं]?(?:ए[ँं]?|ई[ँं]|य[ेी][ँं]?|या[ँं])(?![ऀ-ॿ])|लेफ़?्ट|उल्?टे हाथ",
        "right": r"(?<![ऀ-ॿ])दा[ँं]?(?:ए[ँं]?|ई[ँं]|य[ेी][ँं]?|या[ँं])(?![ऀ-ॿ])|दाहिन|राइट|सीधे हाथ",
        "first": "पहल|फ़?र्स्ट",
        "second": "दूसर|सेकंड|सेकेंड",
        "third": "तीसर|थर्ड",
        "fourth": "चौथ|फ़?ोर्थ",
        "fifth": "पाँचव|पांचव|फ़?िफ़?्थ",
    },
    Language.TELUGU: {
        "left": "ఎడమ|లెఫ్ట్",
        "right": r"(?<![ఀ-౿])కుడి|రైట్",
        "first": "మొదటి|ఫస్ట్",
        "second": "రెండవ|రెండో|సెకండ్",
        "third": "మూడవ|మూడో|థర్డ్",
        "fourth": "నాలుగవ|నాలుగో|ఫోర్త్",
        "fifth": "ఐదవ|ఐదో|ఫిఫ్త్",
    },
    Language.KANNADA: {
        "left": r"(?<![ಀ-೿])ಎಡ|ಲೆಫ್ಟ್",
        # Not the start of "bulb".
        "right": r"(?<![ಀ-೿])ಬಲ(?!್)|ರೈಟ್",
        "first": "ಮೊದಲ|ಫಸ್ಟ್",
        "second": "ಎರಡನ|ಸೆಕೆಂಡ್",
        "third": "ಮೂರನ|ಥರ್ಡ್",
        "fourth": "ನಾಲ್ಕನ|ಫೋರ್ತ್",
        "fifth": "ಐದನ|ಫಿಫ್ತ್",
    },
    Language.MALAYALAM: {
        "left": "ഇടത|ലെഫ്റ്റ്",
        "right": "വലത|റൈറ്റ്",
        "first": "ആദ്യ|ഒന്നാ|ഫസ്റ്റ്",
        "second": "രണ്ടാ|സെക്കൻഡ്|സെക്കന്റ്",
        "third": "മൂന്നാ|തേർഡ്",
        "fourth": "നാലാ|ഫോർത്ത്",
        "fifth": "അഞ്ചാ|ഫിഫ്ത്ത്",
    },
}


def sides_in(cue: str) -> set[str]:
    return set(re.findall(r"\b(left|right)\b", FILLER_RIGHT.sub("", cue).casefold()))


def check_directions(cue: str, text: str, language: Language) -> None:
    """Block a translation that lost or flipped a side, or changed which turn to take."""
    text = unicodedata.normalize("NFC", text)
    sides = sides_in(cue)
    for word, pattern in DIRECTION_WORDS.get(language, {}).items():
        found = re.search(unicodedata.normalize("NFC", pattern), text)
        expected = word in sides or (
            word not in ("left", "right") and re.search(rf"\b{word}\b", cue, re.I)
        )
        if expected and not found:
            raise WrongInstruction(
                f"{language.name.title()} translation could not verify “{word}”. "
                "Review the directions."
            )
        if found and word in ("left", "right") and not expected:
            raise WrongInstruction(
                f"{language.name.title()} translation added “{word}”. Review the directions."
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
    if match := re.match(r"(?:go |continue )?(straight )?past (.+)\.$", cue.strip().rstrip(".") + ".", re.I):
        # Mayura can turn "past X" into "through X" in Tamil. "After crossing X" keeps it.
        onward = "go straight" if match[1] else "keep going"
        return source[0].upper() + source[1:], f"After crossing {match[2]}, {onward}."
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
            raise WrongInstruction(
                f"Tamil translation could not verify “{word}”. Review the directions."
            )


async def translate_text(
    text: str, source_language: Language, target_language: Language
) -> str:
    """Translate free-form text (such as a rider's spoken doubt) without cue-direction rules."""
    if source_language == target_language or settings.use_mock_sarvam:
        return text
    async with client("Translation") as api:
        result = await api.text.translate(
            input=text,
            source_language_code=source_language.value,
            target_language_code=target_language.value,
            model="mayura:v1",
            mode="formal" if target_language == Language.TAMIL else "modern-colloquial",
            output_script="fully-native",
            numerals_format="international",
        )
        return result.translated_text.strip() or text


async def translate_cues(
    cues: list[str],
    target_language: Language,
    source_language: Language = EN,
    keep_unverified: bool = False,
) -> TranslationResult:
    """Translate cues in order. The result always has one translation per input cue.

    With `keep_unverified`, a cue whose translation fails the checks stays in the source language.
    """
    if not settings.use_mock_sarvam:
        if source_language == target_language:
            return TranslationResult(
                translated_cues=cues,
                source_language=source_language,
                target_language=target_language,
                provider="identity",
            )
        async with client("Translation") as api:

            async def request_translation(cue: str, source: str, names: dict[str, str]) -> str:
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
                numbers = re.findall(r"\d+", text)
                # Word order differs between languages, so names may legitimately swap places.
                if sorted(n for n in numbers if n in names) != sorted(names):
                    raise LostName("Translation lost a shop or building name.")
                if not text or [n for n in re.findall(r"\d+", cue) if n not in names] != [
                    n for n in numbers if n not in names
                ]:
                    raise SarvamError("Translation lost a number or cue. Review the directions.")
                check_not_negative(text, target_language)
                check_directions(cue, text, target_language)
                if target_language == Language.TAMIL:
                    check_tamil_cue(cue, text)
                return text

            async def translate(cue: str, names: dict[str, str]) -> str:
                source, alternative = source_wordings(cue, target_language)
                try:
                    return await request_translation(cue, source, names)
                except WrongInstruction:
                    return await request_translation(cue, alternative, names)

            async def translate_locked(cue: str) -> tuple[str, list[str]]:
                locked, names = lock_names(cue)
                try:
                    text = await translate(locked, names)
                    warnings = colour_warnings(locked, text, target_language)
                    if len(sides_in(locked)) == 2:
                        warnings.append(
                            "This cue has both a left and a right. Check they are not swapped."
                        )
                    return restore_names(text, names), warnings
                except LostName:
                    text = await translate(cue, {})
                    listed = ", ".join(f"“{name}”" for name in names.values())
                    return text, [
                        f"Could not keep {listed} word for word. Listen before the rider starts.",
                        *colour_warnings(locked, text, target_language),
                    ]

            async def translate_or_keep(cue: str) -> tuple[str, list[str]]:
                try:
                    return await translate_locked(cue)
                except SarvamError as error:
                    if not keep_unverified:
                        raise
                    return cue, [f"Kept “{cue}” untranslated. {error}"]

            translated = await asyncio.gather(*(translate_or_keep(cue) for cue in cues))
            return TranslationResult(
                translated_cues=[text for text, _ in translated],
                warnings=[warning for _, warnings in translated for warning in warnings],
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
