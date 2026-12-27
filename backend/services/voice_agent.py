"""Call customers. Mock mode simulates every call; live calls use Sarvam Voice Agents."""

import asyncio
import secrets
from uuid import uuid4

import httpx

from config import settings
from models import CallOutcome, CallResult, Language
from services.sarvam import SarvamError
from utils.mock_data import (
    AGENT_CLOSINGS,
    AGENT_PROMPTS,
    CLARIFY_PROMPTS,
    STT_SAMPLES,
    UNREACHABLE_PHONE,
    localise_landmark,
)
from utils.prompts import NIGHT_HINTS

MOCK_LANDMARK_CALL_SECONDS = 72
MOCK_CLARIFY_CALL_SECONDS = 25
OUTBOUND_URL = "https://apps.sarvam.ai/api/outbounds/v1/orgs/{org}/workspaces/{workspace}/outbounds"

# Calls in progress, by the secret token in their webhook address. A restart drops them,
# and db.init_db releases their sessions.
waiting: dict[str, asyncio.Future[CallOutcome]] = {}


def calls_configured() -> bool:
    return all(
        (
            settings.voice_agent_api_key,
            settings.voice_agent_org_id,
            settings.voice_agent_workspace_id,
            settings.voice_agent_app_id,
            settings.voice_agent_app_version,
            settings.voice_agent_connection_id,
            settings.voice_agent_phone_number,
            settings.public_base_url.startswith("https://"),
        )
    )


def opening_prompt(customer_name: str, language: Language, light: str) -> str:
    prompt = AGENT_PROMPTS[language].format(name=customer_name)
    return f"{prompt} {NIGHT_HINTS[language]}" if light == "night" else prompt


async def simulate_call(
    customer_name: str,
    language: Language,
    missing_landmark: str | None = None,
    light: str = "day",
) -> CallResult:
    """Mock only. A customer who answers, optionally about one landmark the rider cannot find."""
    await asyncio.sleep(settings.mock_latency_seconds)
    if missing_landmark:
        prompt = CLARIFY_PROMPTS[language].format(
            name=customer_name, landmark=localise_landmark(missing_landmark, language)
        )
    else:
        prompt = opening_prompt(customer_name, language, light)
    return CallResult(
        call_id=f"mock-call-{uuid4().hex[:8]}",
        status="completed",
        duration_seconds=(
            MOCK_CLARIFY_CALL_SECONDS if missing_landmark else MOCK_LANDMARK_CALL_SECONDS
        ),
        agent_prompt=prompt,
        agent_closing=AGENT_CLOSINGS[language],
        provider="mock",
    )


async def dial_customer(phone: str, customer_name: str, language: Language, prompt: str) -> CallResult:
    """Place one call and wait for its outcome. `phone` must be in international format."""
    if settings.use_mock_sarvam:
        await asyncio.sleep(settings.mock_latency_seconds)
        answered = phone != UNREACHABLE_PHONE
        return CallResult(
            call_id=f"mock-call-{uuid4().hex[:8]}",
            status="completed" if answered else "no_answer",
            duration_seconds=MOCK_LANDMARK_CALL_SECONDS if answered else 0,
            agent_prompt=prompt,
            agent_closing=AGENT_CLOSINGS[language],
            transcript=STT_SAMPLES[language] if answered else None,
            provider="mock",
        )

    # The docs do not say these webhooks are signed, so an unguessable address identifies each.
    token = secrets.token_urlsafe(32)
    outcome = waiting[token] = asyncio.get_running_loop().create_future()
    try:
        call_id = await _request_call(phone, customer_name, language, prompt, token)
        result = await asyncio.wait_for(outcome, settings.call_timeout_seconds)
    except TimeoutError:
        result = None  # The call may still be going on, so the caller must not dial again.
    finally:
        del waiting[token]

    status = "unknown" if result is None else result.status
    transcript = None
    if status == "connected":
        # Sarvam has no voicemail status. A call in which the customer says nothing is a miss.
        turns = result.interaction_transcript or []
        transcript = " ".join(t.en_text.strip() for t in turns if t.role == "user" and t.en_text)
        status = "completed" if transcript.strip() else "no_answer"
    return CallResult(
        call_id=call_id,
        status=status,
        duration_seconds=round((result and result.duration) or 0),
        agent_prompt=prompt,
        agent_closing=AGENT_CLOSINGS[language],
        transcript=transcript or None,
        failure_reason=result.failure_reason[:200] if result and result.failure_reason else None,
        provider="sarvam-voice-agents",
    )


async def _request_call(
    phone: str, customer_name: str, language: Language, prompt: str, token: str
) -> str:
    url = OUTBOUND_URL.format(
        org=settings.voice_agent_org_id, workspace=settings.voice_agent_workspace_id
    )
    body = {
        "app_config": {
            "app_id": settings.voice_agent_app_id,
            "app_version": settings.voice_agent_app_version,
            "connection_config": {
                "connection_id": settings.voice_agent_connection_id,
                "agent_phone_number": settings.voice_agent_phone_number,
            },
            "agent_variables": {"customer_name": customer_name},
            "app_overrides": {
                "initial_bot_message": prompt,
                "initial_language_name": language.name.title(),
            },
        },
        "user_config": {"user_phone_number": phone},
        "webhook_config": {
            "url": f"{settings.public_base_url.rstrip('/')}/api/webhooks/calls/{token}"
        },
    }
    try:
        async with httpx.AsyncClient(timeout=30) as http:
            response = await http.post(
                url, json=body, headers={"X-API-Key": settings.voice_agent_api_key}
            )
            response.raise_for_status()
            return str(response.json()["attempt_id"])
    except httpx.HTTPStatusError as error:
        raise SarvamError(
            f"The call could not be placed (HTTP {error.response.status_code}). "
            "Check the voice agent settings."
        ) from None
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        raise SarvamError(
            "Could not confirm the call with Sarvam. It may still ring, so check before retrying."
        ) from None


def receive_outcome(token: str, outcome: CallOutcome) -> bool:
    """Hand a webhook to the call that is waiting for it. False if there is none."""
    call = waiting.get(token)
    if call is None or call.done():
        return False
    call.set_result(outcome)
    return True
