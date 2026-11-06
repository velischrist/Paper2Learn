from decimal import Decimal

from app import budget, models


def test_budget_endpoint_is_local_and_shared_across_requests(client, monkeypatch):
    monkeypatch.setenv("PAPER2LEARN_API_BUDGET_USD", "5")
    monkeypatch.setattr(budget, "urlopen", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("No network")))
    call = budget.reserve("test/model", Decimal("0.50"))
    budget.settle(call, "0.20")
    budget.reserve("test/model", Decimal("0.40"))

    response = client.get("/budget")

    assert response.status_code == 200
    assert response.json() == {
        "limit_usd": 5, "spent_usd": 0.2, "reserved_usd": 0.4,
        "remaining_usd": 4.4, "blocked": False, "call_count": 2,
        "uncertain_calls": 0, "mock": False,
        "session_id": None, "session_spent_usd": None,
        "session_reserved_usd": None, "unassigned_spent_usd": 0.2,
    }
    assert client.get("/budget").json() == response.json()


def test_invalid_budget_is_explained_by_status_endpoint(client, monkeypatch):
    monkeypatch.setenv("PAPER2LEARN_API_BUDGET_USD", "-1")
    response = client.get("/budget")
    assert response.status_code == 503
    assert "budget" in response.json()["detail"].lower()


def test_budget_session_query_is_validated_and_never_reassigns_legacy_spend(
    client, paper_pdf, fake_model, monkeypatch
):
    from tests.conftest import valid_guide_payload

    fake_model[0].append(valid_guide_payload())
    session_id = client.post("/sessions", files={"file": ("paper.pdf", paper_pdf)}).json()["id"]
    legacy = budget.reserve("test/model", Decimal("0.50"))
    budget.settle(legacy, "0.20")
    with budget.for_session(session_id):
        current = budget.reserve("test/model", Decimal("0.30"))
        budget.settle(current, "0.10")
    assert client.get("/budget?session_id=missing").status_code == 404
    response = client.get("/budget", params={"session_id": session_id}).json()
    assert response["session_id"] == session_id
    assert response["session_spent_usd"] == 0.1
    assert response["spent_usd"] == 0.3
    assert response["unassigned_spent_usd"] == 0.2
    monkeypatch.setenv("PAPER2LEARN_API_BUDGET_USD", "none")
    uncapped = client.get("/budget", params={"session_id": session_id}).json()
    assert uncapped["limit_usd"] is None
    assert uncapped["remaining_usd"] is None
    assert uncapped["session_spent_usd"] == 0.1
    assert not uncapped["blocked"]


def test_mock_upload_and_tools_work_with_zero_budget_without_model_calls(client, paper_pdf, monkeypatch):
    monkeypatch.setenv("PAPER2LEARN_MOCK_LLM", "true")
    monkeypatch.setenv("PAPER2LEARN_API_BUDGET_USD", "0")
    monkeypatch.setattr(models, "build_model", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("No model calls")))
    monkeypatch.setattr(budget, "urlopen", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("No network")))
    created = client.post("/sessions", files={"file": ("paper.pdf", paper_pdf)})
    session_id = created.json()["id"]
    assert client.get(f"/sessions/{session_id}").json()["status"] == "ready"
    client.post(f"/sessions/{session_id}/messages", json={"content": "A visual and a quiz", "request_id": "mock"})
    session = client.get(f"/sessions/{session_id}").json()
    assert session["chat_status"] == "idle"
    assert len(session["visuals"]) == len(session["quizzes"]) == 1
    assert client.get("/budget").json()["call_count"] == 0


def test_budget_failure_reaches_the_learner_without_losing_its_explanation(client, paper_pdf, fake_model):
    fake_model[0].append(budget.BudgetExceeded("API budget reached. No model call was sent."))
    created = client.post("/sessions", files={"file": ("paper.pdf", paper_pdf)})
    session = client.get(f"/sessions/{created.json()['id']}").json()
    assert session["status"] == "failed"
    assert session["error"] == "API budget reached. No model call was sent."
