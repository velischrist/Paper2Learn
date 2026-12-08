import asyncio
import io
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from types import SimpleNamespace

import pytest
import httpx
from openrouter import OpenRouter

from app import budget, generation, ingestion, models, storage
from app.schemas import Guide, Paper, Passage, QuizDraft
from tests.conftest import valid_guide_payload


@pytest.fixture(autouse=True)
def isolated_budget(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER2LEARN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PAPER2LEARN_API_BUDGET_USD", "5.00")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    budget._price_cache.clear()
    def no_network(*args, **kwargs):
        pytest.fail("Budget tests must use fake transport; network access is forbidden.")
    monkeypatch.setattr(budget, "urlopen", no_network)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", no_network)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", no_network)


def endpoint(**changes):
    return {
        "tag": "test-provider/exact-endpoint",
        "pricing": {"prompt": "0.000001", "completion": "0.000002", "request": "0"},
        "context_length": 100000,
        "max_completion_tokens": 50000,
        "supported_parameters": ["max_tokens", "tools", "response_format", "structured_outputs"],
        **changes,
    }


def reply(cost=0.01, **changes):
    return {
        "model": "test/model",
        "choices": [{"message": {"role": "assistant", "content": "An explanation."}, "finish_reason": "stop"}],
        "usage": {"cost": cost, "prompt_tokens": 50, "completion_tokens": 10, "total_tokens": 60},
        **changes,
    }


def guarded_model(monkeypatch, responses):
    monkeypatch.setattr(budget, "model_prices", lambda model: [budget.parse_price(endpoint())])
    sent = []

    def send(**kwargs):
        sent.append(kwargs)
        result = responses.pop(0)
        if isinstance(result, BaseException):
            raise result
        return result

    model = models.BudgetedChatOpenRouter(
        model="test/model", max_tokens=32000, disable_streaming=True,
        client=SimpleNamespace(chat=SimpleNamespace(send=send)),
        openrouter_api_key="test-key",
    )
    return model, sent


def test_default_is_five_dollars_and_zero_stops_calls(monkeypatch):
    monkeypatch.delenv("PAPER2LEARN_API_BUDGET_USD")
    assert budget.status()["limit_usd"] == 5
    monkeypatch.setenv("PAPER2LEARN_API_BUDGET_USD", "0")
    with pytest.raises(budget.BudgetExceeded):
        budget.reserve("test/model", Decimal("0"))


@pytest.mark.parametrize("value", ["none", "NONE", " None "])
def test_explicit_uncapped_configuration_still_records_charges(monkeypatch, value):
    monkeypatch.setenv("PAPER2LEARN_API_BUDGET_USD", value)
    with budget.for_session("one"):
        call = budget.reserve("test/model", Decimal("20"))
        budget.settle(call, "10")
    result = budget.status("one")
    assert result["limit_usd"] is None
    assert result["remaining_usd"] is None
    assert result["spent_usd"] == result["session_spent_usd"] == 10
    assert not result["blocked"]


def test_uncapped_configuration_keeps_unsupported_billing_block(monkeypatch):
    monkeypatch.setenv("PAPER2LEARN_API_BUDGET_USD", "none")
    call = budget.reserve("test/model", Decimal("20"))
    budget.block_unbounded_billing(call)
    with pytest.raises(budget.BudgetExceeded):
        budget.reserve("test/model", Decimal("1"))


def test_legacy_ledger_migration_keeps_old_calls_unassigned(tmp_path):
    with sqlite3.connect(tmp_path / "budget.sqlite3") as db:
        db.execute("""CREATE TABLE calls (
            id TEXT PRIMARY KEY, model TEXT NOT NULL, reserved_nanos INTEGER NOT NULL,
            cost_nanos INTEGER, state TEXT NOT NULL, created REAL NOT NULL
        )""")
        db.execute("INSERT INTO calls VALUES ('old', 'test/model', 500000000, 200000000, 'complete', 1)")
    with budget.for_session("new-session"):
        call = budget.reserve("test/model", Decimal("0.30"))
        budget.settle(call, "0.10")
    result = budget.status("new-session")
    assert result["spent_usd"] == 0.3
    assert result["session_spent_usd"] == 0.1
    assert result["unassigned_spent_usd"] == 0.2
    with budget.connect() as db:
        assert db.execute("SELECT session_id FROM calls WHERE id = 'old'").fetchone()[0] is None


