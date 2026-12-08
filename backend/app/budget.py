"""A persistent, shared allowance for this installation's model requests.

Reserve before sending, then replace the reservation with OpenRouter's reported
cost. Unknown outcomes keep their full reservation, including after a restart.
This application guard is not an OpenRouter account/key billing limit.
"""

import json
import os
import re
import sqlite3
import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_FLOOR
from pathlib import Path
from threading import Lock
from urllib.parse import quote
from urllib.request import urlopen
from uuid import uuid4

NANODOLLARS = Decimal("1000000000")
DEFAULT_LIMIT = "5.00"
PRICES_URL = "https://openrouter.ai/api/v1/models"
PRICE_TTL_SECONDS = 300
_session_id: ContextVar[str | None] = ContextVar("budget_session_id", default=None)


class BudgetError(Exception):
    """A safe explanation for the learner; never includes provider credentials."""


class BudgetExceeded(BudgetError):
    pass


class BudgetConfigError(BudgetError):
    pass


def decimal_amount(value: object) -> Decimal:
    try:
        amount = Decimal(str(value))
        if not amount.is_finite() or amount < 0:
            raise ValueError
        return amount
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise BudgetConfigError("The API budget or model price is invalid.") from exc


def limit_nanos() -> int | None:
    configured = os.getenv("PAPER2LEARN_API_BUDGET_USD", DEFAULT_LIMIT).strip()
    if configured.lower() == "none":
        return None
    amount = decimal_amount(configured)
    if amount > 1000000:
        raise BudgetConfigError("PAPER2LEARN_API_BUDGET_USD must be at most 1000000.")
    return int((amount * NANODOLLARS).to_integral_value(rounding=ROUND_FLOOR))


@contextmanager
def for_session(session_id: str):
    """Attribute each transport request once, including nested specialist calls."""
    token = _session_id.set(session_id)
    try:
        yield
    finally:
        _session_id.reset(token)


