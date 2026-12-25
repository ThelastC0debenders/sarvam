import asyncio
from uuid import uuid4

from config import settings
from models import CallResult, Language
from utils.mock_data import AGENT_CLOSINGS, AGENT_PROMPTS, CLARIFY_PROMPTS, localise_landmark

MOCK_LANDMARK_CALL_SECONDS = 72
MOCK_CLARIFY_CALL_SECONDS = 25


async def initiate_outbound_call(
    phone: str,
    customer_name: str,
    language: Language,
    missing_landmark: str | None = None,
) -> CallResult:
    """Call the customer for landmarks, or about one landmark the rider cannot find."""
    if not settings.use_mock_sarvam:
        # TODO: Plug in Sarvam Voice Agents telephony
        # The sarvamai SDK (0.1.52) has no outbound-call method, so use httpx (installed with it).
        # POST https://apps.sarvam.ai/api/outbounds
        #      /v1/orgs/{org_id}/workspaces/{workspace_id}/outbounds
        # Header: X-API-Key
        # JSON: {
        #   "app_config": {
        #     "app_id": str, "app_version": int,
        #     "connection_config": {"connection_id": str, "agent_phone_number": str},
        #     "agent_variables": {"customer_name": customer_name, ...},
        #     "app_overrides": {"initial_language_name": str, "initial_bot_message": str}
        #   },
        #   "user_config": {"user_phone_number": phone},
        #   "webhook_config": {"url": str, "metadata": {"session_id": str}}
        # }
        # Response: {"attempt_id": str}
        # The call is asynchronous: the outcome arrives later on webhook_config.url. Await that
        # webhook here (or start orchestrator.run_pipeline from it) before returning CallResult.
        raise NotImplementedError("Sarvam Voice Agents adapter is not implemented yet")

    await asyncio.sleep(settings.mock_latency_seconds)
    if missing_landmark:
        prompt = CLARIFY_PROMPTS[language].format(
            name=customer_name, landmark=localise_landmark(missing_landmark, language)
        )
    else:
        prompt = AGENT_PROMPTS[language].format(name=customer_name)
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
