"""Required responses preserve uncertainty choices, stopping, and legacy records."""
import copy
import json
import tempfile
import unittest
from pathlib import Path

from server import RATINGS, Study, StudyError, quiz_score, validate_config
from test_server import Clock, application_config


class RequiredResponsesTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.clock = Clock()
        self.config = application_config()
        self.config.update(require_complete_quizzes=True, require_ratings=True, require_final_preference=True)
        self.study = Study(self.config, self.folder / "study", clock=self.clock)

    def start(self, code="P01"):
        return self.study.start({"participant_id": code, "consent": True, "background": {}})

    def advance(self, state, response=None):
        return self.study.advance({"token": state["token"], "revision": state["revision"], "response": response or {}})

    def answers(self, state, value="dont_know"):
        return {"answers": {q["id"]: value for q in state["paper"]["questions"]}}

    def next_step(self, state):
        if state["stage"] in ("pre", "post", "application"):
            return self.advance(state, self.answers(state))
        if state["stage"] == "ready":
            return self.advance(state, {"app_url": f"http://localhost:5173/?session={state['participant_id']}-{state['paper_index']}"})
        if state["stage"] == "learning":
            self.clock.tick(self.config["learning_seconds"])
        if state["stage"] == "survey":
            return self.advance(state, {key: 3 for key in RATINGS})
        return self.advance(state)

    def reach(self, target, state=None):
        state = state or self.start()
        for _ in range(30):
            if state["stage"] == target:
                return state
            state = self.next_step(state)
        self.fail(f"Did not reach {target}")

    def assert_rejected_without_progress(self, state, response):
        previous = self.study.get(state["token"])
        with self.assertRaises(StudyError):
            self.advance(state, response)
        self.assertEqual(self.study.get(state["token"]), previous)

    def test_each_quiz_stage_requires_every_answer(self):
        state = self.reach("pre")
        for stage in ("pre", "post", "application"):
            state = self.reach(stage, state)
            answers = self.answers(state)["answers"]
            first = next(iter(answers))
            for incomplete in ({}, {k: v for k, v in answers.items() if k != first},
                               {**answers, first: None}, {**answers, first: ""}):
                with self.subTest(stage=stage, incomplete=incomplete):
                    self.assert_rejected_without_progress(state, {"answers": incomplete})
            self.assert_rejected_without_progress(state, {"answers": {**answers, "unknown-question": "dont_know"}})
            state = self.advance(state, {"answers": answers})

    def test_dont_know_counts_as_an_answer_without_forcing_a_guess(self):
        state = self.reach("pre")
        state = self.advance(state, self.answers(state))
        with self.study.connect() as connection:
            stored = self.study.load(connection, state["token"])
        score = quiz_score(stored["papers"][0]["pre"], self.config["papers"][0], "pre")
        self.assertEqual((score["correct"], score["answered"], score["score"]), (0, 4, 0))

    def test_six_software_ratings_required_but_comments_optional(self):
        state = self.reach("survey")
        self.assert_rejected_without_progress(state, {})
        for missing in RATINGS:
            with self.subTest(missing=missing):
                self.assert_rejected_without_progress(state, {key: 3 for key in RATINGS if key != missing})
        state = self.advance(state, {key: 3 for key in RATINGS})
        self.assertEqual(state["stage"], "paper_intro")
        with self.study.connect() as connection:
            stored = self.study.load(connection, state["token"])
        survey = stored["papers"][0]["survey"]["response"]
        self.assertEqual((survey["confusing"], survey["adaptation"]), ("", ""))

    def test_final_preference_required_with_no_preference_and_unsure_choices(self):
        state = self.reach("final")
        self.assert_rejected_without_progress(state, {})
        self.assert_rejected_without_progress(state, {"preferred_approach": None})
        with self.study.connect() as connection:
            stored = self.study.load(connection, state["token"])
        self.assertEqual(self.study.clean_response(stored, {"preferred_approach": "same"})["preferred_approach"], "same")
        state = self.advance(state, {"preferred_approach": "unsure"})
        self.assertEqual(state["stage"], "complete")

    def test_participant_can_stop_without_answering_required_questions(self):
        state = self.reach("pre")
        stopped = self.study.advance({"token": state["token"], "revision": state["revision"]}, stop=True)
        self.assertEqual(stopped["stage"], "stopped")
        with self.study.connect() as connection:
            stored = self.study.load(connection, state["token"])
        self.assertNotIn("pre", stored["papers"][0])

    def test_background_and_before_learning_questions_remain_optional(self):
        state = self.start()
        state = self.advance(state)
        self.assertEqual(state["stage"], "pre")
        with self.study.connect() as connection:
            stored = self.study.load(connection, state["token"])
        self.assertEqual(stored["papers"][0]["paper_intro"]["response"]["confidence"], None)

    def test_legacy_instrument_still_accepts_skipped_answers(self):
        legacy = application_config()
        self.study = Study(legacy, self.folder / "legacy", clock=self.clock)
        state = self.start()
        state = self.advance(state)
        state = self.advance(state, {"answers": {"q0": "dont_know"}})
        self.assertEqual(state["stage"], "ready")
        with self.study.connect() as connection:
            stored = self.study.load(connection, state["token"])
        score = quiz_score(stored["papers"][0]["pre"], legacy["papers"][0], "pre")
        self.assertEqual((score["correct"], score["answered"], score["score"]), (0, 1, None))
        for field in ("require_complete_quizzes", "require_ratings", "require_final_preference", "enforce_learning_deadline"):
            self.assertIs(self.study.public_config()[field], False)

    def test_required_flags_are_boolean_and_public_without_keys(self):
        fields = ("require_complete_quizzes", "require_ratings", "require_final_preference", "enforce_learning_deadline")
        for field in fields:
            for invalid in (1, "true", None):
                with self.subTest(field=field, invalid=invalid):
                    bad = copy.deepcopy(self.config)
                    bad[field] = invalid
                    with self.assertRaises(StudyError):
                        validate_config(bad)
        public = self.study.public_config()
        self.assertTrue(public["require_complete_quizzes"])
        self.assertNotIn("PRIVATE APPLICATION KEY EXPLANATION", json.dumps(public))

    def test_requirement_changes_cannot_reinterpret_existing_responses(self):
        self.start()
        changed = copy.deepcopy(self.config)
        changed["require_complete_quizzes"] = False
        with self.assertRaises(StudyError):
            Study(changed, self.folder / "study", clock=self.clock)

    def test_default_instrument_requires_quizzes_and_deadlines(self):
        config = json.loads((Path(__file__).parent / "study.json").read_text())
        self.assertTrue(config["require_complete_quizzes"])
        self.assertTrue(config["require_ratings"])
        self.assertTrue(config["require_final_preference"])
        self.assertTrue(config["enforce_learning_deadline"])
        self.assertIn("-v6-", config["version"])


if __name__ == "__main__":
    unittest.main()