def test_session_scope_nesting_restores_outer_context_without_double_counting():
    with budget.for_session("first"):
        outer = budget.reserve("test/model", Decimal("1"))
        budget.settle(outer, "0.10")
        with budget.for_session("second"):
            inner = budget.reserve("test/model", Decimal("1"))
            budget.settle(inner, "0.20")
        after = budget.reserve("test/model", Decimal("1"))
    budget.reserve("test/model", Decimal("1"))
    assert budget.status("first")["session_spent_usd"] == 0.1
    assert budget.status("first")["session_reserved_usd"] == 1
    assert budget.status("second")["session_spent_usd"] == 0.2
    budget.settle(after, "0.30")
    assert budget.status("first")["session_spent_usd"] == 0.4
    assert budget.status()["spent_usd"] == 0.6
    assert budget.status()["reserved_usd"] == 1


def test_confirmed_spend_does_not_follow_reservation_fluctuations():
    with budget.for_session("one"):
        first = budget.reserve("test/model", Decimal("1.5"))
        assert budget.status("one")["session_spent_usd"] == 0
        budget.settle(first, "0.10")
        second = budget.reserve("test/model", Decimal("2"))
        assert budget.status("one")["session_spent_usd"] == 0.1
        budget.settle(second, "0.05")
    assert budget.status("one")["session_spent_usd"] == 0.15
    assert budget.status("one")["session_reserved_usd"] == 0


def test_parallel_sessions_do_not_mix_billing_context():
    together = Barrier(2)

    def charge(session_id, cost):
        with budget.for_session(session_id):
            together.wait(timeout=5)
            call = budget.reserve("test/model", Decimal("1"))
            budget.settle(call, cost)

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(charge, "first", "0.10")
        second = executor.submit(charge, "second", "0.20")
        first.result()
        second.result()
    assert budget.status("first")["session_spent_usd"] == 0.1
    assert budget.status("second")["session_spent_usd"] == 0.2
    assert budget.status()["spent_usd"] == 0.3
    assert budget.status()["unassigned_spent_usd"] == 0


@pytest.mark.parametrize("value", ["", "-1", "NaN", "Infinity", "not money", "1000001"])
def test_invalid_limit_fails_closed(monkeypatch, value):
    monkeypatch.setenv("PAPER2LEARN_API_BUDGET_USD", value)
    with pytest.raises(budget.BudgetConfigError):
        budget.status()


def test_exact_limit_is_allowed_and_next_call_is_blocked():
    call = budget.reserve("test/model", Decimal("5"))
    assert budget.status()["remaining_usd"] == 0
    with pytest.raises(budget.BudgetExceeded):
        budget.reserve("test/model", Decimal("0.000000001"))
    budget.settle(call, "0.50")
    assert budget.status()["remaining_usd"] == 4.5


def test_reservation_survives_connections_and_does_not_double_settle():
    call = budget.reserve("test/model", Decimal("1"))
    budget.mark_uncertain(call)
    assert budget.status()["reserved_usd"] == 1
    assert budget.status()["uncertain_calls"] == 1
    budget.settle(call, "0.25")
    budget.settle(call, "0.8")
    assert budget.status()["spent_usd"] == 0.25
    assert budget.status()["reserved_usd"] == 0


@pytest.mark.parametrize("cost", [None, "NaN", "-1", "unknown"])
def test_unknown_cost_never_releases_allowance(cost):
    call = budget.reserve("test/model", Decimal("1"))
    budget.settle(call, cost)
    assert budget.status()["reserved_usd"] == 1
    assert budget.status()["uncertain_calls"] == 1


def test_concurrent_calls_cannot_claim_the_same_allowance():
    def attempt(_):
        try:
            budget.reserve("test/model", Decimal("1"))
            return True
        except budget.BudgetExceeded:
            return False

    with ThreadPoolExecutor(max_workers=10) as executor:
        results = list(executor.map(attempt, range(12)))
    assert sum(results) == 5
    assert budget.status()["reserved_usd"] == 5


def test_provider_overrun_is_recorded_and_stops_future_calls():
    call = budget.reserve("test/model", Decimal("0.1"))
    with pytest.raises(budget.BudgetExceeded, match="exceeded"):
        budget.settle(call, "0.2")
    assert budget.status()["spent_usd"] == 0.2
    assert budget.status()["blocked"]
    with pytest.raises(budget.BudgetExceeded):
        budget.reserve("test/model", Decimal("0.01"))


