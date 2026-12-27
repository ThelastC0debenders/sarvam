import asyncio
import re
from dataclasses import dataclass

from config import settings
from models import LANDMARK_COUNT, Language, CueAction, ExtractedLandmark, ExtractionResult
from services.route_draft import (
    FILLER_RIGHT,
    FOLLOW_UP_QUESTIONS,
    UNRESOLVED,
    extract_draft,
    missing_numbered_turn,
)
from utils.mock_data import (
    CLARIFY_TEMPLATE,
    COLOURS,
    CUE_TEMPLATES,
    EN,
    GENERIC_CLARIFICATION,
    LANDMARKS,
)
from utils.prompts import NIGHT_HINTS, NOISY_QUESTIONS


async def extract_landmarks(
    transcript: str,
    language: Language = EN,
    final_turn: bool = False,
    night: bool = False,
    noisy: bool = False,
) -> ExtractionResult:
    """Turn messy, code-mixed directions into exactly 3 landmarks with short English cues.

    Vague directions return one follow-up question, unless this is already the final turn.
    After dark, so do directions without a lit landmark.
    """
    if not settings.use_mock_sarvam:
        result = await extract_draft(transcript, language, final_turn, night, noisy)
        if night and result.follow_up_question == FOLLOW_UP_QUESTIONS[language]:
            # The standard question asks for a gate colour, which is no help after dark.
            result.follow_up_question = result.fallback_reason = NIGHT_HINTS[language]
        return result

    await asyncio.sleep(settings.mock_latency_seconds)
    result = _mock_extract(transcript)
    if result.is_ambiguous:
        if final_turn:
            result.fallback_reason = UNRESOLVED
        else:
            questions = NOISY_QUESTIONS if noisy else FOLLOW_UP_QUESTIONS
            result.follow_up_question = questions[language]
    elif night and not result.fallback_needed and not LIT_LANDMARK.search(transcript):
        # An ambiguous route can still be used, but is never saved as checked for night.
        result.is_ambiguous = True
        if not final_turn:
            result.fallback_needed = True
            result.fallback_reason = "No landmark that is lit after dark"
            result.follow_up_question = NIGHT_HINTS[language]
    return result


async def clarify_cue(landmark: str, is_placeholder: bool) -> str:
    """Return a new English cue for a rider who is still lost."""
    await asyncio.sleep(settings.mock_latency_seconds)
    return GENERIC_CLARIFICATION[EN] if is_placeholder else CLARIFY_TEMPLATE[EN].format(landmark)


# --- Mock extraction: keyword rules, not language understanding (no negation, for example) ---

LIT_LANDMARK = re.compile(
    r"\b(?:atm|street ?lights?|lights?|lamp|neon|lit|glowing|signal|petrol (?:pump|bunk)|hospital)\b",
    re.IGNORECASE,
)
CLAUSE_BREAK = re.compile(
    r"[.,;!?।\n]+|\b(?:and|then|aur|phir|uske baad|appuram|tarvata|aamele|pinne)\b",
    re.IGNORECASE,
)

# (action, side of the word its landmark sits on, words). English prepositions come before the
# landmark ("behind the temple"); Indian-language postpositions come after ("mandir ke peeche").
# Ordered by how useful the action is to a rider when one landmark has several.
ACTION_WORDS = [
    (CueAction.LEFT, "either", r"\b(?:left|baaye|baayein|baye|edam|edama|edakke)\b|बाएँ|बाएं|இடது|ఎడమ|ಎಡ|ഇടത്"),
    (CueAction.RIGHT, "either", r"\b(?:right|daaye|daayein|daye|valadhu|kudi|balakke)\b|दाएँ|दाएं|வலது|కుడి|ಬಲ|വലത്"),
    (CueAction.STRAIGHT, "after", r"\b(?:past|cross)\b"),
    (CueAction.STRAIGHT, "before", r"\b(?:thaandi|thandi|daati|kazhinju)\b"),
    (CueAction.STRAIGHT, "either", r"\b(?:straight|seedha|seedhe|nera|nere)\b|सीधे|सीधा|நேரா|నేరుగా|ನೇರ|നേരെ"),
    (CueAction.BEHIND, "after", r"\bbehind\b"),
    (CueAction.BEHIND, "before", r"\b(?:peeche|piche|pinnadi|venuka|hinde|pinnil)\b|पीछे|பின்|వెనుక|ಹಿಂದೆ|പിന്നിൽ"),
    (CueAction.OPPOSITE, "after", r"\b(?:opposite|in front of)\b"),
    (CueAction.OPPOSITE, "before", r"\b(?:saamne|samne|ethirla|edurige|eduru|eduruga|ethire)\b|सामने|எதிர|ఎదురు|ಎದುರು|എതിർ"),
    (CueAction.NEAR, "after", r"\b(?:near|next to|beside)\b"),
    (CueAction.NEAR, "before", r"\b(?:paas|bagal|pakkathula|pakkana|daggara|hattira|aduthu)\b|पास|அருகில்|దగ్గర|ಹತ್ತಿರ|അടുത്ത്"),
]


