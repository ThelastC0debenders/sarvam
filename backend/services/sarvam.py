"""Keep authentication, timeouts and provider errors on the server."""

from contextlib import asynccontextmanager

import httpx
from sarvamai import AsyncSarvamAI
from sarvamai.core.api_error import ApiError

from config import settings


class SarvamError(Exception):
    """A message safe for the session trace and browser."""


def configured() -> bool:
    return settings.sarvam_api_key.strip() not in ("", "your-sarvam-api-key")


@asynccontextmanager
async def client(stage: str):
    if not configured():
        raise SarvamError("Set SARVAM_API_KEY in backend/.env and restart the backend.")
    try:
        async with httpx.AsyncClient(timeout=30) as http:
            yield AsyncSarvamAI(
                api_subscription_key=settings.sarvam_api_key.strip(), httpx_client=http
            )
    except ApiError as exc:
        message = {
            401: "Check the Sarvam API key.",
            403: "Check Sarvam access for this model.",
            429: "Sarvam rate limit reached. Retry shortly.",
        }.get(exc.status_code, f"Sarvam request failed (HTTP {exc.status_code}).")
        raise SarvamError(f"{stage} failed. {message}") from None
    except httpx.HTTPError:
        raise SarvamError("Could not reach Sarvam. Check connectivity and retry.") from None
    except (ValueError, IndexError, TypeError, AttributeError):
        raise SarvamError(
            f"{stage} failed. Sarvam returned an unreadable result. Please retry."
        ) from None