def test_prices_include_cache_write_and_all_time_or_context_tiers():
    price = budget.parse_price(endpoint(pricing={
        "prompt": "0.000001", "completion": "0.000002", "discount": 0.5,
        "input_cache_write": "0.000003", "input_cache_write_1h": "0.000004",
        "overrides": [{"min_prompt_tokens": 200000, "prompt": "0.000006", "completion": "0.000008"},
                      {"utc_start": 1200, "utc_end": 1400, "input_cache_write": "0.000009"}],
    }))
    assert price.input_rate == Decimal("0.000009")
    assert price.output_rate == Decimal("0.000008")


@pytest.mark.parametrize("extra", [
    {"request": "1"}, {"future_fee": "1"}, {"completion": "NaN"},
    {"prompt": "-1"}, {"overrides": "bad"},
    {"prompt": None, "input_cache_read": "0.0000001"},
    {"completion": None, "overrides": [{"min_prompt_tokens": 100, "completion": "0.000003"}]},
])
def test_unsupported_or_invalid_prices_are_rejected(extra):
    entry = endpoint()
    entry["pricing"].update(extra)
    with pytest.raises(budget.BudgetConfigError):
        budget.parse_price(entry)


def test_price_refresh_is_public_and_stale_cache_is_not_used(monkeypatch):
    now = [10.0]
    monkeypatch.setattr(budget.time, "monotonic", lambda: now[0])
    seen = []

    def fetch(url, timeout):
        seen.append((url, timeout))
        return io.BytesIO(json.dumps({"data": {"endpoints": [endpoint()]}}).encode())

    monkeypatch.setattr(budget, "urlopen", fetch)
    assert budget.model_prices("test/model")
    assert budget.model_prices("test/model")
    assert seen == [("https://openrouter.ai/api/v1/models/test/model/endpoints", 15)]
    now[0] += budget.PRICE_TTL_SECONDS + 1
    monkeypatch.setattr(budget, "urlopen", lambda *a, **k: (_ for _ in ()).throw(OSError("offline")))
    with pytest.raises(budget.BudgetConfigError, match="No model call was sent"):
        budget.model_prices("test/model")


def test_payload_includes_history_schema_and_tools_in_reservation(monkeypatch):
    monkeypatch.setattr(budget, "model_prices", lambda model: [budget.parse_price(endpoint())])
    params = {"model": "test/model", "max_tokens": 100}
    simple, _ = budget.prepare_request([{"role": "user", "content": "hello"}], params)
    with budget.connect() as db:
        before = db.execute("SELECT reserved_nanos FROM calls WHERE id = ?", (simple,)).fetchone()[0]
    richer = {**params, "tools": [{"type": "function", "function": {"name": "read", "description": "long" * 1000}}],
              "response_format": {"type": "json_schema", "json_schema": {"schema": {"description": "more" * 1000}}}}
    second, guarded = budget.prepare_request([{"role": "system", "content": "context" * 1000},
                                             {"role": "user", "content": "hello"}], richer)
    with budget.connect() as db:
        after = db.execute("SELECT reserved_nanos FROM calls WHERE id = ?", (second,)).fetchone()[0]
    assert after > before
    assert guarded["provider"]["only"] == ["test-provider/exact-endpoint"]
    assert guarded["provider"]["allow_fallbacks"] is False
    assert guarded["provider"]["require_parameters"] is True
    assert guarded["provider"]["max_price"]["request"] == "0"


def test_json_schema_request_skips_equally_priced_endpoint_without_structured_outputs(monkeypatch):
    no_schema = endpoint(tag="a-provider", supported_parameters=["max_tokens", "tools", "response_format"])
    monkeypatch.setattr(budget, "model_prices", lambda model: [budget.parse_price(no_schema),
                                                               budget.parse_price(endpoint())])
    params = {"model": "test/model", "max_tokens": 100,
              "response_format": {"type": "json_schema", "json_schema": {"schema": {}}}}
    _, guarded = budget.prepare_request([{"role": "user", "content": "hello"}], params)
    assert guarded["provider"]["only"] == ["test-provider/exact-endpoint"]
    _, plain = budget.prepare_request([{"role": "user", "content": "hello"}],
                                      {"model": "test/model", "max_tokens": 100})
    assert plain["provider"]["only"] == ["a-provider"]


