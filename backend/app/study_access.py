"""Durable access windows for study-bound sessions; ordinary sessions are unrestricted.

The registry contains local study credentials and is never served or exported.
The study's saved state is the authority for the learning deadline. This module
uses only the standard library until install_guard() installs the HTTP adapter.
"""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timedelta, timezone
import hmac
import json
import os
from pathlib import Path
import re
import sqlite3
from urllib.parse import urlsplit

BACKEND = Path(__file__).resolve().parent.parent
CONTROL_HEADER = "X-Paper2Learn-Study-Control"
CONDITIONS = {"baseline", "paper2learn"}


def registry_path():
    folder = Path(os.environ.get("PAPER2LEARN_DATA_DIR") or BACKEND / "data")
    if not folder.is_absolute():
        folder = BACKEND / folder
    return folder.resolve() / "study_access.sqlite3"


def _return_url(value):
    url = urlsplit(value)
    if (url.scheme != "http" or url.hostname not in {"127.0.0.1", "localhost", "::1"}
            or not url.port or url.username or url.password or url.query or url.fragment
            or url.path not in ("", "/")):
        raise ValueError("Study return URL must be a local HTTP address with a port.")
    return value.rstrip("/") + "/"


def bind_session(condition, session_id, *, study_db, token, paper_index, return_url, registry=None):
    """Bind once; repeating the same binding is safe, changing it is rejected."""
    if condition not in CONDITIONS or not isinstance(session_id, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", session_id):
        raise ValueError("Invalid study learning session.")
    if not isinstance(token, str) or not token or len(token) > 200 or type(paper_index) is not int or paper_index < 0:
        raise ValueError("Invalid study binding.")
    row = (str(Path(study_db).resolve()), token, paper_index, _return_url(return_url))
    path = Path(registry) if registry is not None else registry_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=10)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS bindings (condition TEXT NOT NULL, session_id TEXT NOT NULL, study_db TEXT NOT NULL, token TEXT NOT NULL, paper_index INTEGER NOT NULL, return_url TEXT NOT NULL, PRIMARY KEY(condition,session_id))")
        current = db.execute("SELECT study_db,token,paper_index,return_url FROM bindings WHERE condition=? AND session_id=?", (condition, session_id)).fetchone()
        if current is not None and tuple(current) != row:
            raise ValueError("This learning session is already bound to a different study run.")
        if current is None:
            db.execute("INSERT INTO bindings VALUES (?,?,?,?,?,?)", (condition, session_id, *row))
    path.chmod(0o600)


def _now():
    return datetime.now(timezone.utc)


def status(condition, session_id, *, registry=None, now=None):
    """Return only public gate metadata, never study credentials or paper content."""
    moment = now or _now()
    public = {"bound": False, "active": True, "reason": "unbound", "deadline": None,
              "server_now": moment.isoformat(), "remaining_seconds": None, "return_url": None}
    path = Path(registry) if registry is not None else registry_path()
    try:
        if not path.exists():
            return public
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
            binding = db.execute("SELECT study_db,token,paper_index,return_url FROM bindings WHERE condition=? AND session_id=?", (condition, session_id)).fetchone()
        if binding is None:
            return public
        public.update(bound=True, active=False, reason="unavailable", remaining_seconds=0)
        study_db, token, index, return_url = binding
        public["return_url"] = _return_url(return_url)
        with closing(sqlite3.connect(Path(study_db).resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
            row = db.execute("SELECT state,config FROM sessions WHERE token=?", (token,)).fetchone()
        if row is None:
            return public
        state, config = (json.loads(value) for value in row)
        block = state["papers"][index]
        if block["condition"] != condition:
            return public
        if state["stage"] != "learning" or state["paper_index"] != index:
            reason = "not_started" if state["paper_index"] == index and state["stage"] in {"paper_intro", "pre", "ready"} else "finished"
            public["reason"] = reason
            return public
        if block.get("ready", {}).get("response", {}).get("app_session_id") != session_id:
            return public
        started = datetime.fromisoformat(block["learning"]["started_at"])
        seconds = config["learning_seconds"]
        if started.tzinfo is None or moment.tzinfo is None or type(seconds) not in (int, float) or seconds <= 0 or moment < started:
            return public
        deadline = started + timedelta(seconds=seconds)
        remaining = max(0, (deadline - moment).total_seconds())
        public.update(deadline=deadline.isoformat(), remaining_seconds=remaining,
                      active=remaining > 0, reason="active" if remaining > 0 else "expired")
        return public
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError, IndexError, OverflowError):
        # An unreadable registry cannot be treated as evidence that access is free.
        public.update(bound=True, active=False, reason="unavailable", remaining_seconds=0)
        return public


def _trusted_preparation(request, root_path):
    allowed = ((request.method == "GET" and request.url.path == root_path)
               or (request.method == "POST" and request.url.path == root_path + "/retry"))
    secret = os.environ.get("PAPER2LEARN_STUDY_CONTROL_TOKEN", "")
    supplied = request.headers.get(CONTROL_HEADER, "")
    return bool(allowed and secret and supplied and hmac.compare_digest(secret, supplied))


def install_guard(application, condition, prefix):
    """Gate every session resource, including nested PDFs, visuals, and mutations."""
    from starlette.responses import JSONResponse

    @application.get(prefix + "/{session_id}/study-status")
    def study_status(session_id: str):
        return JSONResponse(status(condition, session_id), headers={"Cache-Control": "no-store"})

    @application.middleware("http")
    async def study_window(request, call_next):
        match = re.match(re.escape(prefix) + r"/([^/]+)(?:/|$)", request.url.path)
        if match is None:
            return await call_next(request)
        session_id = match.group(1)
        root_path = prefix + "/" + session_id
        if request.method == "GET" and request.url.path == root_path + "/study-status":
            return await call_next(request)
        gate = status(condition, session_id)
        trusted = _trusted_preparation(request, root_path)
        if gate["bound"] and not gate["active"] and not trusted:
            return JSONResponse({"detail": "This study learning session is locked. Return to the study to continue.", "study_access": gate}, status_code=403, headers={"Cache-Control": "no-store"})
        response = await call_next(request)
        if gate["bound"]:
            response.headers["Cache-Control"] = "no-store"
            latest = status(condition, session_id)
            if not latest["active"] and not trusted:
                return JSONResponse({"detail": "This study learning session has ended. Return to the study to continue.", "study_access": latest}, status_code=403, headers={"Cache-Control": "no-store"})
        return response
