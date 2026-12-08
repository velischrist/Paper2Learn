"""HTTP routes and app lifecycle."""

import logging
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeout
from contextlib import asynccontextmanager

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse

from . import budget, generation, ingestion, metrics, models, personalize, storage, study_access, teacher, visuals
from .schemas import (
    Feedback,
    MessageRequest,
    Paper,
    Passage,
    Preferences,
    PreferencesUpdate,
    PublicArtifact,
    PublicQuiz,
    PublicVisual,
    QuizAnswerRequest,
    SessionView,
)

logger = logging.getLogger(__name__)
MAX_BACKGROUND_CHARS = 1000


@asynccontextmanager
async def lifespan(_: FastAPI):
    storage.init()
    yield


app = FastAPI(title="Paper2Learn", lifespan=lifespan)
study_access.install_guard(app, "paper2learn", "/sessions")


@app.get("/budget")
def get_budget(session_id: str | None = None) -> dict:
    """Local accounting only. Reading this never calls a model or OpenRouter."""
    if session_id is not None:
        require_session(session_id)
    try:
        return {**budget.status(session_id), "mock": models.mock_enabled()}
    except budget.BudgetError as exc:
        raise HTTPException(503, str(exc)) from exc


# Personalizing runs beside the guide. If it is still going when the guide is done,
# it gets this much longer before the session opens with the default tools.
PERSONALIZE_GRACE_SECONDS = 20


def choose_preferences(session_id: str, background: str, paper: Paper, mock: bool) -> Preferences:
    """The learner's tools and color. Never raises: any failure uses the default rules."""
    if mock or not background.strip():
        return personalize.fallback(background)
    try:
        # A worker thread starts without this context, so it records its own spending.
        with metrics.record(session_id, "personalize"):
            return personalize.personalize(background, paper)
    except Exception as exc:
        logger.warning("Personalizing fell back to the default rules for %s: %r", session_id, exc)
        return personalize.fallback(background)


def prepare_guide(session_id: str) -> None:
    """Background task. Every outcome leaves the session ready or failed."""
    workers = ThreadPoolExecutor(max_workers=1, thread_name_prefix="personalize")
    try:
        session = storage.get_session(session_id)
        paper = storage.get_paper(session_id)
        chosen = workers.submit(choose_preferences, session_id, session.background, paper, session.mock)
        with metrics.record(session_id, "guide", session.mock):
            guide = generation.generate_guide(paper, session.background, session.mock)
        try:
            preferences = chosen.result(timeout=PERSONALIZE_GRACE_SECONDS)
        except FuturesTimeout:
            logger.warning("Personalizing took too long for %s; using the default tools.", session_id)
            preferences = personalize.fallback(session.background)
        storage.save_guide(session_id, guide, preferences)
    except Exception as exc:
        logger.exception("Guide generation failed for session %s", session_id)
        storage.fail_session(session_id, generation.describe_failure(exc))
    finally:
        workers.shutdown(wait=False)  # A slow call finishes in the background, unused.


def answer_message(session_id: str) -> None:
    """Background task. Every outcome leaves the chat idle or failed."""
    try:
        session = storage.get_session(session_id)
        mock = session.mock or models.mock_enabled()
        with metrics.record(session_id, "teacher_turn", mock):
            reply, checkpoint_id = teacher.run_turn(
                session,
                storage.get_paper(session_id),
                storage.last_user_message(session_id),
                storage.get_checkpoint_id(session_id),
            )
        storage.save_reply(session_id, reply, checkpoint_id)
    except Exception as exc:
        logger.exception("Teacher failed for session %s", session_id)
        storage.fail_chat(session_id, generation.describe_failure(exc))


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


@app.post("/sessions/{session_id}/messages", status_code=202)
def send_message(
    session_id: str, request: MessageRequest, tasks: BackgroundTasks
) -> SessionView:
    session = require_session(session_id)
    content = request.content.strip()
    if not content:
        raise HTTPException(422, "Write a message first.")
    if session.status != "ready":
        raise HTTPException(409, "The guide isn't ready yet.")
    require_model_config()

    try:
        outcome = storage.add_user_message(
            session_id, request.request_id, content, request.context
        )
    except storage.ContextNotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    if outcome == "busy":
        raise HTTPException(409, "The teacher is still answering.")
    if outcome == "added":
        tasks.add_task(answer_message, session_id)
    return require_session(session_id)


