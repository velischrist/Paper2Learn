"""The budget guard for big pictures: painting (the image API) and finding parts (vision)."""

import base64
import json
from decimal import Decimal

import httpx
import pytest
from langchain_core.messages import HumanMessage
from openrouter import OpenRouter
from pydantic import BaseModel

from app import budget, models
from tests.test_budget import endpoint, isolated_budget, reply  # noqa: F401  (autouse fixture)

PIXEL = base64.b64encode(b"\x89PNG fake image bytes").decode()
IMAGE_URL = f"data:image/png;base64,{PIXEL}"


def painter(**pricing) -> dict:
    """An image endpoint like google/gemini-2.5-flash-image's."""
    return endpoint(
        tag="google-vertex/global",
        context_length=32768,
        max_completion_tokens=8192,
        pricing={"prompt": "0.0000003", "completion": "0.0000025", "image": "0.0000003",
                 "image_output": "0.00003", "internal_reasoning": "0.0000025", "web_search": "0.014",
                 **pricing},
    )


def image_sdk(captured: list, cost=0.0388, status=200, **usage) -> OpenRouter:
    def transport(request):
        captured.append(json.loads(request.content))
        if status != 200:
            return httpx.Response(status, json={"error": {"message": "No such model", "code": status}})
        return httpx.Response(200, json={
            "created": 1,
            "data": [{"b64_json": PIXEL, "media_type": "image/png"}],
            "usage": {"prompt_tokens": 200, "completion_tokens": 1290, "total_tokens": 1490,
                      "cost": cost, **usage},
        })
    return OpenRouter(api_key="test-key", client=httpx.Client(transport=httpx.MockTransport(transport)))


def test_image_prices_are_parsed_and_text_requests_ignore_them():
    price = budget.parse_price(painter())
    assert price.image_input_rate == Decimal("0.0000003")
    assert price.image_output_rate == Decimal("0.00003")
    # A text-only request is bounded exactly as before.
    plain = budget.parse_price(endpoint())
    assert (plain.image_input_rate, plain.image_output_rate) == (0, 0)


def test_image_request_pins_one_endpoint_and_reserves_its_worst_case(monkeypatch):
    monkeypatch.setattr(budget, "model_prices", lambda model: [budget.parse_price(painter())])
    call_id, request = budget.prepare_image_request("google/gemini-2.5-flash-image", "A barn.", "16:9")
    assert request == {
        "model": "google/gemini-2.5-flash-image", "prompt": "A barn.", "aspect_ratio": "16:9", "n": 1,
        "provider": {"only": ["google-vertex/global"], "allow_fallbacks": False},
    }
    reserved = budget.status()["reserved_usd"]
    # Every output token at the image rate plus the text and reasoning rates.
    assert reserved >= 8192 * (0.00003 + 0.0000025 + 0.0000025)
    assert reserved < 0.30


def test_flex_tiers_are_skipped_unless_nothing_else_is_left(monkeypatch):
    flex = budget.parse_price(endpoint(tag="google-ai-studio/flex", pricing={"prompt": "0.0000001", "completion": "0.0000001"}))
    standard = budget.parse_price(endpoint(tag="google-ai-studio"))
    assert budget.interactive([flex, standard]) == [standard]
    assert budget.interactive([flex]) == [flex]


def test_an_endpoint_without_an_image_price_cannot_paint(monkeypatch):
    monkeypatch.setattr(budget, "model_prices", lambda model: [budget.parse_price(endpoint())])
    with pytest.raises(budget.BudgetConfigError, match="make images"):
        budget.prepare_image_request("test/model", "A barn.", "16:9")
    assert budget.status()["call_count"] == 0


def test_painting_settles_the_reported_cost_and_never_retries(monkeypatch):
    monkeypatch.setattr(budget, "model_prices", lambda model: [budget.parse_price(painter())])
    captured = []
    monkeypatch.setattr(models, "image_client", lambda: image_sdk(captured))
    raw, media = models.generate_image("A barn.", "google/gemini-2.5-flash-image")
    assert raw.startswith(b"\x89PNG") and media == "image/png"
    assert len(captured) == 1 and captured[0]["provider"]["only"] == ["google-vertex/global"]
    status = budget.status()
    assert status["spent_usd"] == pytest.approx(0.0388) and status["reserved_usd"] == 0


def test_a_failed_painting_keeps_its_reservation(monkeypatch):
    monkeypatch.setattr(budget, "model_prices", lambda model: [budget.parse_price(painter())])
    captured = []
    monkeypatch.setattr(models, "image_client", lambda: image_sdk(captured, status=503))
    with pytest.raises(Exception):
        models.generate_image("A barn.", "google/gemini-2.5-flash-image")
    assert len(captured) == 1
    assert budget.status()["reserved_usd"] > 0


