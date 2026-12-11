#!/usr/bin/env python3
"""One-command local participant study, with process cleanup and resumable data."""
from __future__ import annotations

import argparse
import errno
import getpass
import json
import os
import secrets
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener
import webbrowser

from dotenv import load_dotenv, set_key
from server import Study, StudyError, configure_participants, validate_config

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BACKEND = ROOT / "backend"


def ensure_key(demo):
    """Never put a key in command arguments, logs, the browser, or study data."""
    path = BACKEND / ".env"
    if not path.exists():
        path.write_bytes((BACKEND / ".env.example").read_bytes())
        path.chmod(0o600)
    load_dotenv(path, override=False)
    if demo:
        os.environ["PAPER2LEARN_MOCK_LLM"] = "true"
        return
    if os.environ.get("PAPER2LEARN_MOCK_LLM", "").lower() in ("true", "1", "yes"):
        raise RuntimeError("Mock mode is enabled in your environment or backend/.env. Use ./human_study/study.sh --demo for a rehearsal, or disable PAPER2LEARN_MOCK_LLM for real responses.")
    key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not key:
        if not sys.stdin.isatty():
            raise RuntimeError("Run ./human_study/study.sh in a terminal to enter your OpenRouter API key, or set OPENROUTER_API_KEY in backend/.env.")
        print("Enter the OpenRouter API key provided for this study (or your own key with credit).")
        key = getpass.getpass("OpenRouter API key (hidden): ").strip()
        if not key or any(c.isspace() for c in key):
            raise RuntimeError("The key was empty or contained spaces. Run ./human_study/study.sh again to re-enter it.")
        # python-dotenv quotes safely, preserving the other local settings.
        set_key(str(path), "OPENROUTER_API_KEY", key, quote_mode="always")
        path.chmod(0o600)
        print("Saved the key locally in backend/.env. You only need to enter it once.")
    os.environ["OPENROUTER_API_KEY"] = key


def free_port(port):
    if not 1 <= port <= 65535:
        raise RuntimeError(f"Invalid port: {port}.")
    try:
        with socket.socket() as sock:
            # Match the servers: recently closed connections in TIME_WAIT must
            # not prevent a restart. A live listener still fails bind/listen.
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("127.0.0.1", port))
            sock.listen(1)
    except OSError as exc:
        if exc.errno == errno.EADDRINUSE:
            raise RuntimeError(f"Port {port} is already in use. Stop the existing server before starting the study.") from None
        raise RuntimeError(f"Could not check port {port}: {exc.strerror or exc}. Check local network permissions.") from None


