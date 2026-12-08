"""Shared OpenRouter model configuration. The API key stays in this process."""

import asyncio
import base64
import json
import logging
import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
import openrouter
from langchain_core.messages import BaseMessage
from langchain_openrouter import ChatOpenRouter
from pydantic import BaseModel

from . import budget

logger = logging.getLogger(__name__)
BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND_DIR / ".env")

MAX_OUTPUT_TOKENS = 32000  # Room for a generated visual.
# Writing a visual is one long request. A timeout would discard all of it, and an
# automatic retry would start over from nothing, so give it room and don't retry.
SPECIALIST_TIMEOUT_SECONDS = 360
DEFAULT_VISUAL_MODEL = "anthropic/claude-sonnet-5.5"  # Opus took over 3 minutes.
DEFAULT_QUIZ_MODEL = "anthropic/claude-opus-5.5"
# Big pictures: a painter, and a vision model that finds each part in the painting.
DEFAULT_IMAGE_MODEL = "google/gemini-2.5-flash-image"
DEFAULT_VISION_MODEL = "google/gemini-4-hydrogen"
IMAGE_TIMEOUT_SECONDS = 180
VISION_MAX_OUTPUT_TOKENS = 8000  # Boxes are short; this leaves room for reasoning.


# OpenRouter answers these before any model runs, so nothing can have been charged:
# a bad request or key, no credits, no endpoint for the model, or a rate limit.
# Timeouts and server errors (5xx) may come after a model ran, so they stay held.
REFUSED_STATUSES = {400, 401, 402, 403, 404, 413, 422, 429}


def release_or_hold(call_id: str, exc: Exception) -> None:
    """After a failed send, free the reservation only if the request was refused."""
    if getattr(exc, "status_code", None) in REFUSED_STATUSES:
        budget.settle(call_id, 0)
    else:
        budget.mark_uncertain(call_id)


class BudgetedChatOpenRouter(ChatOpenRouter):
    """Guard the actual send, including every agent step and specialist repair."""

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        if self.streaming:
            raise budget.BudgetConfigError("Streaming is not supported by the API budget guard.")
        if self.openrouter_api_base not in (None, "https://openrouter.ai/api/v1", "https://openrouter.ai/api/v1/"):
            raise budget.BudgetConfigError("The API budget only supports the official OpenRouter endpoint.")
        message_dicts, params = self._create_message_dicts(messages, stop)
        params.update(kwargs)
        params.pop("ls_structured_output_format", None)  # LangChain-only metadata.
        call_id, params = budget.prepare_request(message_dicts, params)
        try:
            # The SDK otherwise installs its own default retry policy, even when
            # ChatOpenRouter(max_retries=0) is used. None explicitly disables it.
            response = self.client.chat.send(messages=message_dicts, **params, retries=None)
            payload = response if isinstance(response, dict) else response.model_dump(by_alias=True)
            usage = payload.get("usage") or {}
            if usage.get("is_byok"):
                # OpenRouter credits alone cannot bound a provider's BYOK bill.
                budget.block_unbounded_billing(call_id)
                raise budget.BudgetConfigError("API calls are paused because BYOK provider billing cannot be bounded by this budget. The full allowance remains reserved; review the budget ledger before continuing.")
            budget.settle(call_id, usage.get("cost"))
        except Exception as exc:
            release_or_hold(call_id, exc)
            raise
        return self._create_chat_result(response)

    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
        # Keep one guarded transport path; the app currently uses sync invocation.
        return await asyncio.to_thread(self._generate, messages, stop, None, **kwargs)

    def _stream(self, *args, **kwargs):
        raise budget.BudgetConfigError("Streaming is not supported by the API budget guard.")

    async def _astream(self, *args, **kwargs):
        raise budget.BudgetConfigError("Streaming is not supported by the API budget guard.")
        yield  # Make this an async iterator without ever sending a request.


def mock_enabled() -> bool:
    return os.getenv("PAPER2LEARN_MOCK_LLM", "").strip().lower() in {"1", "true", "yes"}


def config_error() -> str | None:
    """Explain what is missing before the app accepts work it cannot finish."""
    if mock_enabled():
        return None
    try:
        budget.limit_nanos()
    except budget.BudgetError as exc:
        return str(exc)
    missing = [
        name
        for name in ("OPENROUTER_API_KEY", "OPENROUTER_MODEL")
        if not os.getenv(name, "").strip()
    ]
    if missing:
        return (
            f"Set {' and '.join(missing)} in backend/.env, or set "
            "PAPER2LEARN_MOCK_LLM=true for fake guides, then restart the backend."
        )
    return None


def visual_model_name() -> str:
    return os.getenv("OPENROUTER_VISUAL_MODEL", "").strip() or DEFAULT_VISUAL_MODEL


