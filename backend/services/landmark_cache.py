"""Reuse a customer-confirmed route for later deliveries to the same place."""

import re
from typing import Any

import db
from config import settings
from models import ExtractedLandmark, ExtractionResult, Language
from services.route_draft import normalize

PIN_CODE = re.compile(r"(?<!\d)[1-9]\d{5}(?!\d)")


def cache_key(session: dict[str, Any]) -> tuple[str, str, str]:
    """Identify a place as (building, PIN code, provider).

    A PIN code covers thousands of doors and many buildings share a name, so neither is
    enough alone. Without both, only the same full address matches. Demo and Sarvam routes
    stay apart so keyword-matched demo cues never reach a live rider.
    """
    address = session["raw_address"]
    building = session.get("building_name")
    found = PIN_CODE.search(address)
    pin_code = session.get("pin_code") or (found[0] if found else "")
    provider = "mock" if settings.use_mock_sarvam else "sarvam"
    return normalize(building if building and pin_code else address), pin_code, provider


def find(session: dict[str, Any]) -> ExtractionResult | None:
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
    # Evidence quotes the customer, so it stays with the original session.
    cues = [item.model_dump(mode="json", exclude={"evidence"}) for item in route.landmarks]
    db.save_cached_route(*cache_key(session), cues, language, route.confidence)


def count_hit(session: dict[str, Any]) -> None:
    db.count_cache_hit(*cache_key(session))


def forget(session: dict[str, Any]) -> None:
    db.delete_cached_route(*cache_key(session))
