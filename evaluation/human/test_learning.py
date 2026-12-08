"""Free preparation tests: no external network or model calls."""
import copy
import hashlib
import http.client
import json
import os
import tempfile
import socket
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import learning
from server import Study, StudyError


class PreparationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        environment = patch.dict(os.environ, {"PAPER2LEARN_DATA_DIR": str(self.folder / "backend")})
        environment.start()
        self.addCleanup(environment.stop)
        self.config = json.loads((Path(__file__).parent / "study.json").read_text())
        self.sources = copy.deepcopy(learning.SOURCES)
        self.cache = self.folder / "papers"
        self.cache.mkdir()
        for paper_id, source in self.sources.items():
            data = ("%PDF-1.4 fake " + paper_id).encode()
            source["sha256"] = hashlib.sha256(data).hexdigest()
            (self.cache / source["filename"]).write_bytes(data)
        self.addCleanup(patch.stopall)
        patch.object(learning, "SOURCES", self.sources).start()
        self.study = Study(self.config, self.folder / "study", demo=True, self_serve=True, paper_cache=self.cache)
        self.uploads = []
        self.retries = []
        self.apps = {}
        self.default_status = "ready"
        self.upload_gate = None
        patch.object(learning, "request_json", self.request).start()
        patch.object(learning, "upload_pdf", self.upload).start()

    def request(self, url, method="GET", data=None, content_type=None, timeout=None):
        if url.endswith("/budget") or url.endswith("/api/config"):
            return {"mock": True}
        session_id = url.split("/")[-2] if url.endswith("/retry") else url.split("/")[-1]
        if url.endswith("/retry"):
            self.retries.append(session_id)
            self.apps[session_id]["status"] = "preparing"
        return self.apps[session_id].copy()

    def upload(self, base, condition, filename, data, background):
        self.uploads.append((condition, filename, data, background))
        if self.upload_gate:
            self.upload_gate.wait(3)
        session_id = f"{len(self.uploads):032x}"
        app = {"id": session_id, "mock": True, "status": self.default_status}
        self.apps[session_id] = app
        return app.copy()

    def state(self, code="P01"):
        return self.study.start({"participant_id": code, "consent": True,
                                 "background": {"field": "nontechnical", "cs_experience": 0, "ai_frequency": 1}})

    def advance(self, state, response=None):
        if response is None and state["stage"] in ("pre", "post", "application"):
            response = {"answers": {question["id"]: "dont_know" for question in state["paper"]["questions"]}}
        return self.study.advance({"token": state["token"], "revision": state["revision"], "response": response or {}})

    def ready(self, code="P01"):
        state = self.state(code)
        state = self.advance(state)
        return self.advance(state)

    def wait_preparation(self, state, status="ready"):
        for _ in range(200):
            result = self.study.preparation_status(state["token"])
            if result["status"] == status:
                return result
            time.sleep(.01)
        self.fail(f"Expected {status}, got {result}")

    def test_hidden_until_prequiz_and_exact_assigned_session(self):
        state = self.state()
        with self.assertRaises(StudyError):
            self.study.prepare(state)
        with self.assertRaises(StudyError):
            self.study.preparation_status(state["token"])
        self.assertEqual(self.uploads, [])
        state = self.advance(self.advance(state))
        with self.assertRaises(StudyError):
            self.advance(state, {"app_url": "http://127.0.0.1:8768/?session=" + "a" * 32})
        self.study.prepare(state)
        prepared = self.wait_preparation(state)
        self.assertEqual(self.uploads[0][0], "baseline")
        self.assertIn("No technical background", self.uploads[0][3])
        self.assertIn("experience: None", self.uploads[0][3])
        self.assertEqual(self.study.get(state["token"])["learning_started_at"], None)
        state = self.advance(state, {"app_url": prepared["app_url"]})
        self.assertEqual(state["stage"], "learning")
        self.assertTrue(state["learning_started_at"])
        with self.assertRaises(StudyError):
            self.study.prepare(state)

    def test_concurrent_reload_and_restart_reuse_session(self):
        state = self.ready()
        self.upload_gate = threading.Event()
        threads = [threading.Thread(target=self.study.prepare, args=(state,)) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.upload_gate.set()
        ready = self.wait_preparation(state)
        self.assertEqual(len(self.uploads), 1)
        restarted = Study(self.config, self.folder / "study", demo=True, self_serve=True, paper_cache=self.cache)
        self.assertEqual(restarted.prepare(state)["app_url"], ready["app_url"])
        self.assertEqual(len(self.uploads), 1)

    def test_initial_guide_wait_and_explicit_retry_same_session(self):
        self.default_status = "preparing"
        state = self.ready("P02")
        self.study.prepare(state)
        self.wait_preparation(state, "preparing")
        for _ in range(200):
            if self.apps:
                break
            time.sleep(.01)
        session_id = next(iter(self.apps))
        self.apps[session_id]["status"] = "failed"
        failed = self.wait_preparation(state, "error")
        self.assertTrue(failed["can_retry"])
        self.assertNotIn("app_url", failed)
        self.study.prepare(state)
        self.assertEqual(self.retries, [])
        self.study.prepare({**state, "retry": True})
        for _ in range(200):
            if self.retries:
                break
            time.sleep(.01)
        self.assertEqual(self.retries, [session_id])
        self.assertEqual(len(self.uploads), 1)
        self.apps[session_id]["status"] = "ready"
        self.wait_preparation(state)

    def test_uncertain_upload_is_not_repeated(self):
        state = self.ready("P02")
        with patch.object(learning, "upload_pdf", side_effect=TimeoutError("secret should not escape")) as upload:
            self.study.prepare(state)
            failed = self.wait_preparation(state, "error")
            self.assertFalse(failed["can_retry"])
            self.assertNotIn("secret", failed["message"])
            self.study.prepare({**state, "retry": True})
            self.assertEqual(upload.call_count, 1)

    def test_mode_mismatch_blocks_upload_before_paid_call(self):
        state = self.ready("P02")
        with patch.object(learning, "request_json", return_value={"mock": False}):
            self.study.prepare(state)
            failed = self.wait_preparation(state, "error")
            self.assertIn("mode", failed["message"])
            self.assertEqual(self.uploads, [])

    def test_missing_pdf_and_stale_revision_do_not_upload(self):
        state = self.ready()
        with self.assertRaises(StudyError):
            self.study.prepare({**state, "revision": state["revision"] - 1})
        (self.cache / self.sources["attention"]["filename"]).unlink()
        self.study.prepare(state)
        failed = self.wait_preparation(state, "error")
        self.assertTrue(failed["can_retry"])
        self.assertEqual(self.uploads, [])

    def test_stopped_study_cannot_prepare_or_poll(self):
        state = self.ready()
        self.study.advance(state, stop=True)
        for fn in (lambda: self.study.prepare(state), lambda: self.study.preparation_status(state["token"])):
            with self.assertRaises(StudyError):
                fn()
        self.assertEqual(self.uploads, [])

    def test_cache_hash_pinned_and_unknown_sources_rejected(self):
        path, data = learning.verified_pdf("attention", self.cache)
        path.write_bytes(data + b" modified")
        with self.assertRaises(learning.PreparationError):
            learning.verified_pdf("attention", self.cache)
        self.config["papers"][0]["source_url"] = "https://example.com/other.pdf"
        with self.assertRaises(StudyError):
            Study(self.config, self.folder / "other", demo=True, self_serve=True)

    def test_interrupted_creation_does_not_duplicate(self):
        state = self.ready()
        self.study.preparation.save(state["token"], 0, {"status": "creating", "condition": "baseline", "paper_id": "attention"})
        restarted = Study(self.config, self.folder / "study", demo=True, self_serve=True, paper_cache=self.cache)
        result = restarted.prepare({**state, "retry": True})
        self.assertEqual(result["status"], "error")
        self.assertFalse(result["can_retry"])
        self.assertEqual(self.uploads, [])


class PreparationHttpProcessTests(unittest.TestCase):
    def test_script_mode_errors_are_json_and_do_not_start_preparation(self):
        # Script execution names the study module __main__, unlike imports in unit tests.
        # Its exceptions must still be the exact class caught by its HTTP handler.
        with tempfile.TemporaryDirectory() as folder:
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            server_path = Path(__file__).parent / "server.py"
            process = subprocess.Popen([sys.executable, str(server_path), "serve", "--demo", "--self-serve",
                                        "--port", str(port), "--data-dir", folder],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                def request(path, payload=None):
                    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
                    try:
                        connection.request("GET" if payload is None else "POST", path,
                                           body=None if payload is None else json.dumps(payload),
                                           headers={} if payload is None else {"Content-Type": "application/json"})
                        response = connection.getresponse()
                        return response.status, json.loads(response.read())
                    finally:
                        connection.close()
                for _ in range(100):
                    try:
                        request("/api/config")
                        break
                    except OSError:
                        if process.poll() is not None:
                            self.fail("Study process exited during startup")
                        time.sleep(.02)
                status, state = request("/api/start", {"participant_id": "P01", "consent": True, "background": {}})
                self.assertEqual(status, 200)
                status, rejected = request("/api/prepare", state)
                self.assertEqual(status, 409)
                self.assertIn("prequiz", rejected["error"])
                status, rejected = request("/api/preparation?token=" + state["token"])
                self.assertEqual(status, 409)
                self.assertEqual(rejected["state"]["stage"], "paper_intro")
                status, rejected = request("/api/prepare", {"token": state["token"]})
                self.assertEqual(status, 400)
                self.assertIn("revision", rejected["error"])
            finally:
                process.terminate()
                process.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()