@pytest.mark.parametrize("extra", [{"plugins": [{"id": "web"}]}, {"n": 2}, {"stream": True}, {"max_tokens": None}, {"model": "openrouter/auto:online"}])
def test_unsupported_request_cannot_send_or_reserve(monkeypatch, extra):
    monkeypatch.setattr(budget, "model_prices", lambda _: pytest.fail("No pricing lookup needed"))
    with pytest.raises(budget.BudgetConfigError):
        budget.prepare_request([{"role": "user", "content": "hello"}],
                               {"model": "test/model", "max_tokens": 100, **extra})
    assert budget.status()["call_count"] == 0


def test_sdk_send_has_no_retries_and_actual_cost_releases_reservation(monkeypatch):
    model, sent = guarded_model(monkeypatch, [reply()])
    assert model.invoke("explain").content == "An explanation."
    assert sent[0]["retries"] is None
    assert sent[0]["provider"]["allow_fallbacks"] is False
    assert budget.status()["spent_usd"] == 0.01
    assert budget.status()["reserved_usd"] == 0


def test_timeout_reservation_is_kept_and_retry_claims_fresh_allowance(monkeypatch):
    model, sent = guarded_model(monkeypatch, [TimeoutError("provider outcome unknown"), reply()])
    with pytest.raises(TimeoutError):
        model.invoke("explain")
    held = budget.status()["reserved_usd"]
    assert held > 0
    assert len(sent) == 1
    model.invoke("explain")
    assert len(sent) == 2
    assert budget.status()["reserved_usd"] == held
    assert budget.status()["call_count"] == 2


def test_byok_detection_persistently_blocks_later_transport_calls(monkeypatch):
    byok = reply()
    byok["usage"].update(is_byok=True, cost=0)
    model, sent = guarded_model(monkeypatch, [byok, reply()])
    with pytest.raises(budget.BudgetConfigError, match="BYOK"):
        model.invoke("explain")
    assert budget.status()["blocked"]
    assert budget.status()["reserved_usd"] > 0
    assert budget.status()["spent_usd"] == 0
    # A new connection observes the block after the model's exception handler.
    with budget.connect() as db:
        assert db.execute("SELECT state FROM calls").fetchone()["state"] == "blocked"
    with pytest.raises(budget.BudgetExceeded, match="unsupported billing"):
        model.invoke("try again")
    assert len(sent) == 1


def test_budget_blocks_transport_and_async_uses_same_guard(monkeypatch):
    model, sent = guarded_model(monkeypatch, [reply()])
    monkeypatch.setenv("PAPER2LEARN_API_BUDGET_USD", "0")
    with pytest.raises(budget.BudgetExceeded):
        asyncio.run(model.ainvoke("explain"))
    assert not sent


def test_every_teacher_graph_iteration_is_charged(client, paper_pdf, fake_model, monkeypatch):
    responses, _ = fake_model
    responses.append(valid_guide_payload())
    session = client.post("/sessions", files={"file": ("paper.pdf", paper_pdf)}).json()
    tool_reply = reply(choices=[{"message": {
        "role": "assistant", "content": "", "tool_calls": [{"id": "read1", "type": "function", "function": {
            "name": "read_paper_sections", "arguments": '{"query": "attention"}'}}],
    }, "finish_reason": "tool_calls"}])
    model, sent = guarded_model(monkeypatch, [tool_reply, reply()])
    monkeypatch.setattr(models, "get_chat_model", lambda: model)
    client.post(f"/sessions/{session['id']}/messages", json={"content": "Explain attention.", "request_id": "one"})
    result = client.get(f"/sessions/{session['id']}").json()
    assert result["chat_status"] == "idle"
    assert len(sent) == 2
    assert budget.status()["call_count"] == 2
    assert budget.status()["spent_usd"] == 0.02
    assert budget.status(session["id"])["session_spent_usd"] == 0.02
    assert budget.status()["unassigned_spent_usd"] == 0


