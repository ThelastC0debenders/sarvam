"""Match a short rider utterance to a playback command."""

from typing import Literal

from services.route_draft import normalize

Command = Literal["next", "repeat", "help"]

# Longer speech is conversation or street noise, not a command.
MAX_COMMAND_WORDS = 6

# Loanwords appear in each script because speech-to-text may write English words natively.
# Have native speakers review these before a road test.
PHRASES: dict[Command, tuple[str, ...]] = {
    "help": (
        "help", "help me", "not here", "i am lost", "i'm lost", "can't find it", "cannot find it",
        "मदद", "हेल्प", "यहाँ नहीं है", "यहां नहीं है", "नहीं मिल रहा", "madad", "yahan nahi hai", "nahi mil raha",
        "உதவி", "ஹெல்ப்", "இங்க இல்ல", "இங்கே இல்லை", "udhavi", "inga illa",
        "సహాయం", "హెల్ప్", "ఇక్కడ లేదు", "ikkada ledu",
        "ಸಹಾಯ", "ಹೆಲ್ಪ್", "ಇಲ್ಲಿ ಇಲ್ಲ", "illi illa",
        "സഹായം", "ഹെൽപ്പ്", "ഇവിടെ ഇല്ല", "ivide illa",
    ),
    "repeat": (
        "repeat", "again", "say again",
        "फिर से", "दोबारा", "रिपीट", "phir se", "dobara",
        "மறுபடியும்", "திரும்ப சொல்லு", "திரும்ப சொல்லுங்க", "ரிப்பீட்", "marupadiyum",
        "మళ్ళీ", "మళ్లీ", "రిపీట్", "malli",
        "ಮತ್ತೊಮ್ಮೆ", "ಮತ್ತೆ", "ರಿಪೀಟ್", "mattomme",
        "വീണ്ടും", "റിപ്പീറ്റ്", "veendum",
    ),
    "next": (
        "next", "passed it", "found it",
        "आगे", "अगला", "नेक्स्ट", "aage", "agla",
        "அடுத்தது", "அடுத்து", "நெக்ஸ்ட்", "aduthathu",
        "తర్వాత", "తరువాత", "నెక్స్ట్", "tarvata",
        "ಮುಂದೆ", "ಮುಂದಿನದು", "ನೆಕ್ಸ್ಟ್", "munde",
        "അടുത്തത്", "നെക്സ്റ്റ്", "aduthathu",
    ),
}
NEGATIONS = {"not", "no", "don't", "dont", "haven't", "नहीं", "मत", "nahi", "mat"}


def parse_command(text: str) -> Command | None:
    """Return the one clear command, or None so an unclear phrase never moves the rider on."""
    spoken = normalize(text)
    words = spoken.split()
    if not 0 < len(words) <= MAX_COMMAND_WORDS:
        return None
    matches = [
        command
        for command, phrases in PHRASES.items()
        if any(f" {normalize(phrase)} " in f" {spoken} " for phrase in phrases)
    ]
    # "Not here" is a request for help. Any other negated command is unclear.
    if len(matches) != 1:
        return None
    negated = any(f" {normalize(word)} " in f" {spoken} " for word in NEGATIONS)
    return None if negated and matches[0] != "help" else matches[0]
