"""Shared OpenRouter model configuration. The API key stays in this process."""

import asyncio
import json
import logging
import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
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
        except Exception:
            budget.mark_uncertain(call_id)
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


@lru_cache
def build_model(name: str, timeout_seconds: int, max_retries: int) -> ChatOpenRouter:
    return BudgetedChatOpenRouter(
        model=name,
        timeout=timeout_seconds * 1000,  # This integration takes milliseconds.
        max_retries=0,
        max_tokens=MAX_OUTPUT_TOKENS,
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
    schema: type[BaseModel], messages: list, model_name: str | None = None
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

    if model_name:
        reply = ask(build_model(model_name, SPECIALIST_TIMEOUT_SECONDS, 0))
    else:
        reply = ask(get_chat_model())
    if model_name and reply.response_metadata.get("finish_reason") == "content_filter":
        # The provider's filter stopped the reply partway, which has happened on
        # harmless biology papers. The main model's filtering differs.
        logger.warning("Reply from %s was filtered; using the main model.", model_name)
        reply = ask(get_chat_model())
    return parse_json_object(reply.text)
