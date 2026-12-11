"""Database identity for browser resume isolation; no servers or model calls."""

import copy
import tempfile
import unittest
from pathlib import Path

from server import Study, StudyError, configure_participants
from test_server import Clock, config


class StorageIdentityTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.clock = Clock()
        self.config = config()

    def study(self, name="first", config_override=None, **kwargs):
        return Study(config_override or self.config, self.folder / name, clock=self.clock, **kwargs)

    def enroll(self, study):
        return study.start({"participant_id": "P01", "consent": True, "background": {"field": "nontechnical"}})

    def test_same_instrument_in_different_folders_has_distinct_public_identity(self):
        first, second = self.study(), self.study("second")
        self.assertRegex(first.storage_id, r"^[0-9a-f]{32}$")
        self.assertNotEqual(first.storage_id, second.storage_id)
        self.assertEqual(first.public_config()["storage_id"], first.storage_id)
        self.assertNotIn(str(self.folder), first.storage_id)
        state = self.enroll(first)
        self.assertNotEqual(first.storage_id, state["token"])

    def test_restart_preserves_identity_and_saved_responses(self):
        first = self.study()
        state = self.enroll(first)
        state = first.advance({"token": state["token"], "revision": state["revision"],
                               "response": {"prior_familiarity": 1, "read_before": "no", "confidence": 2}})
        restarted = self.study()
        self.assertEqual(first.storage_id, restarted.storage_id)
        self.assertEqual(state, restarted.get(state["token"]))

    def test_older_database_receives_identity_without_rewriting_response_or_config(self):
        original = self.study()
        state = self.enroll(original)
        with original.connect() as connection:
            connection.execute("DELETE FROM metadata WHERE key='storage_id'")
            before = connection.execute("SELECT token,participant_id,state,config FROM sessions").fetchall()
        upgraded = self.study()
        self.assertRegex(upgraded.storage_id, r"^[0-9a-f]{32}$")
        with upgraded.connect() as connection:
            self.assertEqual(before, connection.execute("SELECT token,participant_id,state,config FROM sessions").fetchall())
        self.assertEqual(state, upgraded.get(state["token"]))
        self.assertEqual(upgraded.storage_id, self.study().storage_id)

    def test_assignment_expansion_keeps_identity_and_existing_session(self):
        first = self.study(config_override=configure_participants(self.config, 4))
        state = self.enroll(first)
        expanded = self.study(config_override=configure_participants(self.config, 6))
        self.assertEqual(first.storage_id, expanded.storage_id)
        self.assertEqual(state, expanded.get(state["token"]))
        self.assertIn("P06", expanded.public_config()["participants"])

    def test_real_and_demo_folders_have_independent_identities(self):
        real, demo = self.study("real"), self.study("demo", demo=True)
        self.assertNotEqual(real.storage_id, demo.storage_id)
        self.enroll(demo)
        with self.assertRaises(StudyError):
            self.study("demo", demo=False)
        self.assertEqual(demo.storage_id, self.study("demo", demo=True).storage_id)

    def test_rejected_instrument_change_does_not_replace_identity(self):
        first = self.study()
        state = self.enroll(first)
        changed = copy.deepcopy(self.config)
        changed["version"] = "incompatible"
        with self.assertRaises(StudyError):
            self.study(config_override=changed)
        resumed = self.study()
        self.assertEqual(first.storage_id, resumed.storage_id)
        self.assertEqual(state, resumed.get(state["token"]))


if __name__ == "__main__":
    unittest.main()
