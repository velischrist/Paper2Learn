"""Participant-scoped result bundles. No model calls or changes to app databases."""

from __future__ import annotations

import io
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import uuid
import zipfile
from contextlib import closing, contextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent.parent / "backend"
STAGES = ("paper_intro", "pre", "ready", "learning", "learning_notes", "post", "application", "survey")


def pick(value, keys):
    return {key: value[key] for key in keys if key in value}


@contextmanager
def read_database(path):
    connection = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=10)
    connection.row_factory = sqlite3.Row
    try:
        yield connection
    finally:
        connection.close()


def clean_state(state):
    """Keep response records, not credentials or future internal preparation state."""
    result = pick(state, ("revision", "participant_id", "stage", "paper_index", "order", "demo",
                          "config_hash", "created_at", "updated_at", "completed_at", "stopped_at",
                          "stopped_at_stage", "consent", "quote_permission", "background"))
    result["runtime"] = pick(state.get("runtime", {}),
                             ("python", "app_git_revision", "app_git_worktree_dirty"))
    response_keys = {
        "paper_intro": ("prior_familiarity", "read_before", "confidence"),
        "pre": ("answers",), "post": ("answers",), "application": ("answers",),
        "ready": ("app_url", "app_origin", "app_session_id"),
        "learning": ("early_reason", "interruptions"),
        "learning_notes": ("interruptions",),
        "survey": ("confidence", "clarity", "ease", "enjoyment", "reuse", "background_fit",
                   "features", "most_helpful", "confusing", "adaptation"),
        "final": ("preferred_approach", "comparison", "improvement"),
    }

    def record(value, stage):
        entry = pick(value, ("submitted_at", "started_at", "ended_at", "stopped_at", "elapsed_seconds", "ended_early", "timed_out"))
        if "response" in value:
            entry["response"] = pick(value["response"], response_keys[stage])
        return entry

    result["background"] = pick(result.get("background", {}), ("field", "cs_experience", "ai_frequency"))
    result["papers"] = []
    for block in state["papers"]:
        cleaned = pick(block, ("paper_id", "condition"))
        cleaned.update({stage: record(block[stage], stage) for stage in STAGES if stage in block})
        result["papers"].append(cleaned)
    if "final" in state:
        result["final"] = record(state["final"], "final")
    return result


def preparation_records(connection, token):
    if not connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='preparations'").fetchone():
        return []
    records = []
    for row in connection.execute("SELECT paper_index, record FROM preparations WHERE token=? ORDER BY paper_index", (token,)):
        value = json.loads(row["record"])
        record = {"paper_index": row["paper_index"],
                  **pick(value, ("condition", "paper_id", "app_session_id", "status", "created_at"))}
        if isinstance(value.get("source"), dict):
            record["source"] = pick(value["source"], ("url", "sha256", "filename"))
        records.append(record)
    return records


def baseline_metrics(folder, session_ids):
    """The baseline export's metadata/metrics, restricted before reading requests."""
    output = []
    with read_database(Path(folder) / "baseline.sqlite3") as db:
        for session_id in sorted(session_ids):
            row = db.execute("SELECT metadata FROM sessions WHERE id=?", (session_id,)).fetchone()
            if row is None:
                continue
            metadata = pick(json.loads(row["metadata"]),
                            ("id", "filename", "page_count", "paper_sha256", "model_name", "condition",
                             "mock", "created_at", "prompt_sha256"))
            turns = []
            for turn in db.execute("SELECT request_id, retry_of, status, created_at, finished_at, elapsed_seconds, usage FROM requests WHERE session_id=? ORDER BY rowid", (session_id,)):
                clean = dict(turn)
                # Usage is model transport metadata; retain numeric counters only.
                usage = json.loads(clean.pop("usage") or "{}")
                clean["usage"] = {key: value for key, value in usage.items()
                                  if key in ("input_tokens", "output_tokens", "total_tokens", "cost_usd", "cost")
                                  and isinstance(value, (int, float)) and not isinstance(value, bool)}
                turns.append(clean)
            metadata["requests"] = turns
            metadata["completed_replies"] = sum(turn["status"] == "complete" for turn in turns)
            output.append(metadata)
    return output


