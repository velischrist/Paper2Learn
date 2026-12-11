"""Launcher checks with temporary settings and fake services; no paid calls."""

import contextlib
import errno
import io
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from dotenv import dotenv_values
import launch
from server import Study, configure_participants
from test_server import Clock, application_config


class PortTests(unittest.TestCase):
    def test_live_listener_is_rejected_but_recently_closed_connection_is_reusable(self):
        with socket.socket() as listener:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            port = listener.getsockname()[1]
            with self.assertRaisesRegex(RuntimeError, "already in use"):
                launch.free_port(port)
            with socket.create_connection(("127.0.0.1", port), timeout=2) as client:
                accepted, _ = listener.accept()
                # The server actively closes first, leaving its connection in
                # TIME_WAIT after the client acknowledges the close.
                accepted.close()
                self.assertEqual(client.recv(1), b"")
        launch.free_port(port)

    def test_permission_failure_is_not_misreported_as_an_existing_server(self):
        with patch.object(launch.socket, "socket", side_effect=PermissionError(errno.EACCES, "Permission denied")):
            with self.assertRaisesRegex(RuntimeError, "Permission denied") as error:
                launch.free_port(8768)
        self.assertNotIn("already in use", str(error.exception))


class KeyTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.backend = Path(temporary.name)
        (self.backend / ".env.example").write_text("OPENROUTER_API_KEY=\nPAPER2LEARN_API_BUDGET_USD=5.00\nPAPER2LEARN_MOCK_LLM=false\n")
        environment = patch.dict(os.environ, {}, clear=True)
        environment.start()
        self.addCleanup(environment.stop)
        directory = patch.object(launch, "BACKEND", self.backend)
        directory.start()
        self.addCleanup(directory.stop)

    def test_prompt_saves_key_once_without_changing_cap_or_printing_key(self):
        path = self.backend / ".env"
        path.write_text("# Keep our chosen budget\nOPENROUTER_API_KEY=\nPAPER2LEARN_API_BUDGET_USD=10.25\nOPENROUTER_MODEL=test/model\n")
        secret = "sk-or-local-test-key"
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch.object(launch.sys.stdin, "isatty", return_value=True), patch.object(launch.getpass, "getpass", return_value=secret) as prompt, contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            launch.ensure_key(False)
            os.environ.pop("OPENROUTER_API_KEY")
            launch.ensure_key(False)
        prompt.assert_called_once()
        values = dotenv_values(path)
        self.assertEqual(values["OPENROUTER_API_KEY"], secret)
        self.assertEqual(values["PAPER2LEARN_API_BUDGET_USD"], "10.25")
        self.assertEqual(values["OPENROUTER_MODEL"], "test/model")
        self.assertIn("# Keep our chosen budget", path.read_text())
        self.assertEqual(os.environ["OPENROUTER_API_KEY"], secret)
        self.assertNotIn(secret, stdout.getvalue() + stderr.getvalue())
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_existing_environment_key_and_budget_win_without_rewriting_settings(self):
        path = self.backend / ".env"
        contents = "OPENROUTER_API_KEY=local-file-key\nPAPER2LEARN_API_BUDGET_USD=8.75\n"
        path.write_text(contents)
        os.environ.update(OPENROUTER_API_KEY="environment-key", PAPER2LEARN_API_BUDGET_USD="12.00")
        with patch.object(launch.getpass, "getpass", side_effect=AssertionError("Must not ask again")):
            launch.ensure_key(False)
        self.assertEqual(path.read_text(), contents)
        self.assertEqual(os.environ["OPENROUTER_API_KEY"], "environment-key")
        self.assertEqual(os.environ["PAPER2LEARN_API_BUDGET_USD"], "12.00")

    def test_demo_never_prompts_for_key(self):
        with patch.object(launch.getpass, "getpass", side_effect=AssertionError("Demo must not ask for a key")), patch.object(launch.sys.stdin, "isatty", return_value=False):
            launch.ensure_key(True)
        self.assertEqual(os.environ["PAPER2LEARN_MOCK_LLM"], "true")
        self.assertFalse(os.environ.get("OPENROUTER_API_KEY"))

    def test_real_run_refuses_mock_mode_and_noninteractive_missing_key(self):
        os.environ["PAPER2LEARN_MOCK_LLM"] = "true"
        with self.assertRaisesRegex(RuntimeError, "Mock mode"):
            launch.ensure_key(False)
        os.environ["PAPER2LEARN_MOCK_LLM"] = "false"
        with patch.object(launch.sys.stdin, "isatty", return_value=False), self.assertRaisesRegex(RuntimeError, "terminal"):
            launch.ensure_key(False)

    def test_invalid_key_is_not_saved_or_echoed(self):
        with patch.object(launch.sys.stdin, "isatty", return_value=True), patch.object(launch.getpass, "getpass", return_value="secret with spaces"), contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(RuntimeError, "contained spaces") as error:
            launch.ensure_key(False)
        self.assertNotIn("secret with spaces", str(error.exception))
        self.assertFalse(dotenv_values(self.backend / ".env")["OPENROUTER_API_KEY"])


class LauncherTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name).resolve()
        self.config_path = self.folder / "study.json"
        self.config = application_config()
        self.config_path.write_text(json.dumps(self.config))
        environment = patch.dict(os.environ, {}, clear=True)
        environment.start()
        self.addCleanup(environment.stop)

    def run_launcher(self, args, **patches):
        with contextlib.ExitStack() as stack:
            services = stack.enter_context(patch.object(launch, "Services")).return_value
            stack.enter_context(patch.object(launch, "ensure_key"))
            stack.enter_context(patch.object(launch, "free_port"))
            stack.enter_context(patch.object(launch.signal, "signal"))
            stack.enter_context(patch("server.runtime_metadata", return_value={"python": "test", "app_git_revision": "test", "app_git_worktree_dirty": False}))
            download = stack.enter_context(patch.object(launch.subprocess, "run"))
            browser = stack.enter_context(patch.object(launch.webbrowser, "open"))
            stack.enter_context(patch.object(launch.time, "sleep", side_effect=KeyboardInterrupt))
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            stderr = stack.enter_context(contextlib.redirect_stderr(io.StringIO()))
            if "ready_error" in patches:
                services.ready.side_effect = patches["ready_error"]
            result = launch.main(["--config", str(self.config_path), "--no-open", *args])
            return result, services, download, browser, stderr.getvalue()

    def test_demo_paths_are_isolated_and_restart_keeps_answers(self):
        data = self.folder / "demo"
        args = ["--demo", "--participants", "4", "--data-dir", str(data)]
        result, services, download, browser, _ = self.run_launcher(args)
        self.assertEqual(result, 0)
        self.assertEqual(os.environ["PAPER2LEARN_DATA_DIR"], str(data / "paper2learn"))
        self.assertEqual(services.start.call_count, 3)
        services.close.assert_called_once()
        browser.assert_not_called()
        study_command = services.start.call_args_list[-1].args[1]
        self.assertIn("--self-serve", study_command)
        self.assertIn(str(data / "baseline"), study_command)
        launch_config = json.loads((data / "launch-config.json").read_text())
        study = Study(configure_participants(launch_config, 4), data, demo=True, clock=Clock())
        state = study.start({"participant_id": "P01", "consent": True, "background": {"field": "CS"}})
        before = study.get(state["token"])
        result, *_ = self.run_launcher(args)
        self.assertEqual(result, 0)
        self.assertEqual(study.get(state["token"]), before)

    def test_real_run_preserves_existing_app_data_setting_and_stops_on_failure(self):
        os.environ["PAPER2LEARN_DATA_DIR"] = "existing-shared-budget"
        result, services, _, browser, error = self.run_launcher(
            ["--data-dir", str(self.folder / "real")], ready_error=RuntimeError("App failed"))
        self.assertEqual(result, 1)
        self.assertEqual(os.environ["PAPER2LEARN_DATA_DIR"], "existing-shared-budget")
        self.assertEqual(services.start.call_count, 1)
        services.close.assert_called_once()
        browser.assert_not_called()
        self.assertIn("App failed", error)

    def test_rejected_restart_does_not_overwrite_existing_launch_config(self):
        data = self.folder / "real"
        args = ["--participants", "4", "--data-dir", str(data)]
        result, *_ = self.run_launcher(args)
        self.assertEqual(result, 0)
        path = data / "launch-config.json"
        prior = path.read_bytes()
        study = Study(configure_participants(json.loads(prior), 4), data, clock=Clock())
        state = study.start({"participant_id": "P01", "consent": True, "background": {}})
        self.config["version"] = "incompatible-new-instrument"
        self.config_path.write_text(json.dumps(self.config))
        result, services, download, _, error = self.run_launcher(args)
        self.assertEqual(result, 1)
        services.start.assert_not_called()
        download.assert_not_called()
        self.assertEqual(path.read_bytes(), prior)
        self.assertEqual(study.get(state["token"]), state)
        self.assertIn("already contains responses", error)

    def test_service_cleanup_terminates_groups_and_waits_for_children(self):
        services = launch.Services()
        first, second = MagicMock(pid=101), MagicMock(pid=202)
        second.wait.side_effect = [subprocess.TimeoutExpired("test", 0), 0]
        services.children = [("first", first), ("second", second)]
        with patch.object(launch.os, "killpg") as terminate:
            services.close()
        self.assertEqual(terminate.call_args_list[0].args, (202, signal.SIGTERM))
        self.assertEqual(terminate.call_args_list[1].args, (101, signal.SIGTERM))
        terminate.assert_any_call(202, signal.SIGKILL)
        self.assertEqual(first.wait.call_count, 2)
        self.assertEqual(second.wait.call_count, 2)


if __name__ == "__main__":
    unittest.main()
