"""Reuse a customer-confirmed route for later deliveries to the same place."""

import re
from typing import Any

import db
from config import settings
from models import ExtractedLandmark, ExtractionResult, Language
from services.route_draft import normalize

PIN_CODE = re.compile(r"(?<!\d)[1-9]\d{5}(?!\d)")


def cache_key(session: dict[str, Any]) -> tuple[str, str, str, str]:
    """Identify a route as (building, PIN code, provider, day or night).

    A PIN code covers thousands of doors and many buildings share a name, so neither is
    enough alone. Without both, only the same full address matches. Demo and Sarvam routes
    stay apart so keyword-matched demo cues never reach a live rider. Day and night routes
    stay apart because a painted gate or an open shop may not be visible after dark.
    """
    address = session["raw_address"]
    building = session.get("building_name")
    found = PIN_CODE.search(address)
    pin_code = session.get("pin_code") or (found[0] if found else "")
    provider = "mock" if settings.use_mock_sarvam else "sarvam"
    place = normalize(building if building and pin_code else address)
    pin = session.get("drop_pin")
    if pin:
        # The same address text with the pin elsewhere is another place (about 110 m apart).
        place += f" @{pin[0]:.3f},{pin[1]:.3f}"
    return place, pin_code, provider, session["light"]


def find(session: dict[str, Any]) -> ExtractionResult | None:
    if not session.get('reuse', True):
        return None
    route = db.get_cached_route(*cache_key(session))
    if route is None:
        return None
    return ExtractionResult(
        landmarks=[ExtractedLandmark(**cue) for cue in route["cues"]],
        confidence=route["confidence"],
        fallback_needed=False,
        provider="cache",
    )


def save(session: dict[str, Any], route: ExtractionResult, language: Language) -> None:
    if not session.get('reuse', True):
        return
    # Evidence quotes the customer, so it stays with the original session.
    cues = [item.model_dump(mode="json", exclude={"evidence"}) for item in route.landmarks]
    db.save_cached_route(*cache_key(session), cues, language, route.confidence)


def count_hit(session: dict[str, Any]) -> None:
    db.count_cache_hit(*cache_key(session))


def forget(session: dict[str, Any]) -> None:
    # A rider has just failed to find this place, so trust neither the day nor the night route.
    if session.get("reuse", True):
        db.delete_cached_routes(*cache_key(session)[:3])
