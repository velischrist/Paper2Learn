"""SQLite records and local PDF files."""

import json
import logging
import os
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ValidationError

from . import tools
from .models import BACKEND_DIR

logger = logging.getLogger(__name__)
from .schemas import (
    MAX_QUIZ_ATTEMPTS,
    Feedback,
    Guide,
    Message,
    MessageContext,
    MessageContextRef,
    Paper,
    Passage,
    Preferences,
    PreferencesUpdate,
    PublicArtifact,
    PublicQuiz,
    PublicVisual,
    Quiz,
    QuizAttempt,
    QuizQuestion,
    SessionView,
    TOOL_IDS,
    Visual,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS papers (
    id TEXT PRIMARY KEY,
    filename TEXT NOT NULL,
    file_path TEXT NOT NULL,
    page_count INTEGER NOT NULL,
    passages TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    paper_id TEXT NOT NULL REFERENCES papers(id),
    background TEXT NOT NULL,
    status TEXT NOT NULL,
    error TEXT,
    mock INTEGER NOT NULL,
    guide TEXT
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES sessions(id),
    request_id TEXT,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    context TEXT,
    UNIQUE (session_id, request_id)
);
-- An artifact stays hidden until its turn succeeds and sets message_id.
CREATE TABLE IF NOT EXISTS artifacts (
    position INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT NOT NULL UNIQUE,
    session_id TEXT NOT NULL REFERENCES sessions(id),
    kind TEXT NOT NULL,
    data TEXT NOT NULL,
    message_id INTEGER REFERENCES messages(id)
);
CREATE TABLE IF NOT EXISTS quiz_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES sessions(id),
    quiz_id TEXT NOT NULL REFERENCES artifacts(id),
    question_id TEXT NOT NULL,
    selected INTEGER NOT NULL,
    correct INTEGER NOT NULL,
    request_id TEXT NOT NULL,
    UNIQUE (session_id, request_id)
);
CREATE TABLE IF NOT EXISTS feedback (
    session_id TEXT PRIMARY KEY REFERENCES sessions(id),
    clarity INTEGER,
    enjoyment INTEGER,
    comment TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS generations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES sessions(id),
    kind TEXT NOT NULL,
    model TEXT NOT NULL,
    seconds REAL NOT NULL,
    succeeded INTEGER NOT NULL,
    input_tokens INTEGER,
    output_tokens INTEGER
);
"""

# Columns added after milestone 1. Databases created earlier gain them on startup.
SESSION_COLUMNS = {
    "chat_status": "TEXT NOT NULL DEFAULT 'idle'",
    "chat_error": "TEXT",
    "checkpoint_id": "TEXT",  # Where the next teacher turn continues from.
    "preferences": "TEXT",  # The learner's tools and color, as Preferences JSON.
}
MESSAGE_COLUMNS = {"context": "TEXT"}


class ContextNotFound(Exception):
    """A selected item is not available in this session."""


# Visuals saved before code generation stored a diagram or table spec instead.
OLD_VISUAL_HTML = "<p>This visual was made by an older version. Ask for it again.</p>"


def data_dir() -> Path:
    return Path(os.getenv("PAPER2LEARN_DATA_DIR") or BACKEND_DIR / "data")


def checkpoints_path() -> Path:
    return data_dir() / "checkpoints.sqlite3"


@contextmanager
def connect():
    connection = sqlite3.connect(data_dir() / "paper2learn.sqlite3")
    connection.row_factory = sqlite3.Row
    try:
        with connection:  # Commits on success, rolls back on error.
            yield connection
    finally:
        connection.close()


def init(*, recover_interrupted: bool = True) -> None:
    """Create storage; only a server restart should interrupt abandoned work."""
    (data_dir() / "uploads").mkdir(parents=True, exist_ok=True)
    with connect() as db:
        db.executescript(SCHEMA)
        existing = {row["name"] for row in db.execute("PRAGMA table_info(sessions)")}
        for name, definition in SESSION_COLUMNS.items():
            if name not in existing:
                db.execute(f"ALTER TABLE sessions ADD COLUMN {name} {definition}")
        message_columns = {
            row["name"] for row in db.execute("PRAGMA table_info(messages)")
        }
        for name, definition in MESSAGE_COLUMNS.items():
            if name not in message_columns:
                db.execute(f"ALTER TABLE messages ADD COLUMN {name} {definition}")
        if not recover_interrupted:
            return
        db.execute(
            "UPDATE sessions SET status = 'interrupted', "
            "error = 'The server restarted before this guide finished.' "
            "WHERE status = 'preparing'"
        )
        db.execute(
            "UPDATE sessions SET chat_status = 'interrupted', "
            "chat_error = 'The server restarted before the teacher answered.' "
            "WHERE chat_status = 'thinking'"
        )


def create_session(
    filename: str,
    data: bytes,
    page_count: int,
    passages: list[Passage],
    background: str,
    mock: bool,
) -> str:
    paper_id, session_id = uuid4().hex, uuid4().hex
    path = data_dir() / "uploads" / f"{paper_id}.pdf"  # Never a client-chosen path.
    path.write_bytes(data)
    passages_json = json.dumps([passage.model_dump() for passage in passages])
    with connect() as db:
        db.execute(
            "INSERT INTO papers VALUES (?, ?, ?, ?, ?)",
            (paper_id, filename, str(path), page_count, passages_json),
        )
        db.execute(
            "INSERT INTO sessions (id, paper_id, background, status, mock) "
            "VALUES (?, ?, ?, 'preparing', ?)",
            (session_id, paper_id, background, mock),
        )
    return session_id


def _session_row(db: sqlite3.Connection, session_id: str) -> sqlite3.Row | None:
    return db.execute(
        "SELECT s.*, p.filename, p.page_count FROM sessions s "
        "JOIN papers p ON p.id = s.paper_id WHERE s.id = ?",
        (session_id,),
    ).fetchone()


def _attempts(
    db: sqlite3.Connection, session_id: str, quiz_id: str
) -> dict[str, list[QuizAttempt]]:
    rows = db.execute(
        "SELECT question_id, selected, correct FROM quiz_attempts "
        "WHERE session_id = ? AND quiz_id = ? ORDER BY id",
        (session_id, quiz_id),
    ).fetchall()
    attempts: dict[str, list[QuizAttempt]] = {}
    for row in rows:
        attempts.setdefault(row["question_id"], []).append(
            QuizAttempt(selected=row["selected"], correct=bool(row["correct"]))
        )
    return attempts


def _visual(row: sqlite3.Row) -> Visual:
    data = json.loads(row["data"])
    data.setdefault("html", OLD_VISUAL_HTML)
    return Visual(**{**data, "message_id": row["message_id"]})


def _public_quiz(row: sqlite3.Row, attempts: dict[str, list[QuizAttempt]]) -> PublicQuiz:
    return Quiz.model_validate_json(row["data"]).to_public(attempts, row["message_id"])


BUILT_IN_KINDS = ("visual", "quiz")


def _public_artifact(row: sqlite3.Row) -> PublicArtifact | None:
    """A plug-in tool's artifact, as its tool lets the browser see it.

    None if no registered tool makes this kind any more, or if the saved artifact no
    longer fits its tool's schema because the tool has changed since it was made. One
    outdated artifact must not stop the rest of the session from loading.
    """
    kind = tools.by_name(row["kind"])
    if kind is None:
        return None
    try:
        artifact = kind.model.model_validate_json(row["data"])
    except ValidationError as exc:
        logger.warning(
            "Skipping %s artifact %s, saved in an older format: %s",
            row["kind"], row["id"], exc.errors()[0]["msg"],
        )
        return None
    return PublicArtifact(
        kind=kind.name,
        id=row["id"],
        title=artifact.title,
        message_id=row["message_id"],
        data=kind.public(artifact),
    )


def get_session(session_id: str) -> SessionView | None:
    with connect() as db:
        db.execute("BEGIN")  # One snapshot, so a reply can't land between the reads.
        row = _session_row(db, session_id)
        messages = db.execute(
            "SELECT id, role, content, context FROM messages WHERE session_id = ? ORDER BY id",
            (session_id,),
        ).fetchall()
        artifacts = db.execute(
            "SELECT * FROM artifacts WHERE session_id = ? AND message_id IS NOT NULL "
            "ORDER BY position",
            (session_id,),
        ).fetchall()
        feedback = db.execute(
            "SELECT clarity, enjoyment, comment FROM feedback WHERE session_id = ?",
            (session_id,),
        ).fetchone()
        attempts = [
            (artifact["id"], _attempts(db, session_id, artifact["id"]))
            for artifact in artifacts
            if artifact["kind"] == "quiz"
        ]
    if row is None:
        return None
    attempts_by_quiz = dict(attempts)
    plugin_artifacts = [
        _public_artifact(a) for a in artifacts if a["kind"] not in BUILT_IN_KINDS
    ]
    return SessionView(
        id=row["id"],
        status=row["status"],
        error=row["error"],
        mock=bool(row["mock"]),
        filename=row["filename"],
        page_count=row["page_count"],
        background=row["background"],
        guide=Guide.model_validate_json(row["guide"]) if row["guide"] else None,
        messages=[
            Message(
                **{
                    **dict(message),
                    "context": json.loads(message["context"])
                    if message["context"]
                    else None,
                }
            )
            for message in messages
        ],
        chat_status=row["chat_status"],
        chat_error=row["chat_error"],
        visuals=[_visual(a).to_public() for a in artifacts if a["kind"] == "visual"],
        quizzes=[
            _public_quiz(a, attempts_by_quiz[a["id"]])
            for a in artifacts
            if a["kind"] == "quiz"
        ],
        artifacts=[artifact for artifact in plugin_artifacts if artifact],
        feedback=Feedback(**dict(feedback)) if feedback else None,
        preferences=_preferences(row),
    )


def get_paper(session_id: str) -> Paper | None:
    """Look up a paper only through its session, so sessions stay separate."""
    with connect() as db:
        row = db.execute(
            "SELECT p.* FROM papers p JOIN sessions s ON s.paper_id = p.id WHERE s.id = ?",
            (session_id,),
        ).fetchone()
    if row is None:
        return None
    return Paper(**{**dict(row), "passages": json.loads(row["passages"])})


def restart_session(session_id: str, mock: bool) -> bool:
    """Claim a failed session for a retry. Only one caller can win."""
    with connect() as db:
        cursor = db.execute(
            "UPDATE sessions SET status = 'preparing', error = NULL, mock = ? "
            "WHERE id = ? AND status IN ('failed', 'interrupted')",
            (mock, session_id),
        )
    return cursor.rowcount == 1


# Results land only on work still in progress. A process that outlives a restart
# must not overwrite the session's interrupted state or a newer retry.
def save_guide(session_id: str, guide: Guide, preferences: Preferences | None = None) -> None:
    """A session becomes ready with its guide and its tools together."""
    with connect() as db:
        db.execute(
            "UPDATE sessions SET status = 'ready', guide = ?, preferences = ? "
            "WHERE id = ? AND status = 'preparing'",
            (guide.model_dump_json(), preferences and preferences.model_dump_json(), session_id),
        )


# Sessions from before personalizing, or still preparing, show every tool.
ALL_TOOLS = Preferences(tools=list(TOOL_IDS), initial_tools=list(TOOL_IDS))


def _preferences(row: sqlite3.Row) -> Preferences:
    return Preferences.model_validate_json(row["preferences"]) if row["preferences"] else ALL_TOOLS


def _ordered(enabled: list[str], first_choice: list[str]) -> list[str]:
    """The first choice's order (best fit first), then any others in tab order."""
    rank: dict[str, int] = {}
    for tool in [*first_choice, *TOOL_IDS]:
        rank.setdefault(tool, len(rank))
    return sorted(set(enabled), key=rank.__getitem__)