def _word_pattern(words: list[str]) -> str:
    # Longest first so "medical store" wins over "medical". \b only suits Latin script.
    ordered = sorted(set(words), key=len, reverse=True)
    return "|".join(rf"\b{re.escape(w)}\b" if w.isascii() else re.escape(w) for w in ordered)


def _lookup(vocabulary: dict[str, dict]) -> dict[str, str]:
    """Map every alias and translation (lower-cased) back to its English name."""
    words = {}
    for english, entry in vocabulary.items():
        translations = [value for key, value in entry.items() if key != "aliases"]
        for word in [english, *entry["aliases"], *translations]:
            words[word.lower()] = english
    return words


LANDMARK_LOOKUP = _lookup(LANDMARKS)
COLOUR_LOOKUP = _lookup(COLOURS)
LANDMARK_PATTERN = re.compile(_word_pattern(list(LANDMARK_LOOKUP)), re.IGNORECASE)
COLOUR_BEFORE_LANDMARK = re.compile(
    rf"({_word_pattern(list(COLOUR_LOOKUP))})\s+(?:(?:colour|color|rang)\s+)?(?:(?:ka|ki|ke|wala|wali)\s+)?$",
    re.IGNORECASE,
)


@dataclass
class Mention:
    noun: str
    colour: str | None
    start: int
    end: int
    action: CueAction | None = None

    @property
    def name(self) -> str:
        return f"{self.colour} {self.noun}" if self.colour else self.noun

    @property
    def score(self) -> int:
        return (2 if self.action else 0) + (1 if self.colour else 0)


def _find_mentions(clause: str) -> list[Mention]:
    mentions = []
    for match in LANDMARK_PATTERN.finditer(clause):
        colour = COLOUR_BEFORE_LANDMARK.search(clause[: match.start()])
        mentions.append(
            Mention(
                noun=LANDMARK_LOOKUP[match.group().lower()],
                colour=COLOUR_LOOKUP[colour.group(1).lower()] if colour else None,
                start=match.start(),
                end=match.end(),
            )
        )
    return mentions


def _assign_actions(clause: str, mentions: list[Mention], previous: Mention | None) -> None:
    for action, side, pattern in ACTION_WORDS:
        for word in re.finditer(pattern, clause, re.IGNORECASE):
            if not mentions:
                # "Red gate dikhega, wahan se left lena": the turn belongs to the last landmark.
                if previous and previous.action is None:
                    previous.action = action
                continue
            candidates = [
                (max(m.start - word.end(), word.start() - m.end), m)
                for m in mentions
                if m.action is None
                and (side != "after" or m.start >= word.end())
                and (side != "before" or m.end <= word.start())
            ]
            if candidates:
                min(candidates, key=lambda pair: pair[0])[1].action = action


def _merge(found: list[Mention], mention: Mention) -> None:
    """Add a mention, folding a repeat ("... white fountain. Behind the fountain") into the first."""
    for existing in found:
        same_colour = None in (existing.colour, mention.colour) or existing.colour == mention.colour
        if existing.noun == mention.noun and same_colour:
            existing.colour = existing.colour or mention.colour
            existing.action = existing.action or mention.action
            return
    found.append(mention)


def _mock_extract(transcript: str) -> ExtractionResult:
    found: list[Mention] = []
    previous = None
    for clause in CLAUSE_BREAK.split(FILLER_RIGHT.sub("", transcript)):
        mentions = _find_mentions(clause)
        _assign_actions(clause, mentions, previous)
        for mention in mentions:
            _merge(found, mention)
        if found and mentions:
            previous = found[-1]

    # Keep the 3 most specific landmarks, in the order the customer said them.
    best = sorted(found, key=lambda m: m.score, reverse=True)[:LANDMARK_COUNT]
    chosen = [mention for mention in found if any(mention is b for b in best)]

    landmarks = [
        ExtractedLandmark(
            name=mention.name,
            action=mention.action or CueAction.FIND,
            cue=CUE_TEMPLATES[mention.action or CueAction.FIND][EN].format(mention.name),
        )
        for mention in chosen
    ]
    detailed = sum(1 for mention in chosen if mention.score > 0)
    confidence = round(min(0.3 + 0.15 * len(chosen) + 0.07 * detailed, 0.96), 2)
    reason = None
    ambiguous = False
    if missing_numbered_turn(transcript, landmarks):
        reason = "Demo mode cannot verify numbered turns. Use Sarvam mode for this route."
    elif len(chosen) < LANDMARK_COUNT:
        reason = f"Found {len(chosen)} of {LANDMARK_COUNT} landmarks"
        ambiguous = True
    elif confidence < settings.confidence_threshold:
        reason = "The landmarks have no directions or distinguishing details"
        ambiguous = True
    return ExtractionResult(
        landmarks=landmarks,
        confidence=confidence,
        fallback_needed=reason is not None,
        fallback_reason=reason,
        is_ambiguous=ambiguous,
        provider="mock",
    )