def test_langgraph_specialist_repair_and_retry_keep_session_attribution(
    client, paper_pdf, monkeypatch
):
    page_count, passages = ingestion.extract_passages(paper_pdf)
    session_id = storage.create_session("paper.pdf", paper_pdf, page_count, passages, "", False)
    storage.save_guide(session_id, generation.mock_guide(storage.get_paper(session_id)))
    quiz = {"title": "Practice", "questions": [
        {"prompt": f"Question {i}?", "options": ["A", "B", "C", "D"],
         "correct_option": 0, "explanation": "A is correct."} for i in range(3)
    ]}
    responses = [
        reply(choices=[{"message": {"role": "assistant", "content": "", "tool_calls": [
            {"id": "quiz1", "type": "function", "function": {
                "name": "create_quiz", "arguments": '{"learning_objective":"attention"}'}}
        ]}, "finish_reason": "tool_calls"}]),
        reply(choices=[{"message": {"role": "assistant", "content": "{}"}, "finish_reason": "stop"}]),
        reply(choices=[{"message": {"role": "assistant", "content": json.dumps(quiz)}, "finish_reason": "stop"}]),
        reply(), TimeoutError("unknown outcome"), reply(),
    ]
    model, sent = guarded_model(monkeypatch, responses)
    monkeypatch.setattr(models, "get_chat_model", lambda: model)
    monkeypatch.setattr(models, "build_model", lambda *args: model)
    client.post(f"/sessions/{session_id}/messages", json={"content": "Quiz me", "request_id": "quiz"})
    session = client.get(f"/sessions/{session_id}").json()
    assert session["chat_status"] == "idle"
    assert len(session["quizzes"]) == 1
    assert budget.status(session_id)["session_spent_usd"] == 0.04
    assert budget.status()["call_count"] == 4
    client.post(f"/sessions/{session_id}/messages", json={"content": "Explain it", "request_id": "followup"})
    assert client.get(f"/sessions/{session_id}").json()["chat_status"] == "failed"
    client.post(f"/sessions/{session_id}/messages/retry")
    result = budget.status(session_id)
    assert result["session_spent_usd"] == 0.05
    assert result["session_reserved_usd"] > 0
    assert result["unassigned_spent_usd"] == 0
    assert len(sent) == result["call_count"] == 6


def test_validation_repair_reserves_and_charges_each_request(monkeypatch):
    invalid = reply(choices=[{"message": {"role": "assistant", "content": "{}"}, "finish_reason": "stop"}])
    valid = reply(choices=[{"message": {"role": "assistant", "content": json.dumps(valid_guide_payload())}, "finish_reason": "stop"}])
    model, sent = guarded_model(monkeypatch, [invalid, valid])
    monkeypatch.setattr(models, "get_chat_model", lambda: model)
    paper = Paper(id="p", filename="test.pdf", file_path="test.pdf", page_count=1,
                  passages=[Passage(id="p1-1", page=1, text="Research text.")])
    result = generation.generate(Guide, "guide.md", "", paper, "")
    assert result.paper_title == "A Paper"
    assert len(sent) == 2
    assert budget.status()["spent_usd"] == 0.02
    assert "Previous output" in sent[1]["messages"][-2]["content"]


def test_filtered_specialist_fallback_reserves_and_charges_again(monkeypatch):
    filtered = reply(choices=[{"message": {"role": "assistant", "content": "{cut"}, "finish_reason": "content_filter"}])
    valid = reply(choices=[{"message": {"role": "assistant", "content": '{"from": "fallback"}'}, "finish_reason": "stop"}])
    model, sent = guarded_model(monkeypatch, [filtered, valid])
    monkeypatch.setattr(models, "get_chat_model", lambda: model)
    monkeypatch.setattr(models, "build_model", lambda *args: model)
    assert models.structured_call(QuizDraft, [], "test/specialist") == {"from": "fallback"}
    assert len(sent) == 2
    assert budget.status()["spent_usd"] == 0.02