@contextmanager
def connect():
    directory = Path(os.getenv("PAPER2LEARN_DATA_DIR") or Path(__file__).resolve().parent.parent / "data")
    directory.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(directory / "budget.sqlite3", timeout=20)
    db.row_factory = sqlite3.Row
    try:
        # Serialize the small migration so concurrent first requests cannot both
        # try to add the column. Existing rows deliberately stay unassigned.
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS calls (
                id TEXT PRIMARY KEY, model TEXT NOT NULL,
                reserved_nanos INTEGER NOT NULL, cost_nanos INTEGER,
                state TEXT NOT NULL, created REAL NOT NULL, session_id TEXT
            )""")
            columns = {row["name"] for row in db.execute("PRAGMA table_info(calls)")}
            if "session_id" not in columns:
                db.execute("ALTER TABLE calls ADD COLUMN session_id TEXT")
        with db:
            yield db
    finally:
        db.close()


def _totals(db: sqlite3.Connection) -> tuple[int, int, int, int, bool]:
    row = db.execute("""SELECT
        COALESCE(SUM(cost_nanos), 0) AS spent,
        COALESCE(SUM(CASE WHEN cost_nanos IS NULL THEN reserved_nanos ELSE 0 END), 0) AS reserved,
        COUNT(*) AS calls,
        COALESCE(SUM(CASE WHEN state = 'uncertain' THEN 1 ELSE 0 END), 0) AS uncertain,
        COALESCE(MAX(CASE WHEN cost_nanos > reserved_nanos OR state = 'blocked' THEN 1 ELSE 0 END), 0) AS paused
        FROM calls""").fetchone()
    return row["spent"], row["reserved"], row["calls"], row["uncertain"], bool(row["paused"])


def status(session_id: str | None = None) -> dict:
    limit = limit_nanos()
    with connect() as db:
        db.execute("BEGIN")  # Global and session totals describe one snapshot.
        spent, reserved, calls, uncertain, paused = _totals(db)
        session = db.execute("""SELECT COALESCE(SUM(cost_nanos), 0) AS spent,
            COALESCE(SUM(CASE WHEN cost_nanos IS NULL THEN reserved_nanos ELSE 0 END), 0) AS reserved
            FROM calls WHERE session_id = ?""", (session_id,)).fetchone()
        unassigned = db.execute(
            "SELECT COALESCE(SUM(cost_nanos), 0) FROM calls WHERE session_id IS NULL"
        ).fetchone()[0]
    remaining = max(0, limit - spent - reserved) if limit is not None else None
    return {
        "limit_usd": limit / 1e9 if limit is not None else None,
        "spent_usd": spent / 1e9,
        "reserved_usd": reserved / 1e9,
        "remaining_usd": remaining / 1e9 if remaining is not None else None,
        "blocked": remaining == 0 or paused,
        "call_count": calls,
        "uncertain_calls": uncertain,
        "session_id": session_id,
        "session_spent_usd": session["spent"] / 1e9 if session_id else None,
        "session_reserved_usd": session["reserved"] / 1e9 if session_id else None,
        "unassigned_spent_usd": unassigned / 1e9,
    }


def reserve(model: str, maximum_cost: Decimal) -> str:
    """Atomically claim an allowance shared by all sessions and processes."""
    cost = int((decimal_amount(maximum_cost) * NANODOLLARS).to_integral_value(rounding=ROUND_CEILING))
    limit = limit_nanos()
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        spent, reserved, _, _, paused = _totals(db)
        remaining = max(0, limit - spent - reserved) if limit is not None else None
        if paused:
            raise BudgetExceeded("API calls are paused because a previous request had unsupported billing or exceeded its reservation. Review the budget ledger before continuing.")
        if remaining is not None and (remaining == 0 or cost > remaining):
            raise BudgetExceeded(
                f"API budget reached: this call needs up to ${cost / 1e9:.4f}, "
                f"with ${remaining / 1e9:.4f} remaining of the ${limit / 1e9:.2f} limit. "
                "Completed work is saved. Raise PAPER2LEARN_API_BUDGET_USD only if you want to spend more."
            )
        call_id = uuid4().hex
        db.execute(
            "INSERT INTO calls (id, model, reserved_nanos, cost_nanos, state, created, session_id) "
            "VALUES (?, ?, ?, NULL, 'reserved', ?, ?)",
            (call_id, model, cost, time.time(), _session_id.get()),
        )
    return call_id


def mark_uncertain(call_id: str) -> None:
    with connect() as db:
        db.execute("UPDATE calls SET state = 'uncertain' WHERE id = ? AND cost_nanos IS NULL AND state != 'blocked'", (call_id,))


def block_unbounded_billing(call_id: str) -> None:
    """Keep the allowance and stop future calls when billing cannot be bounded."""
    with connect() as db:
        db.execute("UPDATE calls SET state = 'blocked' WHERE id = ?", (call_id,))


def settle(call_id: str, cost: object) -> None:
    """Only an explicit nonnegative provider cost releases the unused allowance."""
    try:
        amount = decimal_amount(cost)
    except BudgetConfigError:
        mark_uncertain(call_id)
        return
    actual = int((amount * NANODOLLARS).to_integral_value(rounding=ROUND_CEILING))
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT reserved_nanos, cost_nanos, state FROM calls WHERE id = ?", (call_id,)).fetchone()
        if row is None or row["cost_nanos"] is not None or row["state"] == "blocked":
            return
        db.execute("UPDATE calls SET cost_nanos = ?, state = 'complete' WHERE id = ?", (actual, call_id))
        overrun = actual > row["reserved_nanos"]
    if overrun:
        raise BudgetExceeded("API calls are paused because a reported charge exceeded its reservation. The charge was recorded; review the budget ledger before continuing.")


@dataclass(frozen=True)
class Price:
    endpoint: str
    input_rate: Decimal  # USD per token, including the most expensive cache/tier.
    output_rate: Decimal
    context_tokens: int
    max_output_tokens: int
    parameters: frozenset[str]
    # Image rates, per token. Only requests that send or make images are charged them.
    image_input_rate: Decimal = Decimal(0)
    image_output_rate: Decimal = Decimal(0)


_price_cache: dict[str, tuple[float, list[Price]]] = {}
_price_lock = Lock()
INPUT_PRICES = {"prompt", "input_cache_read", "input_cache_write", "input_cache_write_1h"}
IMAGE_INPUT_PRICES = {"image"}
IMAGE_OUTPUT_PRICES = {"image_output", "image_token"}
# These cannot be incurred by the no-audio, no-plugin requests accepted below.
UNUSED_PRICES = {"audio", "audio_output", "input_audio_cache", "web_search"}
OVERRIDE_CONDITIONS = {"min_prompt_tokens", "utc_start", "utc_end"}


def parse_price(endpoint: dict) -> Price:
    """Use the highest advertised rate, even for conditional pricing tiers."""
    pricing = endpoint["pricing"]
    if not isinstance(pricing, dict) or not {"prompt", "completion"} <= pricing.keys():
        raise BudgetConfigError("Model token prices are unavailable.")
    # Cache discounts and conditional overrides cannot fill in unknown base rates.
    decimal_amount(pricing["prompt"])
    decimal_amount(pricing["completion"])
    tiers = pricing.get("overrides") or []
    if not isinstance(tiers, list) or not all(isinstance(tier, dict) for tier in tiers):
        raise BudgetConfigError("Model pricing tiers cannot be bounded.")
    inputs, outputs, reasoning, image_inputs, image_outputs = [], [], [], [], []
    for tier in [pricing, *tiers]:
        for key, value in tier.items():
            if value is None or key == "overrides":
                continue
            if key in OVERRIDE_CONDITIONS:
                continue  # All tiers are included, regardless of their conditions.
            if key == "discount":
                discount = decimal_amount(value)
                if discount > 1:
                    raise BudgetConfigError("Model discount is invalid.")
                continue  # Ignoring discounts over-reserves safely.
            amount = decimal_amount(value)
            if key in INPUT_PRICES:
                inputs.append(amount)
            elif key == "completion":
                outputs.append(amount)
            elif key == "internal_reasoning":
                reasoning.append(amount)
            elif key in IMAGE_INPUT_PRICES:
                image_inputs.append(amount)
            elif key in IMAGE_OUTPUT_PRICES:
                image_outputs.append(amount)
            elif key not in UNUSED_PRICES and amount != 0:
                raise BudgetConfigError("This model has unsupported additional charges.")
    context = endpoint["context_length"]
    output = endpoint.get("max_completion_tokens") or context
    tag = endpoint["tag"]
    parameters = endpoint["supported_parameters"]
    if (not isinstance(context, int) or isinstance(context, bool) or context <= 0
            or not isinstance(output, int) or isinstance(output, bool) or output <= 0
            or not isinstance(tag, str) or not tag.strip()
            or not isinstance(parameters, list) or not all(isinstance(p, str) for p in parameters)):
        raise BudgetConfigError("Model limits or provider routing are unavailable.")
    # Reasoning normally shares the completion-token budget. Summing its separate
    # advertised rate also covers providers that list it as an additional charge.
    return Price(tag, max(inputs), max(outputs) + max(reasoning, default=Decimal(0)),
                 context, output, frozenset(parameters),
                 max(image_inputs, default=Decimal(0)), max(image_outputs, default=Decimal(0)))


def model_prices(model: str) -> list[Price]:
    """Refresh public endpoint metadata. Never use stale prices after an error."""
    with _price_lock:
        now = time.monotonic()
        cached = _price_cache.get(model)
        if cached and 0 <= now - cached[0] < PRICE_TTL_SECONDS:
            return cached[1]
        try:
            # This metadata request is unauthenticated and does not generate tokens.
            url = f"{PRICES_URL}/{quote(model, safe='/')}/endpoints"
            with urlopen(url, timeout=15) as response:
                payload = json.load(response)
            endpoints = payload["data"]["endpoints"]
            prices = []
            tags = [entry.get("tag", "") for entry in endpoints]
            for endpoint in endpoints:
                # A base provider slug can match several regional endpoints.
                # Select an unambiguous endpoint rather than quote only its base.
                tag = endpoint.get("tag")
                if isinstance(tag, str) and any(other.startswith(tag + "/") for other in tags if isinstance(other, str)):
                    continue
                try:
                    prices.append(parse_price(endpoint))
                except (BudgetConfigError, KeyError, TypeError, ValueError):
                    continue  # This endpoint cannot be selected or used as fallback.
            if not prices:
                raise ValueError("No supported prices")
        except Exception as exc:
            raise BudgetConfigError(
                "Current OpenRouter prices could not be verified. No model call was sent; retry when pricing is available."
            ) from exc
        _price_cache[model] = (time.monotonic(), prices)
        return prices


def interactive(prices: list[Price]) -> list[Price]:
    """Leave out "flex" tiers, which trade speed for price, unless nothing else is left.

    Pinning the cheapest endpoint would otherwise pick a tier meant for batch work,
    and a learner would wait on it.
    """
    fast = [price for price in prices if not price.endpoint.endswith("/flex")]
    return fast or prices


def check_model(model: object) -> None:
    if not isinstance(model, str) or not model or model.count("/") != 1 or ":" in model:
        raise BudgetConfigError("The API budget requires a specific OpenRouter model, without routing variants.")


# A generous bound on the tokens one input image costs. Providers tile or resize an
# image into roughly 250 to 2,000 tokens; the app sends images of at most 1600 px.
IMAGE_INPUT_TOKENS = 8192
MAX_INPUT_IMAGES = 4
DATA_IMAGE_URL = re.compile(r"data:image/(png|jpeg|webp);base64,[A-Za-z0-9+/]+=*")


def count_images(content: list) -> int:
    """Accept text parts and inline images only, and count the images.

    An inline image is a data URL, so nothing outside the request can be fetched
    and billed. Returns how many there are.
    """
    images = 0
    for part in content:
        if not isinstance(part, dict):
            raise BudgetConfigError("The API budget supports only text and inline images.")
        if part.get("type") == "text" and isinstance(part.get("text"), str) and set(part) <= {"type", "text"}:
            continue
        url = (part.get("image_url") or {}).get("url") if isinstance(part.get("image_url"), dict) else None
        if (part.get("type") == "image_url" and set(part) == {"type", "image_url"}
                and set(part["image_url"]) == {"url"} and isinstance(url, str)
                and DATA_IMAGE_URL.fullmatch(url)):
            images += 1
            continue
        raise BudgetConfigError("The API budget supports only text and inline images.")
    return images


def without_image_data(messages: list[dict]) -> list[dict]:
    """The messages with each image's bytes left out; images are bounded separately."""
    stripped = []
    for message in messages:
        content = message.get("content")
        if isinstance(content, list):
            content = [
                {"type": "image_url", "image_url": {"url": ""}} if part.get("type") == "image_url" else part
                for part in content
            ]
        stripped.append({**message, "content": content})
    return stripped


