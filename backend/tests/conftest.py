import io

import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from app import main, models, visuals


def make_pdf(pages: list[str]) -> bytes:
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)
    for text in pages:
        y = 720
        for line in text.split("\n"):
            pdf.drawString(72, y, line)
            y -= 14
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()


SENTENCE = "Sparse attention reduces memory use on long documents in every test we ran."


@pytest.fixture(autouse=True)
def skip_browser_check(monkeypatch, request):
    """Tests use fake visuals. test_visual_check.py runs the real browser check."""
    if "test_visual_check" not in request.node.nodeid:
        monkeypatch.setattr(visuals, "check_render", lambda html: None)


@pytest.fixture
def paper_pdf() -> bytes:
    return make_pdf([f"{SENTENCE}\nPage {n} has more evidence." for n in range(1, 4)])


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER2LEARN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PAPER2LEARN_MOCK_LLM", "false")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("OPENROUTER_MODEL", "test/model")
    with TestClient(main.app) as test_client:
        yield test_client


@pytest.fixture
def fake_model(monkeypatch):
    """Replace the model with queued responses. Exceptions in the queue are raised."""
    responses: list = []
    calls: list = []

    def structured_call(schema, messages, model_name=None):
        calls.append(messages)
        response = responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    monkeypatch.setattr(models, "structured_call", structured_call)
    return responses, calls


class ScriptedChatModel(BaseChatModel):
    """Plays back queued AIMessages and records what it was sent."""

    script: list = []
    seen: list = []

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        self.seen.append(list(messages))
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        return ChatResult(generations=[ChatGeneration(message=step)])


@pytest.fixture
def teacher_model(monkeypatch):
    model = ScriptedChatModel(script=[], seen=[])
    monkeypatch.setattr(models, "get_chat_model", lambda: model)
    return model


def tool_call(query: str = "", passage_ids: list | None = None) -> AIMessage:
    return named_tool_call(
        "read_paper_sections", {"query": query, "passage_ids": passage_ids}
    )


def named_tool_call(name: str, args: dict) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": "call_1"}])


def valid_guide_payload(source_id: str = "p1-1") -> dict:
    return {
        "paper_title": "A Paper",
        "summary": [{"text": f"Point {i}", "source_ids": [source_id]} for i in range(3)],
        "glossary": [
            {"term": f"Term {i}", "definition": "D", "origin": "background"} for i in range(5)
        ],
        "argument_nodes": [
            {"id": f"n{i}", "label": f"Step {i}", "detail": "D", "source_ids": [source_id]}
            for i in range(4)
        ],
        "argument_edges": [
            {"source": f"n{i}", "target": f"n{i + 1}", "label": "leads to"} for i in range(3)
        ],
        "learning_objectives": ["One", "Two"],
        "limitations": [{"text": "Small study", "source_ids": [source_id]}],
    }