class Services:
    def __init__(self):
        self.children = []
        self.http = build_opener(ProxyHandler({}))

    def start(self, name, command):
        child = subprocess.Popen(command, cwd=ROOT, start_new_session=True)
        self.children.append((name, child))
        return child

    def check(self):
        for name, child in self.children:
            if child.poll() is not None:
                raise RuntimeError(f"{name} stopped. Check the error above, then run ./human_study/study.sh again. Your saved study progress is kept.")

    def ready(self, name, url, timeout=60):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.check()
            try:
                with self.http.open(url, timeout=2) as response:
                    if response.status == 200:
                        return
            except (URLError, OSError):
                pass
            time.sleep(0.25)
        raise RuntimeError(f"{name} did not become ready. Check the terminal output and run ./human_study/study.sh again.")

    def close(self):
        # Each service owns its process group; this also stops dev.sh's children.
        for _, child in reversed(self.children):
            try:
                os.killpg(child.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        deadline = time.monotonic() + 8
        for _, child in self.children:
            try:
                child.wait(timeout=max(0.1, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                pass
        for _, child in self.children:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            child.wait()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", "--mock", action="store_true", help="Free rehearsal with fake model responses and separate data")
    parser.add_argument("--participants", type=int, default=6, help="Available assigned codes, 1–100 (default: 6); use the same count across participants")
    parser.add_argument("--no-open", action="store_true", help="Print the study URL without opening a browser")
    parser.add_argument("--data-dir", type=Path, help="Use a different study response folder")
    parser.add_argument("--config", type=Path, default=HERE / "study.json")
    parser.add_argument("--port", type=int, default=8766, help="Study port (default: 8766)")
    parser.add_argument("--baseline-port", type=int, default=8768)
    parser.add_argument("--backend-port", type=int, default=int(os.environ.get("BACKEND_PORT", "8000")))
    parser.add_argument("--frontend-port", type=int, default=int(os.environ.get("FRONTEND_PORT", "5173")))
    args = parser.parse_args(argv)
    services = Services()
    def interrupted(signum, frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, interrupted)
    try:
        if not 1 <= args.participants <= 100:
            raise RuntimeError("Use a participant count between 1 and 100.")
        ports = (args.port, args.baseline_port, args.backend_port, args.frontend_port)
        if len(set(ports)) != len(ports):
            raise RuntimeError("The four services need different ports.")
        for port in ports:
            free_port(port)
        ensure_key(args.demo)
        data = (args.data_dir or HERE / ("demo-data" if args.demo else "data") / "selfserve-v6").resolve()
        data.mkdir(parents=True, exist_ok=True)
        if args.demo:
            os.environ["PAPER2LEARN_DATA_DIR"] = str(data / "paper2learn")
            print("DEMO: fake learning content, no paid model calls. Keep these results out of the study.", flush=True)
        os.environ["BACKEND_PORT"] = str(args.backend_port)
        os.environ["FRONTEND_PORT"] = str(args.frontend_port)
        # Backend-only preparation credential; never sent to browsers or exports.
        os.environ["PAPER2LEARN_STUDY_CONTROL_TOKEN"] = secrets.token_urlsafe(32)
        config = json.loads(args.config.read_text())
        config["conditions"]["baseline"]["base_url"] = f"http://127.0.0.1:{args.baseline_port}"
        config["conditions"]["paper2learn"]["base_url"] = f"http://localhost:{args.frontend_port}"
        runtime_config = data / "launch-config.json"

        # Validate/resume the saved instrument before starting any model services.
        Study(configure_participants(validate_config(config), args.participants), data, args.demo)
        config_temporary = data / "launch-config.json.tmp"
        config_temporary.write_text(json.dumps(config, indent=2) + "\n")
        config_temporary.replace(runtime_config)
        cache = HERE / "paper-cache"
        print("Preparing the two study PDFs. First-time downloads may take a moment...", flush=True)
        subprocess.run([sys.executable, str(HERE / "learning.py"), "prepare-papers", "--cache-dir", str(cache)], check=True)

        print("Starting Paper2Learn (installing dependencies on the first run)...", flush=True)
        services.start("Paper2Learn", [str(ROOT / "dev.sh")] + (["--mock"] if args.demo else []))
        services.ready("Paper2Learn", f"http://localhost:{args.frontend_port}/", timeout=600)
        baseline_dir = data / "baseline"
        services.start("Paper chatbot", [sys.executable, str(HERE / "baseline.py"), "--port", str(args.baseline_port), "--data-dir", str(baseline_dir)] + (["--mock"] if args.demo else []))
        services.ready("Paper chatbot", f"http://127.0.0.1:{args.baseline_port}/api/config")
        services.start("Study", [sys.executable, str(HERE / "server.py"), "serve", "--self-serve", "--config", str(runtime_config), "--participants", str(args.participants), "--data-dir", str(data), "--paper-cache", str(cache), "--baseline-data-dir", str(baseline_dir), "--backend-url", f"http://127.0.0.1:{args.backend_port}", "--port", str(args.port)] + (["--demo"] if args.demo else []))
        url = f"http://127.0.0.1:{args.port}"
        services.ready("Study", url + "/api/config")
        print(f"\nYour study is ready: {url}\nUse the participant code from the person who invited you.\nKeep this terminal open. Press Ctrl+C when finished to stop all services.\nYour progress is saved in {data}", flush=True)
        if not args.no_open:
            try:
                if not webbrowser.open(url):
                    print(f"Open {url} in your browser to begin.", flush=True)
            except webbrowser.Error:
                print(f"Open {url} in your browser to begin.", flush=True)
        while True:
            services.check()
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nStopping the study services. Saved progress is kept.", flush=True)
        return 0
    except (RuntimeError, StudyError, OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"Study could not start: {exc}", file=sys.stderr)
        return 1
    finally:
        services.close()


if __name__ == "__main__":
    raise SystemExit(main())