ALLOWED_PARAMS = {
    "model", "stream", "max_tokens", "max_completion_tokens", "temperature", "top_p",
    "frequency_penalty", "presence_penalty", "seed", "stop", "reasoning",
    "tools", "tool_choice", "response_format", "parallel_tool_calls", "session_id", "trace",
}


def prepare_request(messages: list[dict], parameters: dict) -> tuple[str, dict]:
    """Validate the billable request, pin its price, then reserve before sending."""
    params = {key: value for key, value in parameters.items() if value is not None}
    if set(params) - ALLOWED_PARAMS or params.get("stream", False):
        raise BudgetConfigError("This request uses options unsupported by the API budget guard.")
    model = params.get("model")
    check_model(model)
    images = 0
    for message in messages:
        content = message.get("content")
        if isinstance(content, list) and message.get("role") == "user":
            images += count_images(content)
        elif content is not None and not isinstance(content, str):
            raise BudgetConfigError("The API budget supports only text and inline images.")
        if "cache_control" in message:
            raise BudgetConfigError("Explicit prompt caching is not supported by the API budget guard.")
    if any(tool.get("type") != "function" for tool in params.get("tools", [])):
        raise BudgetConfigError("Server-side tools are not supported by the API budget guard.")
    requested_output = params.get("max_completion_tokens", params.get("max_tokens"))
    if not isinstance(requested_output, int) or isinstance(requested_output, bool) or requested_output <= 0:
        raise BudgetConfigError("The API budget requires an explicit positive output-token limit.")

    # A token cannot normally be shorter than a UTF-8 byte. Double the complete
    # wire payload plus 4096 tokens for provider templates/hidden framing. This is
    # deliberately an overestimate, not an account-level billing guarantee.
    if images > MAX_INPUT_IMAGES:
        raise BudgetConfigError(f"The API budget allows at most {MAX_INPUT_IMAGES} images per request.")
    serialized = json.dumps({"messages": without_image_data(messages), **params}, ensure_ascii=True)
    input_bound = 2 * len(serialized.encode("utf-8")) + 4096 + images * IMAGE_INPUT_TOKENS
    required = {key for key in ("tools", "response_format", "reasoning") if key in params}
    required.add("max_tokens")
    # A JSON-schema response format needs an endpoint that enforces the schema.
    # "response_format" alone only promises JSON mode, so with require_parameters
    # OpenRouter would refuse a pinned endpoint that lacks structured outputs.
    response_format = params.get("response_format")
    if isinstance(response_format, dict) and response_format.get("type") == "json_schema":
        required.add("structured_outputs")
    choices = []
    for price in interactive(model_prices(model)):
        if not required <= price.parameters:
            continue
        output = min(requested_output, price.max_output_tokens, price.context_tokens)
        # Image tokens may be priced apart from text; charge every input token the higher rate.
        input_rate = max(price.input_rate, price.image_input_rate) if images else price.input_rate
        # An accepted input is also bounded by the endpoint's context size.
        maximum = min(input_bound, price.context_tokens) * input_rate + output * price.output_rate
        choices.append((maximum, price.endpoint, price, output))
    if not choices:
        raise BudgetConfigError("No priced OpenRouter endpoint supports this request's required parameters.")
    maximum, _, price, output = min(choices, key=lambda choice: (choice[0], choice[1]))
    params.pop("max_completion_tokens", None)
    params["max_tokens"] = output
    params["stream"] = False
    params["provider"] = {
        "only": [price.endpoint],
        "allow_fallbacks": False,
        "require_parameters": True,
        "max_price": {"prompt": str(price.input_rate * 1000000),
                      "completion": str(price.output_rate * 1000000), "request": "0"},
    }
    return reserve(model, maximum), params