@pytest.mark.parametrize("http_status", [200, 503])
def test_real_sdk_serializes_guarded_request_and_never_retries(monkeypatch, http_status):
    monkeypatch.setattr(budget, "model_prices", lambda model: [budget.parse_price(endpoint())])
    captured = []

    def transport(request):
        captured.append(json.loads(request.content))
        if http_status != 200:
            return httpx.Response(http_status, json={"error": {"message": "Unavailable", "code": 503}})
        payload = reply()
        payload.update(id="gen-test", created=1, object="chat.completion", system_fingerprint=None)
        payload["choices"][0].update(index=0, logprobs=None)
        return httpx.Response(200, json=payload)

    with httpx.Client(transport=httpx.MockTransport(transport)) as client:
        sdk = OpenRouter(api_key="test-key", client=client)
        model = models.BudgetedChatOpenRouter(model="test/model", max_tokens=32000,
                                             client=sdk, openrouter_api_key="test-key", disable_streaming=True)
        if http_status == 200:
            assert model.invoke("hello").content == "An explanation."
            assert budget.status()["spent_usd"] == 0.01
        else:
            with pytest.raises(Exception):
                model.invoke("hello")
            assert budget.status()["reserved_usd"] > 0
        assert len(captured) == 1
        assert captured[0]["provider"] == {
            "only": ["test-provider/exact-endpoint"], "allow_fallbacks": False,
            "require_parameters": True,
            "max_price": {"prompt": "1.000000", "completion": "2.000000", "request": "0"},
        }
        assert "retries" not in captured[0]


def test_endpoint_output_limit_and_budget_are_applied_before_send(monkeypatch):
    model, sent = guarded_model(monkeypatch, [reply()])
    monkeypatch.setattr(budget, "model_prices", lambda model: [budget.parse_price(endpoint(max_completion_tokens=10000))])
    model.invoke("hello")
    assert sent[0]["max_tokens"] == 10000
    monkeypatch.setenv("PAPER2LEARN_API_BUDGET_USD", "0.011")
    with pytest.raises(budget.BudgetExceeded):
        model.invoke("another message")
    assert len(sent) == 1


def test_json_schema_requests_skip_endpoints_without_structured_outputs(monkeypatch):
    # Equal prices, so without the check the alphabetically first endpoint would be
    # pinned, and OpenRouter answers "No endpoints found that can handle the
    # requested parameters". This happened with Amazon Bedrock for Claude Sonnet 5.5.
    json_mode_only = ["max_tokens", "tools", "response_format"]
    monkeypatch.setattr(budget, "model_prices", lambda model: [
        budget.parse_price(endpoint(tag="amazon-bedrock", supported_parameters=json_mode_only)),
        budget.parse_price(endpoint(tag="google-vertex/global")),
    ])
    schema = {"response_format": {"type": "json_schema", "json_schema": {"schema": {}}}}
    _, guarded = budget.prepare_request(
        [{"role": "user", "content": "hello"}], {"model": "test/model", "max_tokens": 100, **schema})
    assert guarded["provider"]["only"] == ["google-vertex/global"]

    # Requests without a schema may still use the cheaper-sorting endpoint.
    _, plain = budget.prepare_request(
        [{"role": "user", "content": "hello"}], {"model": "test/model", "max_tokens": 100})
    assert plain["provider"]["only"] == ["amazon-bedrock"]


def test_json_schema_request_without_any_structured_endpoint_is_not_sent(monkeypatch):
    monkeypatch.setattr(budget, "model_prices", lambda model: [budget.parse_price(
        endpoint(supported_parameters=["max_tokens", "response_format"]))])
    with pytest.raises(budget.BudgetConfigError, match="required parameters"):
        budget.prepare_request([{"role": "user", "content": "hello"}], {
            "model": "test/model", "max_tokens": 100,
            "response_format": {"type": "json_schema", "json_schema": {"schema": {}}}})
    assert budget.status()["call_count"] == 0


@pytest.mark.parametrize("http_status, held", [(404, False), (401, False), (429, False), (500, True), (503, True)])
def test_refused_requests_release_their_reservation_and_server_errors_keep_it(monkeypatch, http_status, held):
    """A refusal comes before any model runs, so nothing can be billed; a 5xx might."""
    monkeypatch.setattr(budget, "model_prices", lambda model: [budget.parse_price(endpoint())])

    def transport(request):
        return httpx.Response(http_status, json={"error": {"message": "Refused", "code": http_status}})

    with httpx.Client(transport=httpx.MockTransport(transport)) as client:
        sdk = OpenRouter(api_key="test-key", client=client)
        model = models.BudgetedChatOpenRouter(model="test/model", max_tokens=32000,
                                             client=sdk, openrouter_api_key="test-key", disable_streaming=True)
        with pytest.raises(Exception):
            model.invoke("hello")
    status = budget.status()
    assert (status["reserved_usd"] > 0) is held
    assert status["spent_usd"] == 0
    assert (status["uncertain_calls"] == 1) is held
    assert not status["blocked"]
