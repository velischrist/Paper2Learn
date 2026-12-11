"""Free tests for participant ZIP isolation, scoring, and read-only app exports."""

import hashlib
import http.client
import io
import json
import sqlite3
import tempfile
import threading
import unittest
import zipfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from results import baseline_metrics, build_results_zip, paper2learn_metrics
from server import Study, StudyError, canonical, make_server
from test_server import Clock, application_config


class ResultsTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.clock = Clock()
        self.study = Study(application_config(), self.folder / "study", clock=self.clock)

    def start(self, code="P01"):
        return self.study.start({"participant_id": code, "consent": True,
                                 "background": {"field": "CS", "cs_experience": 2}})

    def advance(self, state, response=None, stop=False):
        return self.study.advance({"token": state["token"], "revision": state["revision"],
                                   "response": response or {}}, stop=stop)

    def complete(self, code="P01"):
        state = self.start(code)
        for index in range(2):
            state = self.advance(state, {"prior_familiarity": 0, "read_before": "no"})
            state = self.advance(state, {"answers": {f"q{i}": "dont_know" for i in range(4)}})
            state = self.advance(state, {"app_url": f"http://localhost:5173/?session={code}-{index}"})
            self.clock.tick(600)
            state = self.advance(state)
            state = self.advance(state)
            state = self.advance(state, {"answers": {f"q{i}": "a" for i in range(4)}})
            state = self.advance(state, {"answers": {f"application{i}": "b" for i in range(4)}})
            state = self.advance(state, {"features": ["chat"], "most_helpful": "chat", "background_fit": 4})
        return self.advance(state, {"preferred_approach": "paper2learn", "comparison": "Easier to follow"})

    def bundle(self, state, **kwargs):
        name, data = build_results_zip(self.study, state["token"], **kwargs)
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            files = {key: archive.read(key).decode() for key in archive.namelist()}
        return name, files

    def test_incomplete_and_bad_token_are_rejected(self):
        state = self.start()
        with self.assertRaises(StudyError) as caught:
            self.bundle(state)
        self.assertEqual(caught.exception.status, 409)
        with self.assertRaises(StudyError) as caught:
            build_results_zip(self.study, "wrong-token")
        self.assertEqual(caught.exception.status, 404)

    def test_download_http_route_checks_origin_token_and_terminal_stage(self):
        state = self.start()
        server = make_server(self.study, port=0)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            def request(token, origin=None):
                connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                headers = {"Content-Type": "application/json"}
                if origin:
                    headers["Origin"] = origin
                connection.request("POST", "/api/results", json.dumps({"token": token}), headers)
                response = connection.getresponse()
                status, metadata, contents = response.status, dict(response.getheaders()), response.read()
                connection.close()
                return status, metadata, contents
            self.assertEqual(request(state["token"])[0], 409)
            state = self.advance(state, stop=True)
            self.assertEqual(request("wrong-token")[0], 404)
            self.assertEqual(request(state["token"], "https://unrelated.example")[0], 403)
            status, headers, contents = request(state["token"])
            self.assertEqual(status, 200)
            self.assertEqual(headers["Content-Type"], "application/zip")
            self.assertEqual(headers["Cache-Control"], "no-store")
            self.assertEqual(headers["Content-Disposition"], 'attachment; filename="paper2learn-P01-results.zip"')
            with zipfile.ZipFile(io.BytesIO(contents)) as archive:
                manifest = json.loads(archive.read("manifest.json"))
            self.assertEqual(manifest["participant_id"], "P01")
        finally:
            server.shutdown()
            server.server_close()
            worker.join(timeout=5)

    def test_stopped_export_is_scoped_and_strips_credentials(self):
        first = self.advance(self.start(), stop=True)
        second = self.advance(self.start("P02"), stop=True)
        with self.study.connect() as db:
            state = self.study.load(db, first["token"])
            state["enrollment_nonce"] = "PRIVATE ENROLLMENT SECRET"
            state["preparation"] = {"api_key": "SENSITIVE-API-KEY"}
            state["background"]["api_key"] = "SENSITIVE-API-KEY"
            state["papers"][0]["preparation"] = {"token": "PRIVATE PREPARATION TOKEN"}
            db.execute("UPDATE sessions SET state=? WHERE token=?", (canonical(state), first["token"]))
        before = self.study.db.read_bytes()
        name, files = self.bundle(first)
        self.assertEqual(name, "paper2learn-P01-results.zip")
        self.assertEqual(set(files), {"README.txt", "manifest.json", "raw.json", "sessions.csv", "summary.json", "baseline.json", "paper2learn.json"})
        entire = "\n".join(files.values())
        for secret in (first["token"], second["token"], "PRIVATE ENROLLMENT SECRET", "SENSITIVE-API-KEY", "PRIVATE PREPARATION TOKEN"):
            self.assertNotIn(secret, entire)
        raw = json.loads(files["raw.json"])
        self.assertEqual([run["participant_id"] for run in raw["sessions"]], ["P01"])
        self.assertEqual(json.loads(files["summary.json"])["participants_enrolled"], 1)
        self.assertEqual(before, self.study.db.read_bytes())
        self.assertIn("person who invited you", files["README.txt"])
        self.assertNotIn("Edward", files["README.txt"])

    def test_complete_scores_and_redownload_id_survive_missing_apps(self):
        state = self.complete()
        with patch("results.baseline_metrics", side_effect=OSError("PRIVATE PATH")), patch("results.paper2learn_metrics", side_effect=OSError("PRIVATE KEY")):
            _, files = self.bundle(state)
            _, again = self.bundle(state)
        manifest = json.loads(files["manifest.json"])
        self.assertEqual(manifest["run_id"], json.loads(again["manifest.json"])["run_id"])
        self.assertEqual(len(manifest["warnings"]), 2)
        self.assertNotIn("PRIVATE", files["manifest.json"])
        summary = json.loads(files["summary.json"])
        self.assertEqual(summary["participants_complete"], 1)
        self.assertEqual(summary["paper_sessions_with_paired_scores"], 2)
        run = json.loads(files["raw.json"])["sessions"][0]
        self.assertEqual(run["papers"][0]["assessment_scores"]["post"]["score"], 4)
        self.assertEqual(run["papers"][0]["assessment_scores"]["application"]["score"], 0)

    def test_prepared_but_not_started_session_metrics_are_included(self):
        state = self.advance(self.start(), stop=True)
        with self.study.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS preparations (token TEXT, paper_index INTEGER, record TEXT)")
            record = {"paper_id": "a", "condition": "baseline", "app_session_id": "prepared", "status": "ready",
                      "source": {"url": "https://example.org/paper.pdf", "sha256": "abc", "filename": "a.pdf", "private_path": "SECRET PATH"},
                      "operation_id": "SECRET OPERATION", "message": "SECRET ERROR"}
            db.execute("INSERT INTO preparations VALUES (?, 0, ?)", (state["token"], json.dumps(record)))
        with patch("results.baseline_metrics", return_value=[{"id": "prepared", "mock": False}]) as baseline:
            _, files = self.bundle(state)
        baseline.assert_called_once_with(self.study.data_dir / "baseline", {"prepared"})
        self.assertEqual(json.loads(files["manifest.json"])["preparations"][0]["source"]["sha256"], "abc")
        self.assertEqual(json.loads(files["baseline.json"])["sessions"][0]["id"], "prepared")
        self.assertNotIn("SECRET", "\n".join(files.values()))

    def test_mock_metrics_are_excluded_from_real_results_but_demo_labeled(self):
        state = self.complete()
        app = {"session_id": "P01-1", "mock": True, "tools": {"initial": ["visual"], "final": ["quiz"], "theme": "blue", "changes": 1}}
        with patch("results.baseline_metrics", return_value=[]), patch("results.paper2learn_metrics", return_value=[app]):
            _, files = self.bundle(state)
        self.assertEqual(json.loads(files["paper2learn.json"])["sessions"], [])
        self.assertTrue(json.loads(files["manifest.json"])["warnings"])
        self.study = Study(application_config(), self.folder / "demo", demo=True, clock=self.clock)
        state = self.complete()
        with patch("results.baseline_metrics", return_value=[]), patch("results.paper2learn_metrics", return_value=[app]):
            name, files = self.bundle(state)
        self.assertIn("demo-results.zip", name)
        self.assertTrue(json.loads(files["manifest.json"])["demo"])
        self.assertEqual(json.loads(files["paper2learn.json"])["sessions"][0]["session_id"], "P01-1")

    def test_baseline_metrics_exclude_chats_and_unrelated_sessions_read_only(self):
        folder = self.folder / "baseline"
        folder.mkdir()
        path = folder / "baseline.sqlite3"
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE sessions (id TEXT, metadata TEXT, passages TEXT)")
            db.execute("CREATE TABLE requests (request_id TEXT, session_id TEXT, retry_of TEXT, status TEXT, created_at TEXT, finished_at TEXT, elapsed_seconds REAL, usage TEXT, text TEXT, answer TEXT)")
            db.executemany("INSERT INTO sessions VALUES (?, ?, ?)", [
                ("mine", json.dumps({"id": "mine", "mock": False, "background": "SECRET BACKGROUND", "api_key": "SECRET KEY"}), "SECRET PDF"),
                ("other", "invalid unrelated JSON", "SECRET OTHER PDF"),
            ])
            db.execute("INSERT INTO requests VALUES ('req', 'mine', NULL, 'complete', 'before', 'after', 1, ?, 'SECRET CHAT', 'SECRET ANSWER')",
                       (json.dumps({"input_tokens": 3, "output_tokens": 7, "api_key": "SECRET KEY"}),))
        before = path.read_bytes()
        metrics = baseline_metrics(folder, {"mine"})
        self.assertEqual([entry["id"] for entry in metrics], ["mine"])
        self.assertEqual(metrics[0]["requests"][0]["usage"], {"input_tokens": 3, "output_tokens": 7})
        self.assertEqual(metrics[0]["completed_replies"], 1)
        self.assertNotIn("SECRET", json.dumps(metrics))
        self.assertEqual(before, path.read_bytes())

    def test_paper2learn_uses_existing_export_without_mutating_or_parsing_other_sessions(self):
        folder = self.folder / "app"
        folder.mkdir()
        path = folder / "paper2learn.sqlite3"
        with closing(sqlite3.connect(path)) as db, db:
            db.executescript("""
                CREATE TABLE sessions (id TEXT, paper_id TEXT, status TEXT, mock INTEGER, guide TEXT, preferences TEXT);
                CREATE TABLE papers (id TEXT, page_count INTEGER);
                CREATE TABLE feedback (session_id TEXT, clarity INTEGER, enjoyment INTEGER, comment TEXT);
                CREATE TABLE messages (session_id TEXT, role TEXT, content TEXT);
                CREATE TABLE generations (id INTEGER, session_id TEXT, kind TEXT, model TEXT, seconds REAL, succeeded INTEGER, input_tokens INTEGER, output_tokens INTEGER);
                CREATE TABLE artifacts (id TEXT, session_id TEXT, kind TEXT, data TEXT);
                CREATE TABLE quiz_attempts (id INTEGER, session_id TEXT, quiz_id TEXT, question_id TEXT, selected INTEGER, correct INTEGER);
                INSERT INTO papers VALUES ('p', 2);
                INSERT INTO sessions VALUES ('mine', 'p', 'preparing', 1, NULL, NULL);
                INSERT INTO sessions VALUES ('other', 'p', 'ready', 1, 'broken unrelated guide', NULL);
                INSERT INTO messages VALUES ('mine', 'user', 'SECRET CHAT');
            """)
        before = hashlib.sha256(path.read_bytes()).hexdigest()
        metrics = paper2learn_metrics({"mine"}, folder)
        self.assertEqual([entry["session_id"] for entry in metrics], ["mine"])
        self.assertEqual(metrics[0]["learner_messages"], 1)
        self.assertEqual(metrics[0]["status"], "preparing")
        self.assertNotIn("SECRET", json.dumps(metrics))
        self.assertEqual(before, hashlib.sha256(path.read_bytes()).hexdigest())


if __name__ == "__main__":
    unittest.main()
