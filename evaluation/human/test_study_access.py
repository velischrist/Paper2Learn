"""Free deadline/access tests for both learning apps and ordinary unbound sessions."""
import io
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from fastapi import FastAPI
from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas
from app import main, study_access
from baseline import create_app


class StudyAccessTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.addCleanup(patch.stopall)
        patch.dict(os.environ, {"PAPER2LEARN_DATA_DIR": str(self.folder / "app"),
                                "PAPER2LEARN_MOCK_LLM": "true",
                                "PAPER2LEARN_STUDY_CONTROL_TOKEN": "private-control-secret"}).start()
        self.db = self.folder / "study.sqlite3"
        self.token = "private-study-resume-token"
        self.session_id = "a" * 32
        self.condition = "paper2learn"
        self.stamp = datetime.now(timezone.utc)
        self.state = {"stage": "ready", "paper_index": 0,
                      "papers": [{"condition": self.condition, "learning": {"started_at": self.stamp.isoformat()},
                                  "ready": {"response": {"app_session_id": self.session_id}}}]}
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute("CREATE TABLE sessions (token TEXT, state TEXT, config TEXT)")
            conn.execute("INSERT INTO sessions VALUES (?,?,?)", (self.token, json.dumps(self.state), json.dumps({"learning_seconds": 10})))

    def save(self):
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute("UPDATE sessions SET state=?", (json.dumps(self.state),))

    def bind(self):
        study_access.bind_session(self.condition, self.session_id, study_db=self.db,
                                  token=self.token, paper_index=0, return_url="http://127.0.0.1:8766")

    def get_status(self, seconds=0):
        return study_access.status(self.condition, self.session_id, now=self.stamp + timedelta(seconds=seconds))

    def test_unbound_does_not_need_study_registry(self):
        result = self.get_status()
        self.assertFalse(result["bound"])
        self.assertTrue(result["active"])
        self.assertFalse(study_access.registry_path().exists())

    def test_deadline_is_exact_and_does_not_reset_when_reread(self):
        self.bind()
        self.assertEqual(self.get_status()["reason"], "not_started")
        self.state["stage"] = "learning"
        self.save()
        active = self.get_status(9)
        self.assertTrue(active["active"])
        self.assertEqual(active["remaining_seconds"], 1)
        self.assertEqual(self.get_status(10)["reason"], "expired")
        self.assertFalse(self.get_status(10)["active"])
        self.assertEqual(self.get_status(100)["deadline"], active["deadline"])
        public = json.dumps(active)
        self.assertNotIn(self.token, public)
        self.assertNotIn(str(self.db), public)

    def test_stopping_or_advancing_paper_revokes_access(self):
        self.bind()
        for stage, index in (("stopped", 0), ("post", 0), ("learning", 1)):
            self.state.update(stage=stage, paper_index=index)
            self.save()
            self.assertFalse(self.get_status()["active"])
            self.assertEqual(self.get_status()["reason"], "finished")

    def test_missing_or_corrupt_source_fails_closed(self):
        self.bind()
        self.db.unlink()
        self.assertEqual(self.get_status()["reason"], "unavailable")
        self.assertFalse(self.get_status()["active"])
        study_access.registry_path().write_bytes(b"invalid database")
        self.assertFalse(self.get_status()["active"])

    def test_binding_is_immutable_and_return_url_local(self):
        self.bind()
        self.bind()
        with self.assertRaises(ValueError):
            study_access.bind_session(self.condition, self.session_id, study_db=self.db,
                                      token="another-run", paper_index=0, return_url="http://127.0.0.1:8766")
        with self.assertRaises(ValueError):
            study_access.bind_session(self.condition, "other", study_db=self.db,
                                      token=self.token, paper_index=0, return_url="https://example.com")

    def test_relative_data_path_is_anchored_to_backend(self):
        with patch.dict(os.environ, {"PAPER2LEARN_DATA_DIR": "relative-study-data"}):
            self.assertEqual(study_access.registry_path(), study_access.BACKEND / "relative-study-data/study_access.sqlite3")

    def test_learning_state_must_reference_this_bound_session(self):
        self.bind()
        self.state["stage"] = "learning"
        self.state["papers"][0]["ready"]["response"]["app_session_id"] = "different-session"
        self.save()
        self.assertFalse(self.get_status()["active"])

    def test_both_backends_gate_pdf_chat_tools_and_reloads(self):
        contents = io.BytesIO()
        pdf = canvas.Canvas(contents)
        for n in range(8):
            pdf.drawString(40, 740 - n * 24, "Study paper describes attention models and evidence from translation experiments.")
        pdf.save()
        for condition, application, prefix in (
                ("paper2learn", main.app, "/sessions"),
                ("baseline", create_app(self.folder / "baseline", mock=True), "/api/sessions")):
            with self.subTest(condition=condition), TestClient(application, base_url="http://127.0.0.1") as client:
                self.assertFalse(client.get(prefix + "/unknown/study-status").json()["bound"])
                created = client.post(prefix, files={"file": ("test.pdf", contents.getvalue(), "application/pdf")})
                self.assertEqual(created.status_code, 201, created.text)
                self.condition, self.session_id = condition, created.json()["id"]
                self.state.update(stage="ready", paper_index=0)
                self.state["papers"][0]["condition"] = condition
                self.state["papers"][0]["ready"]["response"]["app_session_id"] = self.session_id
                self.state["papers"][0]["learning"]["started_at"] = datetime.now(timezone.utc).isoformat()
                self.save()
                base = prefix + "/" + self.session_id
                self.assertEqual(client.get(base).status_code, 200)
                self.bind()
                for method, tail in (("GET", ""), ("GET", "/paper"), ("GET", "/visuals/x/frame"),
                                     ("GET", "/artifacts/x/file"), ("GET", "/sources/x"),
                                     ("POST", "/chat"), ("POST", "/messages"), ("POST", "/retry"),
                                     ("PUT", "/preferences"), ("POST", "/quizzes/x/answers")):
                    response = client.request(method, base + tail)
                    self.assertEqual(response.status_code, 403, (method, tail, response.text))
                    self.assertEqual(response.headers["cache-control"], "no-store")
                    self.assertNotIn(self.token, response.text)
                control = {study_access.CONTROL_HEADER: "private-control-secret"}
                self.assertEqual(client.get(base, headers=control).status_code, 200)
                self.assertEqual(client.get(base + "/paper", headers=control).status_code, 403)
                self.assertEqual(client.post(base + "/messages", headers=control).status_code, 403)
                self.assertEqual(client.get(base, headers={study_access.CONTROL_HEADER: "wrong"}).status_code, 403)
                self.state["stage"] = "learning"
                self.save()
                self.assertTrue(client.get(base + "/study-status").json()["active"])
                self.assertEqual(client.get(base).status_code, 200)
                self.assertEqual(client.get(base + "/paper").status_code, 200)
                self.state["papers"][0]["learning"]["started_at"] = (datetime.now(timezone.utc) - timedelta(seconds=20)).isoformat()
                self.save()
                self.assertEqual(client.get(base + "/study-status").json()["reason"], "expired")
                self.assertEqual(client.get(base).status_code, 403)
                with TestClient(application, base_url="http://127.0.0.1") as reloaded:
                    self.assertEqual(reloaded.get(base + "/paper").status_code, 403)
                # An unrelated ordinary session remains usable in the same app.
                another = client.post(prefix, files={"file": ("test.pdf", contents.getvalue(), "application/pdf")})
                self.assertEqual(another.status_code, 201)
                self.assertEqual(client.get(prefix + "/" + another.json()["id"]).status_code, 200)

    def test_response_finishing_after_deadline_hides_content(self):
        self.bind()
        self.state["stage"] = "learning"
        self.save()
        application = FastAPI()
        study_access.install_guard(application, self.condition, "/sessions")

        @application.get("/sessions/{session_id}")
        def slow_result(session_id: str):
            self.state["stage"] = "post"
            self.save()
            return {"private_learning_content": "must not reach browser"}

        with TestClient(application) as client:
            response = client.get("/sessions/" + self.session_id)
        self.assertEqual(response.status_code, 403)
        self.assertNotIn("private_learning_content", response.text)


if __name__ == "__main__":
    unittest.main()