def quiz_model_name() -> str:
    return os.getenv("OPENROUTER_QUIZ_MODEL", "").strip() or DEFAULT_QUIZ_MODEL


def image_model_name() -> str:
    return os.getenv("OPENROUTER_IMAGE_MODEL", "").strip() or DEFAULT_IMAGE_MODEL


def vision_model_name() -> str:
    return os.getenv("OPENROUTER_VISION_MODEL", "").strip() or DEFAULT_VISION_MODEL


@lru_cache
def build_model(
    name: str, timeout_seconds: int, max_retries: int, max_tokens: int = MAX_OUTPUT_TOKENS
) -> ChatOpenRouter:
    return BudgetedChatOpenRouter(
        model=name,
        timeout=timeout_seconds * 1000,  # This integration takes milliseconds.
        max_retries=0,
        max_tokens=max_tokens,
        disable_streaming=True,
        app_title="Paper2Learn",
    )


def get_chat_model() -> ChatOpenRouter:
    """The teacher and the guide. Visuals and quizzes name their own models."""
    timeout_seconds = int(os.getenv("OPENROUTER_TIMEOUT_SECONDS", "180"))
    return build_model(os.environ["OPENROUTER_MODEL"], timeout_seconds, 0)


def parse_json_object(text: str) -> dict:
    """Return the JSON object in `text`, or {} if there isn't one."""
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


def structured_call(
    schema: type[BaseModel],
    messages: list,
    model_name: str | None = None,
    max_tokens: int | None = None,
) -> dict:
    """Ask for `schema` and return the raw JSON object, unvalidated.

    Uses json_schema mode because Anthropic's current models reject the forced
    tool_choice that the default function_calling mode sends.

    Callers validate the result themselves, so schema errors and paper-specific
    errors share one repair path. {} means the reply was not a JSON object, for
    example because it was cut off.
    """
    def ask(model: ChatOpenRouter):
        runnable = model.with_structured_output(
            schema, method="json_schema", include_raw=True
        )
        return runnable.invoke(messages)["raw"]

    if max_tokens:
        # A small, bounded call, such as personalizing: reserve only what it can use.
        timeout = int(os.getenv("OPENROUTER_TIMEOUT_SECONDS", "180"))
        reply = ask(build_model(model_name or os.environ["OPENROUTER_MODEL"], timeout, 0, max_tokens))
    elif model_name:
        reply = ask(build_model(model_name, SPECIALIST_TIMEOUT_SECONDS, 0))
    else:
        reply = ask(get_chat_model())
    if model_name and reply.response_metadata.get("finish_reason") == "content_filter":
        # The provider's filter stopped the reply partway, which has happened on
        # harmless biology papers. The main model's filtering differs.
        logger.warning("Reply from %s was filtered; using the main model.", model_name)
        reply = ask(get_chat_model())
    return parse_json_object(reply.text)


def vision_structured_call(
    schema: type[BaseModel], messages: list[BaseMessage], model_name: str
) -> dict:
    """Like structured_call, for messages that include images (as data URLs).

    No fallback to the main model, which may not read images.
    """
    model = build_model(model_name, SPECIALIST_TIMEOUT_SECONDS, 0, VISION_MAX_OUTPUT_TOKENS)
    runnable = model.with_structured_output(schema, method="json_schema", include_raw=True)
    return parse_json_object(runnable.invoke(messages)["raw"].text)


def image_client() -> openrouter.OpenRouter:
    return openrouter.OpenRouter(
        api_key=os.environ["OPENROUTER_API_KEY"], timeout_ms=IMAGE_TIMEOUT_SECONDS * 1000
    )


def generate_image(prompt: str, model_name: str, aspect_ratio: str = "16:9") -> tuple[bytes, str]:
    """Paint one image. Returns its bytes and media type.

    Guarded like a chat call: reserve the worst case, send to one pinned endpoint,
    then settle with the reported cost.
    """
    call_id, request = budget.prepare_image_request(model_name, prompt, aspect_ratio)
    try:
        # The SDK otherwise installs its own retry policy; None disables it.
        response = image_client().images.generate(**request, retries=None)
        payload = response if isinstance(response, dict) else response.model_dump(by_alias=True)
        usage = payload.get("usage") or {}
        if usage.get("is_byok"):
            budget.block_unbounded_billing(call_id)
            raise budget.BudgetConfigError("API calls are paused because BYOK provider billing cannot be bounded by this budget. The full allowance remains reserved; review the budget ledger before continuing.")
        budget.settle(call_id, usage.get("cost"))
    except Exception as exc:
        release_or_hold(call_id, exc)
        raise
    images = payload.get("data") or []
    if not images or not images[0].get("b64_json"):
        raise ValueError("The image model returned no image.")
    return base64.b64decode(images[0]["b64_json"]), images[0].get("media_type") or "image/png"