def clean_app_metrics(session):
    result = pick(session, ("session_id", "paper_title", "page_count", "status", "mock", "learner_messages"))
    result["tools"] = pick(session["tools"], ("initial", "final", "theme", "changes")) if session.get("tools") else None
    result["feedback"] = pick(session["feedback"], ("clarity", "enjoyment", "comment")) if session.get("feedback") else None
    result["quiz_attempts"] = [pick(attempt, ("quiz_id", "quiz_title", "question_id", "question", "attempt", "selected", "correct"))
                               for attempt in session.get("quiz_attempts", [])]
    result["generations"] = [pick(generation, ("kind", "model", "seconds", "succeeded", "input_tokens", "output_tokens"))
                             for generation in session.get("generations", [])]
    return result


def paper2learn_metrics(session_ids, data_dir=None):
    environment = os.environ.copy()
    if data_dir is not None:
        environment["PAPER2LEARN_DATA_DIR"] = str(Path(data_dir).resolve())
    process = subprocess.run(
        [str(BACKEND / ".venv" / "bin" / "python"), str(Path(__file__).resolve()),
         "--app-export", json.dumps(sorted(session_ids))], cwd=BACKEND, env=environment,
        text=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30, check=True,
    )
    return [clean_app_metrics(session) for session in json.loads(process.stdout)["sessions"]
            if session.get("session_id") in session_ids]


def _app_export(session_ids):
    """Reuse the app exporter against a read-only, session-filtered connection."""
    sys.path.insert(0, str(BACKEND))
    from app import storage

    @contextmanager
    def scoped_connection():
        with read_database(storage.data_dir() / "paper2learn.sqlite3") as db:
            # A TEMP view shadows only this connection's sessions table; the real
            # file is read-only. Filtering here also avoids parsing unrelated data.
            quoted_ids = ",".join("'" + item.replace("'", "''") + "'" for item in session_ids)
            db.execute(f"CREATE TEMP VIEW sessions AS SELECT rowid AS rowid, * FROM main.sessions WHERE id IN ({quoted_ids})")
            yield db

    storage.connect = scoped_connection
    print(json.dumps({"sessions": storage.export_sessions()}))