def _change_preferences(session_id: str, change) -> Preferences | None:
    """Read, change and save under one write lock, so concurrent changes don't clash."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT preferences FROM sessions WHERE id = ?", (session_id,)).fetchone()
        if row is None:
            return None
        current = _preferences(row)
        updated = change(current)
        if updated != current:
            db.execute(
                "UPDATE sessions SET preferences = ? WHERE id = ?",
                (updated.model_dump_json(), session_id),
            )
        return updated


def update_preferences(session_id: str, update: PreferencesUpdate) -> Preferences | None:
    """The learner changes their tools or color. Their artifacts are kept either way."""

    def change(current: Preferences) -> Preferences:
        tools = current.tools if update.tools is None else _ordered(update.tools, current.initial_tools)
        theme = update.theme or current.theme
        if tools == current.tools and theme == current.theme:
            return current
        return current.model_copy(update={"tools": tools, "theme": theme, "changes": current.changes + 1})

    return _change_preferences(session_id, change)


def fail_session(session_id: str, error: str) -> None:
    with connect() as db:
        db.execute(
            "UPDATE sessions SET status = 'failed', error = ? "
            "WHERE id = ? AND status = 'preparing'",
            (error, session_id),
        )


def resolve_message_context(
    db: sqlite3.Connection, session_id: str, context: MessageContextRef
) -> MessageContext:
    """Resolve this session's public content within the send transaction."""
    label = None
    if context.kind == "argument":
        session = _session_row(db, session_id)
        if session and session["guide"]:
            guide = Guide.model_validate_json(session["guide"])
            node = next(
                (node for node in guide.argument_nodes if node.id == context.id), None
            )
            if node:
                label = node.label
    else:
        artifact = _artifact_row(db, session_id, context.id)
        if artifact and artifact["kind"] == context.kind:
            label = json.loads(artifact["data"])["title"]
    if label is None:
        raise ContextNotFound(
            "The selected content is not available in this session. "
            "Choose it again or clear the selection."
        )
    return MessageContext(kind=context.kind, id=context.id, label=label)


