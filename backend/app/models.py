"""Shared OpenRouter model configuration. The API key stays in this process."""

import json
import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from langchain_openrouter import ChatOpenRouter
from pydantic import BaseModel

BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND_DIR / ".env")

MAX_OUTPUT_TOKENS = 8192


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


@lru_cache
def get_chat_model() -> ChatOpenRouter:
    timeout_seconds = int(os.getenv("OPENROUTER_TIMEOUT_SECONDS", "180"))
    return ChatOpenRouter(
        model=os.environ["OPENROUTER_MODEL"],
        timeout=timeout_seconds * 1000,  # This integration takes milliseconds.
        max_retries=1,
        max_tokens=MAX_OUTPUT_TOKENS,
        app_title="Paper2Learn",
    )


def parse_json_object(text: str) -> dict:
    """Return the JSON object in `text`, or {} if there isn't one."""
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


def structured_call(schema: type[BaseModel], messages: list) -> dict:
    """Ask for `schema` and return the raw JSON object, unvalidated.

    Uses json_schema mode because Anthropic's current models reject the forced
    tool_choice that the default function_calling mode sends.

    Callers validate the result themselves, so schema errors and paper-specific
    errors share one repair path. {} means the reply was not a JSON object, for
    example because it was cut off.
    """
    runnable = get_chat_model().with_structured_output(
        schema, method="json_schema", include_raw=True
    )
    return parse_json_object(runnable.invoke(messages)["raw"].text)
