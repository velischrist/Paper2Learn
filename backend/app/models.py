"""Shared OpenRouter model configuration. The API key stays in this process."""

import json
import logging
import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from langchain_openrouter import ChatOpenRouter
from pydantic import BaseModel

logger = logging.getLogger(__name__)
BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND_DIR / ".env")

MAX_OUTPUT_TOKENS = 32000  # Room for a generated visual.
# Writing a visual is one long request. A timeout would discard all of it, and an
# automatic retry would start over from nothing, so give it room and don't retry.
SPECIALIST_TIMEOUT_SECONDS = 360
DEFAULT_VISUAL_MODEL = "anthropic/claude-sonnet-5.5"  # Opus took over 3 minutes.
DEFAULT_QUIZ_MODEL = "anthropic/claude-opus-5.5"


def mock_enabled() -> bool:
    return os.getenv("PAPER2LEARN_MOCK_LLM", "").strip().lower() in {"1", "true", "yes"}


def config_error() -> str | None:
    """Explain what is missing before the app accepts work it cannot finish."""
    if mock_enabled():
        return None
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
    return ChatOpenRouter(
        model=name,
        timeout=timeout_seconds * 1000,  # This integration takes milliseconds.
        max_retries=max_retries,
        max_tokens=MAX_OUTPUT_TOKENS,
        app_title="Paper2Learn",
    )


def get_chat_model() -> ChatOpenRouter:
    """The teacher and the guide. Visuals and quizzes name their own models."""
    timeout_seconds = int(os.getenv("OPENROUTER_TIMEOUT_SECONDS", "180"))
    return build_model(os.environ["OPENROUTER_MODEL"], timeout_seconds, 1)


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
