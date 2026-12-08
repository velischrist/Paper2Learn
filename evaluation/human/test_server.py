"""Free local tests: python3 -m unittest discover -s evaluation/human -p test_server.py -v."""

import copy
import csv
import http.client
import json
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from server import Study, StudyError, allocation_balance, configure_participants, delete_participant, export_data, make_server, stored_sessions, validate_config


def config():
    papers = []
    for paper_id in ("a", "b"):
        papers.append({
            "id": paper_id, "title": f"Paper {paper_id}",
            "source_url": "https://example.org/source", "reviewed": False,
            "questions": [
                {"id": f"q{i}", "concept": "Mechanism", "prompt": f"Question {i}?",
                 "options": [{"id": "a", "text": "First"}, {"id": "b", "text": "Second"}],
                 "answer": "a", "source_note": "PRIVATE KEY EXPLANATION"}
                for i in range(4)
            ],
        })
    return {"title": "A pilot", "version": "test-v2", "learning_seconds": 600,
            "conditions": {"baseline": {"label": "Paper chatbot"}, "paper2learn": {"label": "Paper2Learn"}},
            "papers": papers, "assignments": {
                "P01": [{"paper_id": "a", "condition": "baseline"}, {"paper_id": "b", "condition": "paper2learn"}],
                "P02": [{"paper_id": "b", "condition": "baseline"}, {"paper_id": "a", "condition": "paper2learn"}],
            }}


def application_config():
    result = config()
    result["version"] = "test-application"
    for paper in result["papers"]:
        paper["application_questions"] = [
            {"id": f"application{i}", "concept": "Apply a mechanism", "prompt": f"Fresh case {i}?",
             "options": [{"id": "a", "text": "First"}, {"id": "b", "text": "Second"}],
             "answer": "a", "source_note": "PRIVATE APPLICATION KEY EXPLANATION"}
            for i in range(4)
        ]
    return result


class Clock:
    def __init__(self):
        self.value = datetime(2026, 12, 8, 18, tzinfo=timezone.utc)

    def __call__(self):
        return self.value.isoformat()

    def tick(self, seconds):
        self.value += timedelta(seconds=seconds)


class StudyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.clock = Clock()
        self.study = Study(config(), self.folder / "data", clock=self.clock)

    def start(self, code="P01", **extra):
        return self.study.start({"participant_id": code, "consent": True, "background": {}, **extra})

    def advance(self, state, response=None):
        return self.study.advance({"token": state["token"], "revision": state["revision"], "response": response or {}})

    def learn(self, state, session="fresh-1", pre=None, post=None, survey=None, application=None):
        state = self.advance(state, {"prior_familiarity": 0, "read_before": "no", "confidence": 1})
        state = self.advance(state, {"answers": pre or {f"q{i}": "dont_know" for i in range(4)}})
        state = self.advance(state, {"app_url": f"http://localhost:5173/?session={session}"})
        self.clock.tick(600)
        state = self.advance(state)
        state = self.advance(state, {"interruptions": ""})
        state = self.advance(state, {"answers": post or {f"q{i}": "a" for i in range(4)}})
        if state["stage"] == "application":
            answers = application if application is not None else {f"application{i}": "a" for i in range(4)}
            state = self.advance(state, {"answers": answers})
        feature = "chat" if state["condition"] == "baseline" else "visuals"
        return self.advance(state, {"confidence": 4, "clarity": 5, "enjoyment": 3,
                                    "features": [feature], "most_helpful": feature, **(survey or {})})

    def test_full_two_paper_run_persists_and_exports(self):
        state = self.start(quote_permission=True)
        state = self.learn(state, "one")
        self.assertEqual((state["stage"], state["paper_index"]), ("paper_intro", 1))
        state = self.learn(state, "two")
        self.assertEqual(state["stage"], "final")
        state = self.advance(state, {"comparison": "Different background", "improvement": "Larger labels"})
        self.assertEqual(state["stage"], "complete")
        restarted = Study(config(), self.folder / "data", clock=self.clock)
        self.assertEqual(restarted.get(state["token"]), state)
        summary = export_data(self.folder / "data", self.folder / "export")
        self.assertEqual(summary["participants_enrolled"], 1)
        self.assertEqual(summary["participants_complete"], 1)
        self.assertEqual(summary["paper_sessions_with_paired_scores"], 2)
        self.assertEqual(summary["participants_with_paired_scores"], 1)
        self.assertEqual(summary["papers"]["a"]["gain_points"]["mean"], 4)
        self.assertEqual(summary["papers"]["a"]["ratings"]["ease"]["n"], 0)
        raw = (self.folder / "export" / "raw.json").read_text()
        self.assertNotIn(state["token"], raw)
        exported = json.loads(raw)["sessions"][0]
        self.assertTrue(exported["quote_permission"])
        self.assertIn("app_git_revision", exported["runtime"])
        self.assertEqual(exported["papers"][0]["assessment_scores"]["pre"]["score"], 0)
        self.assertEqual(exported["papers"][0]["condition"], "baseline")
        self.assertNotIn("bio_experience", exported["background"])

    def test_skips_are_missing_unknown_is_wrong_and_partial_run_is_reported(self):
        state = self.start()
        state = self.learn(state, pre={"q0": "a", "q1": "dont_know", "q2": "b", "q3": None})
        self.study.advance({"token": state["token"], "revision": state["revision"]}, stop=True)
        summary = export_data(self.folder / "data", self.folder / "export")
        self.assertEqual(summary["participants_complete"], 0)
        self.assertEqual(summary["paper_sessions_complete"], 1)
        self.assertEqual(summary["paper_sessions_with_paired_scores"], 0)
        self.assertIsNone(summary["participant_contrasts"][0]["gain_difference_points"])
        raw = json.loads((self.folder / "export" / "raw.json").read_text())
        score = raw["sessions"][0]["papers"][0]["assessment_scores"]["pre"]
        self.assertEqual((score["correct"], score["answered"], score["score"]), (1, 3, None))
        self.assertEqual([item["correct"] for item in score["items"]], [True, False, False, None])

    def test_keys_never_exposed_to_participant_and_draft_is_warning_only(self):
        self.assertFalse(self.study.public_config()["ready"])
        state = self.start()  # Reviewed flag is advisory, not an approval gate.
        self.assertNotIn("questions", state["paper"])
        state = self.advance(state)
        self.assertEqual(state["stage"], "pre")
        serialized = json.dumps(state)
        self.assertNotIn("source_note", serialized)
        self.assertNotIn('"answer":', serialized)
        self.assertNotIn("PRIVATE KEY EXPLANATION", serialized)
        self.assertEqual(set(state["paper"]["questions"][0]), {"id", "concept", "prompt", "options"})
        self.assertNotIn("questions", json.dumps(self.study.public_config()))

    def test_application_items_appear_only_after_core_post_is_saved_and_resume(self):
        hybrid = application_config()
        self.study = Study(hybrid, self.folder / "hybrid", clock=self.clock)
        self.assertNotIn("application0", json.dumps(self.study.public_config()))
        state = self.start()
        self.assertNotIn("application0", json.dumps(state))
        state = self.advance(state)
        self.assertEqual(len(state["paper"]["questions"]), 4)
        self.assertNotIn("application0", json.dumps(state))
        with self.assertRaises(StudyError):
            self.advance(state, {"answers": {"application0": "a"}})
        state = self.advance(state)
        state = self.advance(state, {"app_url": "http://localhost:5173/?session=application-flow"})
        self.clock.tick(600)
        state = self.advance(self.advance(state))
        self.assertEqual(state["stage"], "post")
        self.assertNotIn("application0", json.dumps(state))
        with self.assertRaises(StudyError):
            self.advance(state, {"answers": {"application0": "a"}})
        post = state
        state = self.advance(state, {"answers": {f"q{i}": "a" for i in range(4)}})
        self.assertEqual(state["stage"], "application")
        self.assertEqual([q["id"] for q in state["paper"]["questions"]], [f"application{i}" for i in range(4)])
        serialized = json.dumps(state)
        self.assertNotIn('"q0"', serialized)
        self.assertNotIn("source_note", serialized)
        self.assertNotIn('"answer":', serialized)
        self.assertNotIn("assessment_scores", serialized)
        restarted = Study(hybrid, self.folder / "hybrid", clock=self.clock)
        self.assertEqual(restarted.get(state["token"]), state)
        with self.assertRaises(StudyError) as stale:
            self.advance(post, {"answers": {"q0": "b"}})
        self.assertEqual(stale.exception.status, 409)
        with self.assertRaises(StudyError):
            self.advance(state, {"answers": {"q0": "a"}})
        state = self.advance(state, {"answers": {"application0": "dont_know"}})
        self.assertEqual(state["stage"], "survey")
        self.assertNotIn("questions", state["paper"])
        saved = stored_sessions(self.folder / "hybrid")[0]["papers"][0]
        self.assertEqual(saved["post"]["response"]["answers"]["q0"], "a")
        self.assertEqual(saved["application"]["response"]["answers"], {
            "application0": "dont_know", "application1": None, "application2": None, "application3": None})

    def test_application_scores_are_separate_and_missing_is_not_zero(self):
        self.study = Study(application_config(), self.folder / "hybrid", clock=self.clock)
        state = self.learn(self.start(), "hybrid-one", application={
            "application0": "a", "application1": "dont_know", "application2": "b", "application3": "a"})
        state = self.learn(state, "hybrid-two", application={
            "application0": "a", "application1": None, "application2": "a", "application3": "dont_know"})
        self.advance(state)
        summary = export_data(self.folder / "hybrid", self.folder / "hybrid-export")
        first = summary["by_paper_condition"]["a"]["baseline"]
        second = summary["by_paper_condition"]["b"]["paper2learn"]
        self.assertEqual((first["gain_points"]["mean"], second["gain_points"]["mean"]), (4, 4))
        self.assertEqual(first["application_score"]["mean"], 2)
        self.assertEqual(second["application_score"]["n"], 0)
        self.assertEqual(second["application_scores"][0]["application_correct"], 2)
        self.assertEqual(second["application_scores"][0]["application_answered"], 3)
        self.assertEqual(summary["participant_contrasts"][0]["gain_difference_points"], 0)
        raw = json.loads((self.folder / "hybrid-export" / "raw.json").read_text())
        blocks = raw["sessions"][0]["papers"]
        self.assertEqual(blocks[0]["assessment_scores"]["post"]["total"], 4)
        self.assertEqual(blocks[0]["assessment_scores"]["application"]["total"], 4)
        self.assertEqual([i["correct"] for i in blocks[1]["assessment_scores"]["application"]["items"]], [True, None, True, False])
        with (self.folder / "hybrid-export" / "sessions.csv").open(newline="") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual((rows[0]["quiz_total"], rows[0]["post_score"], rows[0]["gain_points"]), ("4", "4", "4"))
        self.assertEqual((rows[0]["application_score"], rows[0]["application_total"]), ("2", "4"))
        self.assertEqual(rows[1]["application_score"], "")
        self.assertEqual(rows[0]["application_application1_answer"], "dont_know")
        self.assertNotIn("application_gain", json.dumps(summary))

    def test_stopping_before_application_keeps_core_score_and_missing_application(self):
        self.study = Study(application_config(), self.folder / "hybrid", clock=self.clock)
        state = self.advance(self.advance(self.start()))
        state = self.advance(state, {"app_url": "http://localhost:5173/?session=application-stop"})
        self.clock.tick(600)
        state = self.advance(self.advance(state))
        state = self.advance(state, {"answers": {f"q{i}": "a" for i in range(4)}})
        self.assertEqual(state["stage"], "application")
        self.study.advance({"token": state["token"], "revision": state["revision"]}, stop=True)
        summary = export_data(self.folder / "hybrid", self.folder / "hybrid-export")
        self.assertEqual(summary["papers"]["a"]["application_score"]["n"], 0)
        raw = json.loads((self.folder / "hybrid-export" / "raw.json").read_text())
        scores = raw["sessions"][0]["papers"][0]["assessment_scores"]
        self.assertEqual(scores["post"]["score"], 4)
        self.assertEqual(scores["application"], {"correct": None, "answered": 0, "total": 4, "score": None, "items": []})

    def test_legacy_bank_skips_application_and_exports_missing_score(self):
        state = self.learn(self.start())
        saved = stored_sessions(self.folder / "data")[0]["papers"][0]
        self.assertNotIn("application", saved)
        summary = export_data(self.folder / "data", self.folder / "export")
        self.assertEqual(summary["papers"]["a"]["application_score"]["n"], 0)
        self.assertEqual(summary["papers"]["a"]["application_scores"], [])
        raw = json.loads((self.folder / "export" / "raw.json").read_text())
        scores = raw["sessions"][0]["papers"][0]["assessment_scores"]["application"]
        self.assertEqual(scores["total"], 0)
        self.assertIsNone(scores["score"])

    def test_application_bank_validates_count_unique_ids_and_keys(self):
        invalids = []
        for value in ([], None, "bad", [{}] * 9):
            changed = application_config()
            changed["papers"][0]["application_questions"] = value
            invalids.append(changed)
        changed = application_config()
        changed["papers"][0]["application_questions"].pop()
        invalids.append(changed)
        changed = application_config()
        changed["papers"][0]["application_questions"][0]["id"] = "q0"
        invalids.append(changed)
        changed = application_config()
        changed["papers"][0]["application_questions"][0]["answer"] = "invalid"
        invalids.append(changed)
        for changed in invalids:
            with self.subTest(bank=changed), self.assertRaises(StudyError):
                validate_config(changed)
        for count in (1, 2, 4):
            valid = application_config()
            for paper in valid["papers"]:
                paper["application_questions"] = paper["application_questions"][:count]
            self.assertIs(validate_config(valid), valid)

    def test_duplicate_code_and_stale_revision_preserve_existing_data(self):
        state = self.start()
        with self.assertRaises(StudyError) as duplicate:
            self.start()
        self.assertEqual(duplicate.exception.status, 409)
        new = self.advance(state, {"confidence": 2})
        with self.assertRaises(StudyError) as stale:
            self.advance(state, {"confidence": 5})
        self.assertEqual(stale.exception.state, new)
        raw = stored_sessions(self.folder / "data")[0]
        self.assertEqual(raw["papers"][0]["paper_intro"]["response"]["confidence"], 2)

    def test_timer_requires_reason_for_early_finish_and_survives_reload(self):
        state = self.advance(self.start())
        state = self.advance(state)
        state = self.advance(state, {"app_url": "http://127.0.0.1:5173/?session=unique"})
        self.clock.tick(100)
        restarted = Study(config(), self.folder / "data", clock=self.clock)
        self.assertEqual(restarted.get(state["token"])["learning_started_at"], state["learning_started_at"])
        with self.assertRaises(StudyError):
            self.advance(state)
        state = self.advance(state, {"early_reason": "Participant needed to leave", "interruptions": "One connection failure"})
        raw = stored_sessions(self.folder / "data")[0]["papers"][0]["learning"]
        self.assertEqual(raw["elapsed_seconds"], 100)
        self.assertTrue(raw["ended_early"])
        self.assertEqual(state["stage"], "learning_notes")
        state = self.advance(state, {"interruptions": "One connection failure"})
        self.assertEqual(state["stage"], "post")

    def test_cannot_reuse_learning_session_or_use_external_url(self):
        first = self.advance(self.advance(self.start()))
        self.advance(first, {"app_url": "http://localhost:5173/?session=shared"})
        second = self.advance(self.advance(self.start("P02")))
        with self.assertRaises(StudyError):
            self.advance(second, {"app_url": "http://127.0.0.1:5173/?session=shared"})
        for url in ("javascript:alert(1)", "http://example.org:5173/?session=x", "http://localhost:5173/", "http://user:pass@localhost:5173/?session=x"):
            with self.subTest(url=url), self.assertRaises(StudyError):
                self.advance(second, {"app_url": url})

    def test_version_and_demo_isolation(self):
        self.start()
        changed = config()
        changed["version"] = "new-version"
        with self.assertRaises(StudyError):
            Study(changed, self.folder / "data")
        with self.assertRaises(StudyError):
            Study(config(), self.folder / "data", demo=True)
        demo = Study(config(), self.folder / "demo", demo=True)
        demo.start({"participant_id": "P01", "consent": True})
        with self.assertRaises(StudyError):
            export_data(self.folder / "demo", self.folder / "export")
        self.assertTrue(export_data(self.folder / "demo", self.folder / "export", include_demo=True)["demo"])

    def test_configuration_can_change_before_first_enrollment(self):
        changed = config()
        changed["version"] = "reviewed-version"
        restarted = Study(changed, self.folder / "data")
        self.assertEqual(restarted.config["version"], "reviewed-version")

    def test_config_requires_each_condition_and_paper_once(self):
        invalid = config()
        invalid["assignments"]["P01"][1]["condition"] = "baseline"
        with self.assertRaises(StudyError):
            validate_config(invalid)
        invalid = config()
        invalid["assignments"]["P01"][1]["paper_id"] = "a"
        with self.assertRaises(StudyError):
            validate_config(invalid)

    def test_condition_app_url_enforced_with_loopback_aliases(self):
        assigned = config()
        assigned["conditions"]["baseline"]["base_url"] = "http://127.0.0.1:8768"
        assigned["conditions"]["paper2learn"]["base_url"] = "http://127.0.0.1:5173"
        self.study = Study(assigned, self.folder / "assigned", clock=self.clock)
        state = self.advance(self.advance(self.start()))
        self.assertEqual((state["condition"], state["condition_label"]), ("baseline", "Paper chatbot"))
        with self.assertRaises(StudyError):
            self.advance(state, {"app_url": "http://localhost:5173/?session=wrong-app"})
        state = self.advance(state, {"app_url": "http://localhost:8768/?session=correct-app"})
        self.assertEqual(state["stage"], "learning")

    def test_session_ids_are_unique_within_app_origin_not_across_apps(self):
        first = self.advance(self.advance(self.start()))
        self.advance(first, {"app_url": "http://localhost:8768/?session=same-id"})
        second = self.advance(self.advance(self.start("P02")))
        state = self.advance(second, {"app_url": "http://localhost:5173/?session=same-id"})
        self.assertEqual(state["stage"], "learning")

    def test_baseline_rejects_visual_feature_ratings(self):
        state = self.advance(self.advance(self.start()))
        state = self.advance(state, {"app_url": "http://localhost:8768/?session=feature-test"})
        self.clock.tick(600)
        state = self.advance(self.advance(self.advance(state)))
        self.assertEqual(state["stage"], "survey")
        for feature in ("visuals", "equation", "picture", "primer", "linkup"):
            with self.subTest(feature=feature), self.assertRaises(StudyError):
                self.advance(state, {"features": [feature], "most_helpful": feature})
        state = self.advance(state, {"features": ["chat"], "most_helpful": "chat"})
        self.assertEqual(state["condition"], "paper2learn")

    def test_new_features_and_background_fit_survive_export_with_separate_contrast(self):
        state = self.learn(self.start(), "baseline", survey={"background_fit": 2})
        features = ["equation", "picture", "primer", "linkup"]
        state = self.learn(state, "paper2learn", survey={
            "background_fit": 5, "features": features, "most_helpful": "primer"})
        self.advance(state)
        summary = export_data(self.folder / "data", self.folder / "export")
        self.assertEqual(summary["participant_contrasts"][0]["rating_differences"]["background_fit"], 3)
        self.assertEqual(summary["by_paper_condition"]["b"]["paper2learn"]["ratings"]["background_fit"]["mean"], 5)
        raw = json.loads((self.folder / "export" / "raw.json").read_text())
        self.assertEqual(raw["sessions"][0]["papers"][1]["survey"]["response"]["features"], features)
        with (self.folder / "export" / "sessions.csv").open() as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(rows[1]["background_fit"], "5")
        self.assertEqual(rows[1]["most_helpful"], "primer")
        self.assertEqual(rows[1]["features"], ";".join(features))

    def test_background_fit_rejects_bad_values_and_preserves_legacy_missing(self):
        state = self.advance(self.advance(self.start()))
        state = self.advance(state, {"app_url": "http://localhost:8768/?session=fit-test"})
        self.clock.tick(600)
        state = self.advance(self.advance(self.advance(state)))
        for value in (0, 6, True, "3"):
            with self.subTest(value=value), self.assertRaises(StudyError):
                self.advance(state, {"background_fit": value})
        state = self.advance(state, {"background_fit": None})
        state = self.learn(state, "paper2learn", survey={"background_fit": 4})
        self.advance(state)
        # An older stored survey does not even have the new field.
        with self.study.connect() as connection:
            saved = self.study.load(connection, state["token"])
            saved["papers"][0]["survey"]["response"].pop("background_fit")
            connection.execute("UPDATE sessions SET state=? WHERE token=?", (json.dumps(saved), state["token"]))
        summary = export_data(self.folder / "data", self.folder / "export")
        self.assertEqual(summary["papers"]["a"]["ratings"]["background_fit"]["n"], 0)
        self.assertIsNone(summary["participant_contrasts"][0]["rating_differences"]["background_fit"])

    def test_optional_app_export_joins_only_linked_paper2learn_preferences(self):
        state = self.learn(self.start(), "baseline-id")
        state = self.learn(state, "p2l-id")
        self.advance(state)
        source = self.folder / "app-export.json"
        preferences = {"initial": ["equation", "quiz"], "final": ["primer", "linkup"], "theme": "green", "changes": 3}
        source.write_text(json.dumps({"sessions": [
            {"session_id": "baseline-id", "mock": False, "tools": preferences},
            {"session_id": "p2l-id", "mock": False, "tools": preferences, "messages": "DO NOT IMPORT CHAT"},
            {"session_id": "orphan", "mock": False, "tools": preferences},
        ]}))
        summary = export_data(self.folder / "data", self.folder / "export", paper2learn_export=source)
        joined = summary["paper2learn_preferences_join"]
        self.assertEqual(joined["matched_paper_sessions"], 1)
        self.assertEqual(joined["unreferenced_export_sessions"], 2)
        self.assertEqual(joined["source"]["filename"], "app-export.json")
        self.assertEqual(len(joined["source"]["sha256"]), 64)
        raw_text = (self.folder / "export" / "raw.json").read_text()
        raw = json.loads(raw_text)["sessions"][0]
        self.assertIsNone(raw["papers"][0]["paper2learn_preferences"])
        self.assertEqual(raw["papers"][1]["paper2learn_preferences"], preferences)
        self.assertNotIn("DO NOT IMPORT CHAT", raw_text)
        with (self.folder / "export" / "sessions.csv").open() as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(rows[0]["paper2learn_initial_tools"], "")
        self.assertEqual(json.loads(rows[1]["paper2learn_initial_tools"]), preferences["initial"])
        self.assertEqual(json.loads(rows[1]["paper2learn_final_tools"]), preferences["final"])
        self.assertEqual(rows[1]["paper2learn_preference_changes"], "3")
        self.assertEqual(summary["papers"]["b"]["gain_points"]["mean"], 4)

    def test_app_export_missing_legacy_and_empty_preferences_are_distinct(self):
        state = self.learn(self.start(), "baseline-id")
        state = self.learn(state, "p2l-id")
        self.advance(state)
        source = self.folder / "app-export.json"
        missing = export_data(self.folder / "data", self.folder / "without-app")
        self.assertIsNone(missing["paper2learn_preferences_join"]["source"])
        for sessions, expected_key in (([], "unmatched_session_ids"),
                                       ([{"session_id": "p2l-id", "tools": None}], "preferences_unavailable_session_ids")):
            source.write_text(json.dumps({"sessions": sessions}))
            summary = export_data(self.folder / "data", self.folder / "export", paper2learn_export=source)
            self.assertEqual(summary["paper2learn_preferences_join"][expected_key], ["p2l-id"])
            self.assertEqual(summary["paper2learn_preferences_join"]["matched_paper_sessions"], 0)
            raw = json.loads((self.folder / "export" / "raw.json").read_text())
            self.assertIsNone(raw["sessions"][0]["papers"][1]["paper2learn_preferences"])
        source.write_text(json.dumps({"sessions": [{"session_id": "p2l-id", "tools": {
            "initial": [], "final": [], "theme": "blue", "changes": 0}}]}))
        export_data(self.folder / "data", self.folder / "export", paper2learn_export=source)
        with (self.folder / "export" / "sessions.csv").open() as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(rows[1]["paper2learn_initial_tools"], "[]")
        self.assertEqual(rows[1]["paper2learn_preference_changes"], "0")

    def test_app_export_rejects_ambiguous_ids_bad_preferences_and_mock_mismatch(self):
        state = self.learn(self.start(), "baseline-id")
        self.learn(state, "p2l-id")
        source = self.folder / "app-export.json"
        preferences = {"initial": ["visual"], "final": ["visual"], "theme": "blue", "changes": 0}
        for payload in (
            {"sessions": [{"session_id": "p2l-id"}, {"session_id": "p2l-id"}]},
            {"sessions": [{"session_id": "p2l-id", "tools": {**preferences, "changes": True}}]},
            {"sessions": [{"session_id": "p2l-id", "tools": {**preferences, "initial": ["visual", "visual"]}}]},
            {"sessions": [{"session_id": "p2l-id", "mock": True, "tools": preferences}]},
        ):
            source.write_text(json.dumps(payload))
            with self.subTest(payload=payload), self.assertRaises(StudyError):
                export_data(self.folder / "data", self.folder / "export", paper2learn_export=source)

    def test_demo_study_can_join_real_or_mock_learning_app_preferences(self):
        demo_dir = self.folder / "demo"
        self.study = Study(config(), demo_dir, demo=True, clock=self.clock)
        state = self.learn(self.start(), "baseline-id")
        state = self.learn(state, "p2l-id")
        self.advance(state)
        source = self.folder / "app-export.json"
        preferences = {"initial": ["visual"], "final": ["primer"], "theme": "blue", "changes": 1}
        for mock in (False, True):
            source.write_text(json.dumps({"sessions": [
                {"session_id": "p2l-id", "mock": mock, "tools": preferences}]}))
            with self.subTest(mock=mock):
                summary = export_data(demo_dir, self.folder / "export", include_demo=True, paper2learn_export=source)
                self.assertTrue(summary["demo"])
                self.assertEqual(summary["paper2learn_preferences_join"]["matched_paper_sessions"], 1)
                raw = json.loads((self.folder / "export" / "raw.json").read_text())
                self.assertEqual(raw["sessions"][0]["papers"][1]["paper2learn_preferences"], preferences)

    def test_condition_summaries_and_cross_paper_contrasts_preserve_missing(self):
        state = self.learn(self.start(), "baseline",
                           post={"q0": "a", "q1": "a", "q2": "b", "q3": "dont_know"},
                           survey={"clarity": 2, "enjoyment": 1})
        state = self.learn(state, "paper2learn",
                           pre={"q0": "a", "q1": "b", "q2": "b", "q3": "b"},
                           survey={"clarity": 4, "enjoyment": None})
        self.advance(state, {"preferred_approach": "paper2learn", "comparison": "Clear diagrams"})
        summary = export_data(self.folder / "data", self.folder / "export")
        contrast = summary["participant_contrasts"][0]
        self.assertEqual((contrast["baseline_gain_points"], contrast["paper2learn_gain_points"], contrast["gain_difference_points"]), (2, 3, 1))
        self.assertEqual(contrast["rating_differences"]["clarity"], 2)
        self.assertIsNone(contrast["rating_differences"]["enjoyment"])
        self.assertEqual(summary["contrast_summary"]["rating_differences"]["enjoyment"]["n"], 0)
        self.assertEqual(summary["contrast_summary"]["preference_counts"]["paper2learn"], 1)
        self.assertEqual(summary["by_paper_condition"]["a"]["baseline"]["gain_points"]["mean"], 2)
        self.assertEqual(summary["by_paper_condition"]["a"]["paper2learn"]["n_participants"], 0)
        self.assertIn("condition_label", (self.folder / "export" / "sessions.csv").read_text())

    def test_four_participants_fully_balance_the_four_sequences(self):
        original = config()
        generated = configure_participants(original, 4)
        self.assertEqual(len(original["assignments"]), 2)
        self.assertEqual(list(generated["assignments"]), ["P01", "P02", "P03", "P04"])
        self.assertEqual(generated["assignments"]["P04"], [
            {"paper_id": "b", "condition": "paper2learn"}, {"paper_id": "a", "condition": "baseline"}])
        allocation = allocation_balance(generated)
        self.assertTrue(allocation["fully_balanced"])
        self.assertEqual(allocation["paper_first"], {"a": 2, "b": 2})
        self.assertEqual(allocation["condition_first"], {"baseline": 2, "paper2learn": 2})
        self.assertEqual(allocation["paper_condition"]["a"], {"baseline": 2, "paper2learn": 2})

    def test_six_participants_balance_conditions_but_not_paper_order(self):
        generated = configure_participants(config(), 6)
        allocation = allocation_balance(generated)
        self.assertEqual(allocation["participants"], 6)
        self.assertEqual(allocation["paper_first"], {"a": 4, "b": 2})
        self.assertEqual(allocation["condition_first"], {"baseline": 3, "paper2learn": 3})
        self.assertEqual(allocation["paper_condition"], {"a": {"baseline": 3, "paper2learn": 3}, "b": {"baseline": 3, "paper2learn": 3}})
        self.assertFalse(allocation["fully_balanced"])
        self.assertTrue(allocation["balanced"]["within_each_paper"])
        self.assertFalse(allocation["balanced"]["paper_first"])

    def test_three_participants_preserve_imbalance_and_invalid_counts_rejected(self):
        allocation = allocation_balance(configure_participants(config(), 3))
        self.assertEqual(allocation["participants"], 3)
        self.assertEqual(allocation["paper_first"], {"a": 2, "b": 1})
        self.assertEqual(allocation["condition_first"], {"baseline": 2, "paper2learn": 1})
        self.assertFalse(allocation["fully_balanced"])
        for count in (0, -1, 101, True, "4"):
            with self.subTest(count=count), self.assertRaises(StudyError):
                configure_participants(config(), count)

    def test_expand_four_to_six_preserves_sessions_and_snapshot_hashes(self):
        four = configure_participants(config(), 4)
        six = configure_participants(config(), 6)
        self.study = Study(four, self.folder / "expand", clock=self.clock)
        state = self.start()
        original_row = stored_sessions(self.folder / "expand")[0]
        original_hash = original_row["config_hash"]
        expanded = Study(six, self.folder / "expand", clock=self.clock)
        self.assertEqual(expanded.get(state["token"]), state)
        self.assertEqual(stored_sessions(self.folder / "expand")[0]["config_hash"], original_hash)
        self.assertEqual(expanded.public_config()["allocation_balance"]["participants"], 6)
        summary = export_data(self.folder / "expand", self.folder / "expanded-export")
        self.assertEqual(summary["allocation"]["planned"]["participants"], 6)
        self.assertEqual(summary["allocation"]["enrolled"]["participants"], 1)
        self.assertEqual(summary["allocation"]["completed"]["participants"], 0)
        raw = json.loads((self.folder / "expanded-export" / "raw.json").read_text())
        self.assertEqual(len(raw["planned_config"]["assignments"]), 6)
        self.assertEqual(len(raw["sessions"][0]["config"]["assignments"]), 4)
        later = expanded.start({"participant_id": "P05", "consent": True})
        self.assertEqual(later["participant_id"], "P05")
        rows = stored_sessions(self.folder / "expand")
        self.assertNotEqual(rows[0]["config_hash"], rows[1]["config_hash"])

    def test_enrolled_study_rejects_shrink_reassignment_or_changed_questions(self):
        four = configure_participants(config(), 4)
        self.study = Study(four, self.folder / "fixed", clock=self.clock)
        self.start()
        cases = [configure_participants(config(), 2)]
        reassigned = configure_participants(config(), 6)
        reassigned["assignments"]["P01"] = list(reversed(reassigned["assignments"]["P01"]))
        cases.append(reassigned)
        changed = configure_participants(config(), 6)
        changed["papers"][0]["questions"][0]["prompt"] = "Changed question"
        cases.append(changed)
        for incompatible in cases:
            with self.subTest(config=incompatible), self.assertRaises(StudyError):
                Study(incompatible, self.folder / "fixed", clock=self.clock)
        self.assertEqual(len(stored_sessions(self.folder / "fixed")), 1)

    def test_started_intro_counted_and_rating_distributions_exported(self):
        state = self.start()
        summary = export_data(self.folder / "data", self.folder / "export")
        self.assertEqual(summary["paper_sessions_started"], 1)
        state = self.learn(state)
        summary = export_data(self.folder / "data", self.folder / "export")
        self.assertEqual(summary["paper_sessions_started"], 2)
        self.assertEqual(summary["papers"]["a"]["ratings"]["clarity"]["counts"],
                         {"1": 0, "2": 0, "3": 0, "4": 0, "5": 1})

    def test_delete_requires_exact_confirmation_and_removes_exported_row(self):
        state = self.start()
        self.start("P02")
        with self.assertRaises(StudyError):
            delete_participant(self.folder / "data", "P01", "P02")
        self.assertEqual(len(stored_sessions(self.folder / "data")), 2)
        delete_participant(self.folder / "data", "P01", "P01")
        with self.assertRaises(StudyError):
            self.study.get(state["token"])
        summary = export_data(self.folder / "data", self.folder / "export")
        self.assertEqual(summary["participants_enrolled"], 1)
        raw = json.loads((self.folder / "export" / "raw.json").read_text())
        self.assertEqual([s["participant_id"] for s in raw["sessions"]], ["P02"])
        # The removed ID can remain in the frozen assignment plan, but no response row remains.
        self.assertNotIn("P01,", (self.folder / "export" / "sessions.csv").read_text())

    def test_invalid_input_does_not_advance(self):
        for payload in ({"participant_id": [], "consent": True}, {"participant_id": "P01", "consent": False}, {"participant_id": "P01", "consent": True, "background": {"cs_experience": True}}):
            with self.subTest(payload=payload), self.assertRaises(StudyError):
                self.study.start(payload)
        state = self.start()
        with self.assertRaises(StudyError):
            self.advance(state, {"confidence": 6})
        self.assertEqual(self.study.get(state["token"])["revision"], 0)
        state = self.advance(state)
        for answers in ({"q0": "made-up"}, {"other": "a"}):
            with self.subTest(answers=answers), self.assertRaises(StudyError):
                self.advance(state, {"answers": answers})

    def test_csv_neutralizes_formula_text_without_mutating_raw(self):
        state = self.start(background={"field": "=SUM(1,2)"})
        state = self.advance(state)
        export_data(self.folder / "data", self.folder / "export")
        self.assertIn("'=SUM(1,2)", (self.folder / "export" / "sessions.csv").read_text())
        raw = json.loads((self.folder / "export" / "raw.json").read_text())
        self.assertEqual(raw["sessions"][0]["background"]["field"], "=SUM(1,2)")

    def test_stop_during_learning_records_partial_duration(self):
        state = self.advance(self.advance(self.start()))
        state = self.advance(state, {"app_url": "http://localhost:5173/?session=stopped"})
        self.clock.tick(70)
        state = self.study.advance({"token": state["token"], "revision": state["revision"]}, stop=True)
        self.assertEqual(state["stage"], "stopped")
        raw = stored_sessions(self.folder / "data")[0]
        self.assertEqual(raw["papers"][0]["learning"]["elapsed_seconds"], 70)
        self.assertTrue(raw["papers"][0]["learning"]["ended_early"])

    def test_stop_after_learning_target_is_not_an_early_finish(self):
        state = self.advance(self.advance(self.start()))
        state = self.advance(state, {"app_url": "http://localhost:5173/?session=stopped-late"})
        self.clock.tick(620)
        self.study.advance({"token": state["token"], "revision": state["revision"]}, stop=True)
        learning = stored_sessions(self.folder / "data")[0]["papers"][0]["learning"]
        self.assertEqual(learning["elapsed_seconds"], 620)
        self.assertFalse(learning["ended_early"])

    def test_recording_notes_does_not_extend_learning_duration(self):
        state = self.advance(self.advance(self.start()))
        state = self.advance(state, {"app_url": "http://localhost:5173/?session=notes"})
        self.clock.tick(600)
        state = self.advance(state)
        self.assertEqual(state["stage"], "learning_notes")
        self.clock.tick(90)
        state = self.advance(state, {"interruptions": "A slow visual took 20 seconds."})
        self.assertEqual(state["stage"], "post")
        export_data(self.folder / "data", self.folder / "export")
        raw = json.loads((self.folder / "export" / "raw.json").read_text())
        block = raw["sessions"][0]["papers"][0]
        self.assertEqual(block["learning"]["elapsed_seconds"], 600)
        self.assertEqual(block["learning_notes"]["response"]["interruptions"], "A slow visual took 20 seconds.")
        self.assertIn("A slow visual took 20 seconds.", (self.folder / "export" / "sessions.csv").read_text())


class HttpTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.study = Study(config(), self.temp.name, demo=True)
        self.server = make_server(self.study, 0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.close_server)

    def close_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port)
        headers = headers or {}
        if body is not None:
            headers.setdefault("Content-Type", "application/json")
        conn.request(method, path, json.dumps(body) if body is not None else None, headers)
        response = conn.getresponse()
        result = response.status, dict(response.getheaders()), response.read()
        conn.close()
        return result

    def test_http_roundtrip_and_source_files_not_served(self):
        status, headers, body = self.request("GET", "/api/config")
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["demo"])
        self.assertEqual(headers["Cache-Control"], "no-store")
        for path in ("/study.json", "/server.py", "/data/study.sqlite3", "/../study.json", "/api/export"):
            self.assertEqual(self.request("GET", path)[0], 404)
        status, _, body = self.request("POST", "/api/start", {"participant_id": "P01", "consent": True})
        self.assertEqual(status, 200)
        state = json.loads(body)
        status, _, body = self.request("GET", "/api/session?token=" + state["token"])
        self.assertEqual((status, json.loads(body)["stage"]), (200, "paper_intro"))

    def test_cross_origin_and_bad_host_rejected(self):
        self.assertEqual(self.request("GET", "/api/config", headers={"Host": "evil.example:8766"})[0], 403)
        self.assertEqual(self.request("POST", "/api/start", {"participant_id": "P01", "consent": True}, {"Origin": "https://evil.example"})[0], 403)
        self.assertEqual(stored_sessions(self.temp.name), [])


if __name__ == "__main__":
    unittest.main()