@app.post("/sessions/{session_id}/messages/retry", status_code=202)
def retry_message(session_id: str, tasks: BackgroundTasks) -> SessionView:
    require_session(session_id)
    require_model_config()
    if not storage.restart_chat(session_id):
        raise HTTPException(409, "There is no failed message to retry.")
    tasks.add_task(answer_message, session_id)
    return require_session(session_id)


@app.get("/sessions/{session_id}/artifacts/{artifact_id}")
def get_artifact(
    session_id: str, artifact_id: str
) -> PublicVisual | PublicQuiz | PublicArtifact:
    artifact = storage.get_public_artifact(session_id, artifact_id)
    if artifact is None:
        raise HTTPException(404, "Visual or quiz not found.")
    return artifact


@app.get("/sessions/{session_id}/artifacts/{artifact_id}/file")
def get_artifact_file(session_id: str, artifact_id: str) -> FileResponse:
    """An artifact's file, such as a big picture's painting. Only for a finished turn."""
    path = None
    if storage.get_public_artifact(session_id, artifact_id) is not None:
        path = storage.artifact_file(session_id, artifact_id)
    if path is None:
        raise HTTPException(404, "File not found.")
    return FileResponse(
        path,
        media_type=storage.FILE_TYPES[path.suffix[1:]],
        # The file never changes once saved.
        headers={"Cache-Control": "private, max-age=31536000, immutable"},
    )


@app.get("/sessions/{session_id}/visuals/{visual_id}/frame")
def get_visual_frame(session_id: str, visual_id: str) -> HTMLResponse:
    """The generated page. Its headers sandbox it even if opened directly."""
    visual = storage.get_visual(session_id, visual_id)
    if visual is None:
        raise HTTPException(404, "Visual not found.")
    return HTMLResponse(
        visuals.build_document(visual.html),
        headers={"Content-Security-Policy": visuals.CONTENT_SECURITY_POLICY},
    )


@app.get("/sessions/{session_id}/paper")
def get_paper_file(session_id: str) -> FileResponse:
    paper = storage.get_paper(session_id)
    if paper is None:
        raise HTTPException(404, "Session not found.")
    return FileResponse(
        paper.file_path,
        media_type="application/pdf",
        filename=paper.filename,
        content_disposition_type="inline",
    )


@app.post("/sessions/{session_id}/quizzes/{quiz_id}/answers")
def answer_quiz(session_id: str, quiz_id: str, answer: QuizAnswerRequest) -> PublicQuiz:
    quiz = storage.get_quiz(session_id, quiz_id)
    if quiz is None:
        raise HTTPException(404, "Quiz not found.")
    question = next((q for q in quiz.questions if q.id == answer.question_id), None)
    if question is None:
        raise HTTPException(404, "Question not found.")
    if answer.selected >= len(question.options):
        raise HTTPException(422, "That option doesn't exist.")

    recorded = storage.record_answer(
        session_id, quiz_id, question, answer.selected, answer.request_id
    )
    if not recorded:
        raise HTTPException(409, "This question is already finished.")
    return storage.get_public_artifact(session_id, quiz_id)


@app.post("/sessions/{session_id}/feedback")
def save_feedback(session_id: str, feedback: Feedback) -> SessionView:
    require_session(session_id)
    storage.save_feedback(session_id, feedback)
    return require_session(session_id)


@app.put("/sessions/{session_id}/preferences")
def update_preferences(session_id: str, update: PreferencesUpdate) -> SessionView:
    """Show or hide tools, or change the color. Hidden tools keep their artifacts."""
    if require_session(session_id).status != "ready":
        raise HTTPException(409, "Wait for the guide before changing tools.")
    storage.update_preferences(session_id, update)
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