def add_user_message(
    session_id: str,
    request_id: str,
    content: str,
    context: MessageContextRef | None = None,
) -> Literal["added", "duplicate", "busy"]:
    """Record a message and claim the teacher, as one step."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")  # Serializes concurrent sends for this check.
        seen = db.execute(
            "SELECT 1 FROM messages WHERE session_id = ? AND request_id = ?",
            (session_id, request_id),
        ).fetchone()
        if seen:
            return "duplicate"
        selected = (
            resolve_message_context(db, session_id, context) if context else None
        )
        claimed = db.execute(
            "UPDATE sessions SET chat_status = 'thinking', chat_error = NULL "
            "WHERE id = ? AND status = 'ready' AND chat_status != 'thinking'",
            (session_id,),
        )
        if claimed.rowcount == 0:
            return "busy"
        db.execute(
            "INSERT INTO messages (session_id, request_id, role, content, context) "
            "VALUES (?, ?, 'user', ?, ?)",
            (session_id, request_id, content, selected.model_dump_json() if selected else None),
        )
    return "added"


def restart_chat(session_id: str) -> bool:
    """Claim a failed turn for a retry. Only one caller can win."""
    with connect() as db:
        cursor = db.execute(
            "UPDATE sessions SET chat_status = 'thinking', chat_error = NULL "
            "WHERE id = ? AND chat_status IN ('failed', 'interrupted')",
            (session_id,),
        )
    return cursor.rowcount == 1


def last_user_message(session_id: str) -> str:
    with connect() as db:
        row = db.execute(
            "SELECT content FROM messages WHERE session_id = ? AND role = 'user' "
            "ORDER BY id DESC LIMIT 1",
            (session_id,),
        ).fetchone()
    return row["content"]


def get_checkpoint_id(session_id: str) -> str | None:
    with connect() as db:
        row = db.execute(
            "SELECT checkpoint_id FROM sessions WHERE id = ?", (session_id,)
        ).fetchone()
    return row["checkpoint_id"]


def save_reply(session_id: str, content: str, checkpoint_id: str | None) -> None:
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        claimed = db.execute(
            "UPDATE sessions SET chat_status = 'idle', checkpoint_id = ? "
            "WHERE id = ? AND chat_status = 'thinking'",
            (checkpoint_id, session_id),
        )
        if claimed.rowcount == 1:
            message = db.execute(
                "INSERT INTO messages (session_id, role, content) "
                "VALUES (?, 'teacher', ?)",
                (session_id, content),
            )
            db.execute(
                "UPDATE artifacts SET message_id = ? "
                "WHERE session_id = ? AND message_id IS NULL",
                (message.lastrowid, session_id),
            )


def fail_chat(session_id: str, error: str) -> None:
    with connect() as db:
        db.execute(
            "UPDATE sessions SET chat_status = 'failed', chat_error = ? "
            "WHERE id = ? AND chat_status = 'thinking'",
            (error, session_id),
        )


def save_artifact(session_id: str, artifact: BaseModel) -> None:
    """Save a visual, a quiz, or a plug-in tool's artifact (see app/tools)."""
    if isinstance(artifact, Visual):
        kind = "visual"
    elif isinstance(artifact, Quiz):
        kind = "quiz"
    elif plugin := tools.for_artifact(artifact):
        kind = plugin.name
    else:
        raise TypeError(f"No registered tool makes {type(artifact).__name__} artifacts.")
    with connect() as db:
        db.execute(
            "INSERT INTO artifacts (id, session_id, kind, data) VALUES (?, ?, ?, ?)",
            (artifact.id, session_id, kind, artifact.model_dump_json()),
        )


