"""Server timing stays fixed across sleep, reload, stale forms, and early stops."""
import csv
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

from server import Study, StudyError, export_data
from test_server import Clock, application_config


class LearningDeadlineTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.clock = Clock()
        self.config = application_config()
        self.config["enforce_learning_deadline"] = True
        self.study = Study(self.config, self.folder / "study", clock=self.clock)

    def advance(self, state, response=None, *, stop=False):
        return self.study.advance({"token": state["token"], "revision": state["revision"],
                                   "response": response or {}}, stop=stop)

    def learning(self):
        state = self.study.start({"participant_id": "P01", "consent": True, "background": {}})
        state = self.advance(state)  # Familiarity.
        state = self.advance(state)  # Legacy optional quiz, independent of timing.
        self.assertIsNone(state["learning_started_at"])
        self.assertIsNone(state["learning_deadline"])
        return self.advance(state, {"app_url": "http://localhost:5173/?session=timing-test"})

    def stored(self, state):
        with self.study.connect() as connection:
            return self.study.load(connection, state["token"])

    def test_sleep_past_deadline_records_only_the_learning_window(self):
        initial = self.learning()
        expected_end = (datetime.fromisoformat(initial["learning_started_at"]) + timedelta(seconds=600)).isoformat()
        self.assertEqual(initial["learning_deadline"], expected_end)
        self.clock.tick(1900)
        state = self.study.get(initial["token"])
        self.assertEqual((state["stage"], state["revision"]), ("learning_notes", initial["revision"] + 1))
        record = self.stored(state)["papers"][0]["learning"]
        self.assertEqual(record["elapsed_seconds"], 600)
        self.assertEqual(record["ended_at"], expected_end)
        self.assertEqual(record["submitted_at"], self.clock())
        self.assertTrue(record["timed_out"])
        self.assertFalse(record["ended_early"])
        export_data(self.study.data_dir, self.folder / "export")
        with (self.folder / "export" / "sessions.csv").open() as file:
            rows = list(csv.DictReader(file))
        self.assertEqual(float(rows[0]["learning_seconds"]), 600)

    def test_access_expires_at_the_exact_deadline_not_before(self):
        initial = self.learning()
        self.clock.tick(599.999)
        state = self.study.get(initial["token"])
        self.assertEqual((state["stage"], state["revision"]), ("learning", initial["revision"]))
        self.clock.tick(.001)
        state = self.study.get(initial["token"])
        self.assertEqual((state["stage"], state["revision"]), ("learning_notes", initial["revision"] + 1))

    def test_repeated_and_concurrent_reload_finalize_only_once(self):
        initial = self.learning()
        self.clock.tick(700)
        with ThreadPoolExecutor(max_workers=6) as workers:
            states = list(workers.map(lambda _: self.study.get(initial["token"]), range(6)))
        self.assertEqual({s["revision"] for s in states}, {initial["revision"] + 1})
        before = self.stored(initial)
        self.clock.tick(300)
        self.assertEqual(self.study.get(initial["token"])["revision"], initial["revision"] + 1)
        self.assertEqual(self.stored(initial), before)
        restarted = Study(self.config, self.folder / "study", clock=self.clock)
        self.assertEqual(restarted.get(initial["token"])["revision"], initial["revision"] + 1)

    def test_expired_learning_form_cannot_submit_notes_or_skip_to_postquiz(self):
        initial = self.learning()
        self.clock.tick(650)
        state = self.advance(initial, {"interruptions": "Must not be saved as notes", "early_reason": "Old form"})
        self.assertEqual(state["stage"], "learning_notes")
        record = self.stored(state)["papers"][0]
        self.assertNotIn("learning_notes", record)
        self.assertEqual(record["learning"]["response"], {"early_reason": "", "interruptions": ""})
        with self.assertRaises(StudyError) as caught:
            self.advance(initial, {"interruptions": "Retry from the old tab"})
        self.assertEqual(caught.exception.status, 409)
        self.assertEqual(caught.exception.state["stage"], "learning_notes")
        state = self.advance(state, {"interruptions": "Actual note after timeout"})
        self.assertEqual(state["stage"], "post")
        self.assertEqual(self.stored(state)["papers"][0]["learning_notes"]["response"]["interruptions"],
                         "Actual note after timeout")

    def test_poll_then_stale_submission_preserves_saved_timeout(self):
        initial = self.learning()
        self.clock.tick(601)
        state = self.study.get(initial["token"])
        before = self.stored(state)
        with self.assertRaises(StudyError) as caught:
            self.advance(initial)
        self.assertEqual(caught.exception.status, 409)
        self.assertEqual(self.stored(state), before)

    def test_early_finish_requires_reason_and_records_actual_time(self):
        state = self.learning()
        self.clock.tick(42)
        with self.assertRaises(StudyError):
            self.advance(state)
        self.assertEqual(self.study.get(state["token"])["stage"], "learning")
        state = self.advance(state, {"early_reason": "Technical problem"})
        self.assertEqual(state["stage"], "learning_notes")
        record = self.stored(state)["papers"][0]["learning"]
        self.assertEqual(record["elapsed_seconds"], 42)
        self.assertEqual(record["ended_at"], self.clock())
        self.assertTrue(record["ended_early"])
        self.assertFalse(record.get("timed_out", False))

    def test_stop_before_deadline_keeps_partial_time_and_no_quiz_answers(self):
        state = self.learning()
        self.clock.tick(90)
        state = self.advance(state, stop=True)
        self.assertEqual(state["stage"], "stopped")
        saved = self.stored(state)
        self.assertEqual(saved["stopped_at_stage"], "learning")
        record = saved["papers"][0]["learning"]
        self.assertEqual(record["elapsed_seconds"], 90)
        self.assertTrue(record["ended_early"])
        self.assertNotIn("post", saved["papers"][0])

    def test_stop_after_deadline_preserves_timeout_and_stop(self):
        initial = self.learning()
        self.clock.tick(999)
        state = self.advance(initial, stop=True)
        self.assertEqual(state["stage"], "stopped")
        saved = self.stored(state)
        self.assertEqual(saved["stopped_at_stage"], "learning_notes")
        record = saved["papers"][0]["learning"]
        self.assertEqual(record["elapsed_seconds"], 600)
        self.assertTrue(record["timed_out"])
        self.assertFalse(record["ended_early"])
        self.assertEqual(saved["stopped_at"], self.clock())

    def test_legacy_manual_timing_is_unchanged(self):
        legacy = application_config()
        self.study = Study(legacy, self.folder / "legacy", clock=self.clock)
        initial = self.learning()
        self.clock.tick(900)
        state = self.study.get(initial["token"])
        self.assertEqual((state["stage"], state["revision"]), ("learning", initial["revision"]))
        state = self.advance(state)
        self.assertEqual(self.stored(state)["papers"][0]["learning"]["elapsed_seconds"], 900)


if __name__ == "__main__":
    unittest.main()
