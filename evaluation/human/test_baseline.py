"""Free tests; run with the existing backend virtual environment."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from baseline import ChatRequest, Store, answer_request, budget, create_app, export_baseline


class BaselineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.pdf = (Path(__file__).resolve().parents[2] / "frontend/e2e/sample-paper.pdf").read_bytes()

    def client(self, mock=True):
        app = create_app(self.folder / "data", mock=mock)
        return app, TestClient(app, base_url="http://localhost:8768")

    def upload(self, client):
        response = client.post("/api/sessions", files={"file": ("study.pdf", self.pdf, "application/pdf")}, data={"background": "Some statistics"})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_upload_extracts_without_call_and_mock_chat_persists(self):
        app, client = self.client()
        with patch("baseline.models.get_chat_model", side_effect=AssertionError("No paid calls")), patch("baseline.budget.status", side_effect=AssertionError("Mock must not touch budget")):
            session = self.upload(client)
            self.assertEqual(session["requests"], [])
            self.assertNotIn("background", session)
            self.assertEqual(len(session["paper_sha256"]), 64)
            result = client.post(f"/api/sessions/{session['id']}/chat", json={"request_id": "turn1", "text": "Explain the main idea"})
            self.assertEqual(result.status_code, 202)
            saved = client.get(f"/api/sessions/{session['id']}").json()
            self.assertEqual(saved["requests"][0]["status"], "complete")
            self.assertIn("Mock reply", saved["requests"][0]["answer"])
            self.assertTrue(client.get("/api/budget").json()["mock"])
            self.assertEqual(client.get(saved["pdf_url"]).content, self.pdf)
        restarted = Store(self.folder / "data")
        self.assertEqual(restarted.public(session["id"])["requests"], saved["requests"])

    def test_real_path_uses_same_model_guard_scope_and_full_paper_no_tools(self):
        app, client = self.client(mock=False)
        session = self.upload(client)
        seen = []
        class Fake:
            def invoke(self, messages):
                seen.append((messages, budget._session_id.get()))
                return AIMessage(content="A plain paper answer.", usage_metadata={"input_tokens": 10, "output_tokens": 5, "total_tokens": 15})
        with patch("baseline.models.get_chat_model", return_value=Fake()), patch("baseline.models.config_error", return_value=None):
            request = {"request_id": "once", "text": "Explain it"}
            client.post(f"/api/sessions/{session['id']}/chat", json=request)
            client.post(f"/api/sessions/{session['id']}/chat", json=request)
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0][1], "baseline:" + session["id"])
        self.assertIn("Page 1", seen[0][0][1].content)
        self.assertIn("Some statistics", seen[0][0][1].content)
        self.assertEqual(seen[0][0][-1].content, "Explain it")
        self.assertIsNone(budget._session_id.get())

    def test_failed_request_never_automatically_replays_and_explicit_retry_is_new(self):
        app, client = self.client(mock=False)
        session = self.upload(client)
        calls = []
        class Failing:
            def invoke(self, messages):
                calls.append(1)
                raise TimeoutError("PRIVATE_PROVIDER_DATA")
        url = f"/api/sessions/{session['id']}/chat"
        request = {"request_id": "failed", "text": "Explain it"}
        with patch("baseline.models.get_chat_model", return_value=Failing()), patch("baseline.models.config_error", return_value=None):
            client.post(url, json=request)
            client.post(url, json=request)
            self.assertEqual(len(calls), 1)
            retry = {"request_id": "retry", "text": "Explain it", "retry_of": "failed"}
            client.post(url, json=retry)
            client.post(url, json=retry)
            self.assertEqual(len(calls), 2)
            self.assertEqual(client.post(url, json={**retry, "request_id": "another"}).status_code, 409)
        state = client.get(f"/api/sessions/{session['id']}").json()
        self.assertNotIn("PRIVATE_PROVIDER_DATA", json.dumps(state))
        self.assertEqual(state["requests"][0]["status"], "failed")

    def test_pending_request_blocks_concurrency_and_restarts_as_failed(self):
        store = Store(self.folder / "data")
        session = store.create("paper.pdf", self.pdf, "", mock=True)
        self.assertTrue(store.begin(session["id"], ChatRequest(request_id="a", text="One"), True))
        self.assertFalse(store.begin(session["id"], ChatRequest(request_id="a", text="One"), True))
        with self.assertRaises(Exception) as caught:
            store.begin(session["id"], ChatRequest(request_id="b", text="Two"), True)
        self.assertEqual(caught.exception.status_code, 409)
        recovered = Store(self.folder / "data").public(session["id"])
        self.assertEqual(recovered["requests"][0]["status"], "failed")
        self.assertIn("may have incurred", recovered["requests"][0]["error"])

    def test_reused_id_different_question_rejected_and_mode_not_silently_switched(self):
        app, client = self.client()
        session = self.upload(client)
        store = app.state.store
        store.begin(session["id"], ChatRequest(request_id="fixed", text="First"), True)
        for payload, mock in [(ChatRequest(request_id="fixed", text="Other"), True), (ChatRequest(request_id="new", text="First"), False)]:
            with self.assertRaises(Exception) as caught:
                store.begin(session["id"], payload, mock)
            self.assertEqual(caught.exception.status_code, 409)

    def test_upload_and_local_routes_reject_invalid_requests(self):
        app, client = self.client()
        self.assertEqual(client.post("/api/sessions", files={"file": ("bad.pdf", b"not a pdf")}).status_code, 400)
        self.assertEqual(client.get("/api/config", headers={"Host": "external.example"}).status_code, 403)
        self.assertEqual(client.post("/api/sessions", headers={"Origin": "https://external.example"}, files={"file": ("paper.pdf", self.pdf)}).status_code, 403)
        self.assertEqual(client.get("/api/sessions/../../paper").status_code, 404)
        self.assertEqual(client.get("/baseline.sqlite3").status_code, 404)
        self.assertEqual(client.get("/api/sessions/not-valid/paper").status_code, 404)

    def test_export_omits_conversation_background_and_contains_reproducibility(self):
        app, client = self.client()
        session = self.upload(client)
        client.post(f"/api/sessions/{session['id']}/chat", json={"request_id": "x", "text": "PRIVATE_QUESTION"})
        output = self.folder / "export.json"
        export_baseline(self.folder / "data", output)
        raw = output.read_text()
        self.assertNotIn("PRIVATE_QUESTION", raw)
        self.assertNotIn("Some statistics", raw)
        result = json.loads(raw)["sessions"][0]
        self.assertEqual(result["completed_replies"], 1)
        self.assertIn("paper_sha256", result)
        self.assertIn("prompt_sha256", result)
        self.assertIn("model_name", result)
        self.assertTrue(result["mock"])

    def test_budget_settings_are_not_repurposed_for_baseline_storage(self):
        with patch.dict(os.environ, {"PAPER2LEARN_DATA_DIR": "original-relative-budget-location"}):
            create_app(self.folder / "separate-baseline", mock=True)
            self.assertEqual(os.environ["PAPER2LEARN_DATA_DIR"], "original-relative-budget-location")
            self.assertFalse((self.folder / "separate-baseline" / "budget.sqlite3").exists())


if __name__ == "__main__":
    unittest.main()