def clear_unattached_artifacts(session_id: str) -> None:
    """Drop artifacts left by a failed turn, so a retry doesn't double them."""
    with connect() as db:
        dropped = [
            row["id"]
            for row in db.execute(
                "SELECT id FROM artifacts WHERE session_id = ? AND message_id IS NULL",
                (session_id,),
            )
        ]
        db.execute(
            "DELETE FROM artifacts WHERE session_id = ? AND message_id IS NULL",
            (session_id,),
        )
    for artifact_id in dropped:
        if path := artifact_file(session_id, artifact_id):
            path.unlink(missing_ok=True)


# Binary files that belong to an artifact, such as a big picture's painting. They're
# kept out of the artifact's JSON, which the browser polls every second.
SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
FILE_TYPES = {"webp": "image/webp", "png": "image/png", "jpg": "image/jpeg"}


def _artifact_dir(session_id: str) -> Path:
    if not SAFE_ID.match(session_id):
        raise ValueError("Unsafe session ID.")
    return data_dir() / "artifacts" / session_id


def save_artifact_file(session_id: str, artifact_id: str, data: bytes, extension: str) -> None:
    """Store an artifact's one file. Save the file before the artifact itself."""
    if not SAFE_ID.match(artifact_id) or extension not in FILE_TYPES:
        raise ValueError("Unsafe artifact file name.")
    directory = _artifact_dir(session_id)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{artifact_id}.{extension}").write_bytes(data)