IMAGE_PARAMS = {"model", "prompt", "aspect_ratio", "n"}


def prepare_image_request(model: str, prompt: str, aspect_ratio: str) -> tuple[str, dict]:
    """Pin an image-generation endpoint and reserve its worst case before sending.

    One image is bounded by the endpoint's maximum output tokens at its image-output
    rate plus its text-output rate (some models write text alongside the image).
    """
    check_model(model)
    if not isinstance(prompt, str) or not prompt.strip():
        raise BudgetConfigError("An image request needs a prompt.")
    input_bound = 2 * len(json.dumps({"model": model, "prompt": prompt}).encode("utf-8")) + 4096
    choices = []
    for price in interactive(model_prices(model)):
        if price.image_output_rate <= 0:
            continue  # Not an image endpoint, or its image price is unlisted.
        output = price.max_output_tokens
        input_rate = max(price.input_rate, price.image_input_rate)
        maximum = (min(input_bound, price.context_tokens) * input_rate
                   + output * (price.output_rate + price.image_output_rate))
        choices.append((maximum, price.endpoint))
    if not choices:
        raise BudgetConfigError("No priced OpenRouter endpoint can make images with this model.")
    maximum, endpoint = min(choices)
    request = {
        "model": model,
        "prompt": prompt,
        "aspect_ratio": aspect_ratio,
        "n": 1,
        "provider": {"only": [endpoint], "allow_fallbacks": False},
    }
    return reserve(model, maximum), request