def test_byok_painting_blocks_later_calls(monkeypatch):
    monkeypatch.setattr(budget, "model_prices", lambda model: [budget.parse_price(painter())])
    monkeypatch.setattr(models, "image_client", lambda: image_sdk([], is_byok=True))
    with pytest.raises(budget.BudgetConfigError, match="BYOK"):
        models.generate_image("A barn.", "google/gemini-2.5-flash-image")
    with pytest.raises(budget.BudgetExceeded):
        budget.prepare_image_request("google/gemini-2.5-flash-image", "Another.", "16:9")


def test_an_inline_image_is_bounded_without_counting_its_bytes(monkeypatch):
    monkeypatch.setattr(budget, "model_prices", lambda model: [budget.parse_price(endpoint(
        pricing={"prompt": "0.000001", "completion": "0.000002", "image": "0.000004"}))])
    big = "data:image/png;base64," + "A" * 2_000_000  # Its bytes would bound 4M tokens.
    messages = [{"role": "user", "content": [{"type": "text", "text": "Find the barn."},
                                             {"type": "image_url", "image_url": {"url": big}}]}]
    _, params = budget.prepare_request(messages, {"model": "test/model", "max_tokens": 1000})
    reserved = budget.status()["reserved_usd"]
    # The image is charged IMAGE_INPUT_TOKENS at the image rate, not its length.
    assert reserved > budget.IMAGE_INPUT_TOKENS * 0.000004
    assert reserved < 0.1
    assert params["provider"]["only"] == ["test-provider/exact-endpoint"]


@pytest.mark.parametrize("part", [
    {"type": "image_url", "image_url": {"url": "https://example.com/barn.png"}},
    {"type": "image_url", "image_url": {"url": IMAGE_URL, "detail": "high"}},
    {"type": "input_audio", "input_audio": {"data": "abc", "format": "wav"}},
    {"type": "file", "file": {"file_data": "abc"}},
])
def test_only_inline_images_and_text_are_accepted(monkeypatch, part):
    monkeypatch.setattr(budget, "model_prices", lambda _: pytest.fail("No pricing lookup needed"))
    with pytest.raises(budget.BudgetConfigError, match="inline images"):
        budget.prepare_request([{"role": "user", "content": [part]}], {"model": "test/model", "max_tokens": 10})


def test_too_many_images_are_refused(monkeypatch):
    monkeypatch.setattr(budget, "model_prices", lambda _: pytest.fail("No pricing lookup needed"))
    parts = [{"type": "image_url", "image_url": {"url": IMAGE_URL}}] * (budget.MAX_INPUT_IMAGES + 1)
    with pytest.raises(budget.BudgetConfigError, match="at most"):
        budget.prepare_request([{"role": "user", "content": parts}], {"model": "test/model", "max_tokens": 10})


def test_vision_call_goes_through_the_guard(monkeypatch):
    monkeypatch.setattr(budget, "model_prices", lambda model: [budget.parse_price(endpoint())])
    captured = []

    def transport(request):
        captured.append(json.loads(request.content))
        payload = reply(content=None)
        payload["choices"][0]["message"]["content"] = json.dumps({"colour": "red"})
        payload.update(id="gen-test", created=1, object="chat.completion", system_fingerprint=None)
        payload["choices"][0].update(index=0, logprobs=None)
        return httpx.Response(200, json=payload)

    sdk = OpenRouter(api_key="test-key", client=httpx.Client(transport=httpx.MockTransport(transport)))
    model = models.BudgetedChatOpenRouter(model="test/model", max_tokens=models.VISION_MAX_OUTPUT_TOKENS,
                                         client=sdk, openrouter_api_key="test-key", disable_streaming=True)
    monkeypatch.setattr(models, "build_model", lambda *args: model)

    class Colour(BaseModel):
        colour: str

    message = HumanMessage(content=[{"type": "text", "text": "Which colour?"},
                                    {"type": "image_url", "image_url": {"url": IMAGE_URL}}])
    assert models.vision_structured_call(Colour, [message], "test/model") == {"colour": "red"}
    sent = captured[0]
    assert sent["messages"][0]["content"][1] == {"type": "image_url", "image_url": {"url": IMAGE_URL}}
    assert sent["max_tokens"] == models.VISION_MAX_OUTPUT_TOKENS
    assert budget.status()["spent_usd"] == 0.01


def test_a_refused_painting_releases_its_reservation(monkeypatch):
    monkeypatch.setattr(budget, "model_prices", lambda model: [budget.parse_price(painter())])
    monkeypatch.setattr(models, "image_client", lambda: image_sdk([], status=404))
    with pytest.raises(Exception):
        models.generate_image("A barn.", "google/gemini-2.5-flash-image")
    assert budget.status()["reserved_usd"] == 0