def artifact_file(session_id: str, artifact_id: str) -> Path | None:
    """An artifact's file, or None. Never a client-chosen path."""
    if not SAFE_ID.match(session_id) or not SAFE_ID.match(artifact_id):
        return None
    for extension in FILE_TYPES:
        path = _artifact_dir(session_id) / f"{artifact_id}.{extension}"
        if path.is_file():
            return path
    return None


def _artifact_row(
    db: sqlite3.Connection, session_id: str, artifact_id: str
) -> sqlite3.Row | None:
    return db.execute(
        "SELECT * FROM artifacts WHERE id = ? AND session_id = ? "
        "AND message_id IS NOT NULL",
        (artifact_id, session_id),
    ).fetchone()


def get_public_artifact(
    session_id: str, artifact_id: str
) -> PublicVisual | PublicQuiz | PublicArtifact | None:
    with connect() as db:
        row = _artifact_row(db, session_id, artifact_id)
        if row is None:
            return None
        if row["kind"] not in BUILT_IN_KINDS:
            return _public_artifact(row)
        if row["kind"] == "visual":
            return _visual(row).to_public()
        return _public_quiz(row, _attempts(db, session_id, artifact_id))


def get_visual(session_id: str, visual_id: str) -> Visual | None:
    """The visual with its code."""
    with connect() as db:
        row = _artifact_row(db, session_id, visual_id)
    if row is None or row["kind"] != "visual":
        return None
    return _visual(row)


def get_quiz(session_id: str, quiz_id: str) -> Quiz | None:
    """The quiz with its answers, for grading only."""
    with connect() as db:
        row = _artifact_row(db, session_id, quiz_id)
    if row is None or row["kind"] != "quiz":
        return None
    return Quiz.model_validate_json(row["data"])


