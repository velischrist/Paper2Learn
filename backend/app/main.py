"""HTTP routes and app lifecycle."""

import logging
from contextlib import asynccontextmanager

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile

from . import generation, ingestion, models, storage
from .schemas import Passage, SessionView

logger = logging.getLogger(__name__)
MAX_BACKGROUND_CHARS = 1000


@asynccontextmanager
async def lifespan(_: FastAPI):
    storage.init()
    yield


app = FastAPI(title="Paper2Learn", lifespan=lifespan)


def prepare_guide(session_id: str) -> None:
    """Background task. Every outcome leaves the session ready or failed."""
    try:
        session = storage.get_session(session_id)
        paper = storage.get_paper(session_id)
        guide = generation.generate_guide(paper, session.background, session.mock)
        storage.save_guide(session_id, guide)
    except Exception as exc:
        logger.exception("Guide generation failed for session %s", session_id)
        storage.fail_session(session_id, generation.describe_failure(exc))


def require_session(session_id: str) -> SessionView:
    session = storage.get_session(session_id)
    if session is None:
        raise HTTPException(404, "Session not found.")
    return session


def require_model_config() -> None:
    if error := models.config_error():
        raise HTTPException(503, error)


# Plain `def` routes run in a worker thread, so PDF parsing does not block the server.
@app.post("/sessions", status_code=201)
def create_session(
    tasks: BackgroundTasks,
    file: UploadFile = File(...),
    background: str = Form("", max_length=MAX_BACKGROUND_CHARS),
) -> SessionView:
    require_model_config()
    data = file.file.read(ingestion.MAX_BYTES + 1)
    try:
        page_count, passages = ingestion.extract_passages(data)
    except ingestion.PaperRejected as exc:
        raise HTTPException(422, str(exc)) from exc

    session_id = storage.create_session(
        file.filename or "paper.pdf",
        data,
        page_count,
        passages,
        background,
        models.mock_enabled(),
    )
    tasks.add_task(prepare_guide, session_id)
    return require_session(session_id)


@app.get("/sessions/{session_id}")
def get_session(session_id: str) -> SessionView:
    return require_session(session_id)


@app.post("/sessions/{session_id}/retry", status_code=202)
def retry_session(session_id: str, tasks: BackgroundTasks) -> SessionView:
    require_session(session_id)
    require_model_config()
    if not storage.restart_session(session_id, models.mock_enabled()):
        raise HTTPException(409, "This session is not waiting for a retry.")
    tasks.add_task(prepare_guide, session_id)
    return require_session(session_id)


@app.get("/sessions/{session_id}/sources/{passage_id}")
def get_source(session_id: str, passage_id: str) -> Passage:
    paper = storage.get_paper(session_id)
    if paper is None:
        raise HTTPException(404, "Session not found.")
    for passage in paper.passages:
        if passage.id == passage_id:
            return passage
    raise HTTPException(404, "This passage is not part of the session's paper.")
