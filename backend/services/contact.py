"""Prepare a voice-note request for a customer who could not be reached or heard."""

import re
from typing import Any
from urllib.parse import quote

from config import settings
from models import Language, SessionStatus
from utils.mock_data import SCENARIOS
from utils.prompts import NIGHT_HINTS, VOICE_NOTE_PROMPTS

# After this many noisy recordings in a row, stop asking the customer to repeat.
NOISY_LIMIT = 2


def international(phone: str) -> str | None:
    """'+91 90000-00001' or '090000 00001' -> '+919000000001'. None if the country is unclear."""
    digits = re.sub(r"\D", "", phone)
    if phone.strip().startswith("+"):
        return "+" + digits
    digits = digits.removeprefix("0")
    if len(digits) == 10:
        return "+91" + digits
    return "+" + digits if len(digits) == 12 and digits.startswith("91") else None


# The sample numbers may belong to real people, so nothing may ever contact them.
DEMO_PHONES = {international(scenario.session.customer_phone) for scenario in SCENARIOS}


def reachable_number(phone: str) -> str | None:
    number = international(phone)
    return None if number in DEMO_PHONES else number


def voice_note(session: dict[str, Any]) -> dict[str, Any] | None:
    """The message to send, with links that open it in WhatsApp or SMS. Dispatch presses send."""
    too_noisy = session["noisy_recordings"] >= NOISY_LIMIT and session["status"] in (
        SessionStatus.CREATED,
        SessionStatus.NEEDS_CLARIFICATION,
    )
    if session["status"] != SessionStatus.AWAITING_VOICE_NOTE and not too_noisy:
        return None

    language = Language(session["customer_language"])
    parts = [VOICE_NOTE_PROMPTS[language].format(name=session["customer_name"])]
    if session["follow_up_question"]:
        parts.append(session["follow_up_question"])
    if session["light"] == "night" and NIGHT_HINTS[language] not in parts:
        parts.append(NIGHT_HINTS[language])
    message = "\n".join(parts)

    number = None if settings.use_mock_sarvam or session.get("delivery_id") else reachable_number(session["customer_phone"])
    return {
        "message": message,
        "whatsapp_url": number and f"https://wa.me/{number[1:]}?text={quote(message)}",
        "sms_url": number and f"sms:{number}?body={quote(message)}",
    }