def record_answer(
    session_id: str, quiz_id: str, question: QuizQuestion, selected: int, request_id: str
) -> bool:
    """Grade and store an answer. False means the question is already finished."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        seen = db.execute(
            "SELECT 1 FROM quiz_attempts WHERE session_id = ? AND request_id = ?",
            (session_id, request_id),
        ).fetchone()
        if seen:
            return True
        tries = _attempts(db, session_id, quiz_id).get(question.id, [])
        if len(tries) >= MAX_QUIZ_ATTEMPTS or any(attempt.correct for attempt in tries):
            return False
        db.execute(
            "INSERT INTO quiz_attempts "
            "(session_id, quiz_id, question_id, selected, correct, request_id) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                session_id,
                quiz_id,
                question.id,
                selected,
                selected == question.correct_option,
                request_id,
            ),
        )
    return True


def save_feedback(session_id: str, feedback: Feedback) -> None:
    """Keep one response per session. Sending again replaces it."""
    with connect() as db:
        db.execute(
            "INSERT INTO feedback (session_id, clarity, enjoyment, comment) "
            "VALUES (?, ?, ?, ?) ON CONFLICT (session_id) DO UPDATE SET "
            "clarity = excluded.clarity, enjoyment = excluded.enjoyment, "
            "comment = excluded.comment",
            (session_id, feedback.clarity, feedback.enjoyment, feedback.comment),
        )


def add_generation(
    session_id: str,
    kind: str,
    model: str,
    seconds: float,
    succeeded: bool,
    input_tokens: int | None,
    output_tokens: int | None,
) -> None:
    with connect() as db:
        db.execute(
            "INSERT INTO generations (session_id, kind, model, seconds, succeeded, "
            "input_tokens, output_tokens) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (session_id, kind, model, seconds, succeeded, input_tokens, output_tokens),
        )


def _export_attempts(db: sqlite3.Connection, session_id: str) -> list[dict]:
    quizzes = {}
    for row in db.execute(
        "SELECT id, data FROM artifacts WHERE session_id = ? AND kind = 'quiz'",
        (session_id,),
    ):
        quizzes[row["id"]] = Quiz.model_validate_json(row["data"])

    attempts = []
    counts: dict[tuple[str, str], int] = {}
    for row in db.execute(
        "SELECT quiz_id, question_id, selected, correct FROM quiz_attempts "
        "WHERE session_id = ? ORDER BY id",
        (session_id,),
    ):
        quiz = quizzes[row["quiz_id"]]
        question = next(q for q in quiz.questions if q.id == row["question_id"])
        key = (row["quiz_id"], row["question_id"])
        counts[key] = counts.get(key, 0) + 1
        attempts.append(
            {
                "quiz_id": row["quiz_id"],
                "quiz_title": quiz.title,
                "question_id": row["question_id"],
                "question": question.prompt,
                "attempt": counts[key],
                "selected": question.options[row["selected"]],
                "correct": bool(row["correct"]),
            }
        )
    return attempts


def _export_tools(row: sqlite3.Row) -> dict | None:
    """Which tools were picked, which the learner ended with, and how often they changed."""
    if not row["preferences"]:
        return None
    preferences = Preferences.model_validate_json(row["preferences"])
    return {
        "initial": preferences.initial_tools,
        "final": preferences.tools,
        "theme": preferences.theme,
        "changes": preferences.changes,
    }


def export_sessions() -> list[dict]:
    """Pilot data for every session. Excludes conversations, backgrounds, and PDFs."""
    with connect() as db:
        rows = db.execute(
            "SELECT s.id, s.status, s.mock, s.guide, s.preferences, p.page_count FROM sessions s "
            "JOIN papers p ON p.id = s.paper_id ORDER BY s.rowid"
        ).fetchall()
        sessions = []
        for row in rows:
            session_id = row["id"]
            guide = json.loads(row["guide"]) if row["guide"] else None
            feedback = db.execute(
                "SELECT clarity, enjoyment, comment FROM feedback WHERE session_id = ?",
                (session_id,),
            ).fetchone()
            learner_messages = db.execute(
                "SELECT COUNT(*) FROM messages WHERE session_id = ? AND role = 'user'",
                (session_id,),
            ).fetchone()[0]
            generations = db.execute(
                "SELECT kind, model, seconds, succeeded, input_tokens, output_tokens "
                "FROM generations WHERE session_id = ? ORDER BY id",
                (session_id,),
            ).fetchall()
            sessions.append(
                {
                    "session_id": session_id,
                    "paper_title": guide["paper_title"] if guide else None,
                    "page_count": row["page_count"],
                    "status": row["status"],
                    "mock": bool(row["mock"]),
                    "learner_messages": learner_messages,
                    "quiz_attempts": _export_attempts(db, session_id),
                    "feedback": dict(feedback) if feedback else None,
                    "tools": _export_tools(row),
                    "generations": [
                        {**dict(g), "succeeded": bool(g["succeeded"])}
                        for g in generations
                    ],
                }
            )
    return sessions