def build_results_zip(study, token, *, baseline_data_dir=None, backend_data_dir=None):
    """Return (filename, ZIP bytes) for one finished/stopped authenticated run.

    Missing app metrics are noted in the bundle, never a reason to lose responses.
    Repeating this action is safe and can recover metrics after an app is restored.
    """
    # Local import keeps this module importable by its backend export subprocess.
    server = sys.modules[type(study).__module__]
    StudyError, canonical = server.StudyError, server.canonical
    export_data, now, runtime_metadata = server.export_data, server.now, server.runtime_metadata

    with read_database(study.db) as db:
        state = study.load(db, token)
        if state["stage"] not in ("complete", "stopped"):
            raise StudyError("Finish or stop the study before downloading results.", 409)
        raw_config = db.execute("SELECT config FROM sessions WHERE token=?", (token,)).fetchone()["config"]
        planned = db.execute("SELECT value FROM metadata WHERE key='planned_config'").fetchone()
        preparations = preparation_records(db, token)
    clean = clean_state(state)
    linked = {"baseline": set(), "paper2learn": set()}
    for block in clean["papers"]:
        session_id = block.get("ready", {}).get("response", {}).get("app_session_id")
        if session_id:
            linked[block["condition"]].add(session_id)
    for prepared in preparations:
        if prepared.get("app_session_id") and prepared.get("condition") in linked:
            linked[prepared["condition"]].add(prepared["app_session_id"])
    warnings = []
    metrics = {"baseline": [], "paper2learn": []}
    baseline_folder = baseline_data_dir or getattr(study, "baseline_data_dir", None) or study.data_dir / "baseline"
    backend_folder = backend_data_dir or getattr(study, "backend_data_dir", None)
    for condition in linked:
        if not linked[condition]:
            continue
        try:
            sessions = (baseline_metrics(baseline_folder, linked[condition]) if condition == "baseline"
                        else paper2learn_metrics(linked[condition], backend_folder))
            # A real study must never silently incorporate mock learning data.
            sessions = [session for session in sessions if study.demo or session.get("mock") is not True]
            metrics[condition] = sessions
            found = {session.get("id" if condition == "baseline" else "session_id") for session in sessions}
            if linked[condition] - found:
                warnings.append(f"Some {condition} session metrics are missing or mock-only. Study responses are included; ask the person who invited you before deleting local data.")
        except (OSError, ValueError, TypeError, KeyError, sqlite3.Error, subprocess.SubprocessError):
            warnings.append(f"Could not read {condition} metrics. Study responses are included. Restore the local app data and download again if possible.")
    identity = canonical([state["participant_id"], state["created_at"], state["config_hash"]])
    run_id = str(uuid.uuid5(uuid.NAMESPACE_URL, "paper2learn-study:" + identity))
    manifest = {
        "format_version": 1, "run_id": run_id, "participant_id": state["participant_id"],
        "status": state["stage"], "demo": study.demo, "exported_at": now(),
        "study_version": json.loads(raw_config)["version"], "config_hash": state["config_hash"],
        "runtime_at_start": clean["runtime"], "runtime_at_export": runtime_metadata(),
        "assignments": state["order"], "preparations": preparations,
        "linked_session_ids": {condition: sorted(ids) for condition, ids in linked.items()},
        "warnings": warnings,
    }
    # Reuse the existing scoring/export implementation on a one-participant copy.
    # Its only database writes are to this temporary directory, never source data.
    with tempfile.TemporaryDirectory(prefix="paper2learn-results-") as temporary:
        folder = Path(temporary)
        with closing(sqlite3.connect(folder / "study.sqlite3")) as db, db:
            db.execute("CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            db.execute("CREATE TABLE sessions (token TEXT PRIMARY KEY, participant_id TEXT, state TEXT, config TEXT)")
            db.executemany("INSERT INTO metadata VALUES (?, ?)",
                           [("demo", str(study.demo)), ("planned_config", planned["value"] if planned else raw_config)])
            db.execute("INSERT INTO sessions VALUES (?, ?, ?, ?)", ("", state["participant_id"], canonical(clean), raw_config))
        for condition in metrics:
            (folder / f"{condition}.json").write_text(json.dumps({"sessions": metrics[condition]}, indent=2) + "\n", encoding="utf-8")
        export_data(folder, folder, include_demo=study.demo, paper2learn_export=folder / "paper2learn.json")
        (folder / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        (folder / "README.txt").write_text(
            "Paper2Learn study results\n\n"
            "Send this ZIP to the person who invited you. Downloading does not send it automatically.\n"
            "The bundle contains this participant's study responses and linked learning-app metrics.\n"
            "It excludes API keys, resume credentials, chat transcripts, PDFs, and full databases.\n"
            "Check manifest.json for missing-metric warnings and the demo flag. Keep local data until receipt is confirmed.\n"
            "Repeated-question gains and post-only application scores are separate outcomes.\n"
            "Use run_id to recognize repeated downloads of the same run; participant codes alone can repeat across computers.\n",
            encoding="utf-8",
        )
        content = io.BytesIO()
        names = ("README.txt", "manifest.json", "raw.json", "sessions.csv", "summary.json", "baseline.json", "paper2learn.json")
        with zipfile.ZipFile(content, "w", zipfile.ZIP_DEFLATED) as archive:
            for name in names:
                archive.write(folder / name, name)
    safe_code = re.sub(r"[^A-Za-z0-9_.-]", "_", state["participant_id"])
    filename = f"paper2learn-{safe_code}-{'demo-' if study.demo else ''}results.zip"
    return filename, content.getvalue()


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--app-export":
        _app_export(json.loads(sys.argv[2]))
    else:
        raise SystemExit("This module is used by the local study server.")
