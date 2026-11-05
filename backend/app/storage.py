"""SQLite records and local PDF files."""

import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from .models import BACKEND_DIR
from .schemas import Guide, Paper, Passage, SessionView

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
"""


def data_dir() -> Path:
    return Path(os.getenv("PAPER2LEARN_DATA_DIR") or BACKEND_DIR / "data")


@contextmanager
def connect():
    connection = sqlite3.connect(data_dir() / "paper2learn.sqlite3")
    connection.row_factory = sqlite3.Row
    try:
        with connection:  # Commits on success, rolls back on error.
            yield connection
    finally:
        connection.close()


def init() -> None:
    """Create storage. Work from a previous process cannot still be running."""
    (data_dir() / "uploads").mkdir(parents=True, exist_ok=True)
    with connect() as db:
        db.executescript(SCHEMA)
        db.execute(
            "UPDATE sessions SET status = 'interrupted', "
            "error = 'The server restarted before this guide finished.' "
            "WHERE status = 'preparing'"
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


def get_session(session_id: str) -> SessionView | None:
    with connect() as db:
        row = _session_row(db, session_id)
    if row is None:
        return None
    return SessionView(
        id=row["id"],
        status=row["status"],
        error=row["error"],
        mock=bool(row["mock"]),
        filename=row["filename"],
        page_count=row["page_count"],
        background=row["background"],
        guide=Guide.model_validate_json(row["guide"]) if row["guide"] else None,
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
def save_guide(session_id: str, guide: Guide) -> None:
    with connect() as db:
        db.execute(
            "UPDATE sessions SET status = 'ready', guide = ? "
            "WHERE id = ? AND status = 'preparing'",
            (guide.model_dump_json(), session_id),
        )


def fail_session(session_id: str, error: str) -> None:
    with connect() as db:
        db.execute(
            "UPDATE sessions SET status = 'failed', error = ? "
            "WHERE id = ? AND status = 'preparing'",
            (error, session_id),
        )
