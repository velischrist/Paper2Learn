import json
from typing import Any

import pytest
from langchain.tools import ToolRuntime, tool
from langchain_core.messages import AIMessage
from pydantic import BaseModel, ValidationError

from app import storage, teacher, tools
from app.tools import equation
from app.tools.base import ToolKind
from tests.conftest import make_pdf, named_tool_call, valid_guide_payload


def equation_payload(**changes) -> dict:
    return {
        "title": "The score",
        "caption": "Rare words count for more.",
        "latex": r"\htmlData{part=score}{s} = \htmlData{part=idf}{\log \frac{N}{n}} \cdot \htmlData{part=tf}{f}",
        "parts": [
            {"id": "score", "name": "Score", "meaning": "How well a document matches."},
            {"id": "idf", "name": "Rarity", "meaning": "How rare the word is.", "effect": "Rarer, higher."},
            {"id": "tf", "name": "Count", "meaning": "How often the word appears."},
        ],
        "source_ids": ["p1-1"],
        **changes,
    }


@pytest.fixture
def session_id(client, fake_model):
    fake_model[0].append(valid_guide_payload())
    pdf = make_pdf(["Sparse attention reduces memory use on long documents everywhere."])
    created = client.post("/sessions", files={"file": ("paper.pdf", pdf, "application/pdf")})
    return created.json()["id"]


def send(client, session_id, content="Break down an equation", request_id="r1", context=None):
    return client.post(
        f"/sessions/{session_id}/messages",
        json={"content": content, "request_id": request_id, "context": context},
    )


def view(client, session_id):
    return client.get(f"/sessions/{session_id}").json()


def make_equation(client, session_id, fake_model, teacher_model, *payloads) -> dict:
    fake_model[0].extend(payloads or [equation_payload()])
    teacher_model.script += [
        named_tool_call("create_equation_explainer", {"equation": "the score, page 1"}),
        AIMessage("Hover over each part."),
    ]
    send(client, session_id)
    return view(client, session_id)


def selected_payload(message):
    return json.loads(message.split("<selected_content>\n", 1)[1].split("\n</selected_content>", 1)[0])


def test_tool_saves_a_breakdown_for_the_learning_panel(client, session_id, fake_model, teacher_model):
    session = make_equation(client, session_id, fake_model, teacher_model)

    [artifact] = session["artifacts"]
    assert artifact["kind"] == "equation"
    assert artifact["title"] == "The score"
    assert artifact["message_id"] == session["messages"][-1]["id"]
    assert [part["id"] for part in artifact["data"]["parts"]] == ["score", "idf", "tf"]
    assert artifact["data"]["source_ids"] == ["p1-1"]

    request = fake_model[1][-1][1].content
    assert "Which equation, and what to focus on: the score, page 1" in request
    assert "Reader's background:" in request
    receipt = teacher_model.seen[-1][-1].content
    assert "Its parts: Score, Rarity, Count." in receipt
    assert "htmlData" not in receipt


def test_teacher_is_told_when_to_use_it(client, session_id, fake_model, teacher_model):
    make_equation(client, session_id, fake_model, teacher_model)
    system = teacher_model.seen[-1][0].content
    assert "Your other tools:" in system
    assert "create_equation_explainer" in system


def test_breakdown_is_served_on_its_own(client, session_id, fake_model, teacher_model):
    artifact = make_equation(client, session_id, fake_model, teacher_model)["artifacts"][0]
    response = client.get(f"/sessions/{session_id}/artifacts/{artifact['id']}")
    assert response.status_code == 200
    assert response.json() == artifact


def test_unmarked_part_gets_one_repair(client, session_id, fake_model, teacher_model):
    bad = equation_payload()
    bad["parts"].append({"id": "extra", "name": "Extra", "meaning": "Not in the equation."})
    session = make_equation(client, session_id, fake_model, teacher_model, bad, equation_payload())

    assert len(session["artifacts"]) == 1
    assert "extra" in fake_model[1][-1][-1].content


def test_uncited_breakdown_gets_one_repair(client, session_id, fake_model, teacher_model):
    uncited = equation_payload(source_ids=["p99-9"])
    session = make_equation(client, session_id, fake_model, teacher_model, uncited, equation_payload())

    assert session["artifacts"][0]["data"]["source_ids"] == ["p1-1"]
    assert "source_ids" in fake_model[1][-1][-1].content


def test_failed_breakdown_keeps_the_chat_working(client, session_id, fake_model, teacher_model):
    bad = equation_payload(latex="no markers")
    session = make_equation(client, session_id, fake_model, teacher_model, bad, bad)

    assert session["artifacts"] == []
    assert session["chat_status"] == "idle"
    assert "could not be created" in teacher_model.seen[-1][-1].content


def test_selected_breakdown_reaches_the_teacher(client, session_id, fake_model, teacher_model):
    artifact = make_equation(client, session_id, fake_model, teacher_model)["artifacts"][0]
    teacher_model.script.append(AIMessage("The log shrinks common words."))

    context = {"kind": "equation", "id": artifact["id"]}
    assert send(client, session_id, "Why the log?", "r2", context).status_code == 202

    sent = view(client, session_id)["messages"][-2]
    assert sent["context"] == {**context, "label": "The score"}
    selected = selected_payload(teacher_model.seen[-1][-1].content)
    assert selected["caption"] == "Rare words count for more."
    assert selected["parts"][1] == {"name": "Rarity", "meaning": "How rare the word is."}
    assert "htmlData" not in selected["equation"]


def test_mock_mode_makes_a_labelled_breakdown(client, session_id, monkeypatch):
    monkeypatch.setenv("PAPER2LEARN_MOCK_LLM", "true")
    send(client, session_id, "Break down an equation")

    [artifact] = view(client, session_id)["artifacts"]
    assert artifact["title"].startswith("[MOCK]")


@pytest.mark.parametrize(
    "change",
    [
        lambda e: e["parts"].append(dict(e["parts"][0])),
        lambda e: e["parts"][0].update(id="Score"),
        lambda e: e.update(latex=e["latex"] + r" \htmlData{part=tf}{g}"),
        lambda e: e.update(latex="$" + e["latex"] + "$"),
        lambda e: e.update(latex=e["latex"] + r" \href{https://example.com}{x}"),
        lambda e: e.update(latex=e["latex"] + "{"),
        lambda e: e.update(parts=e["parts"][:1]),
    ],
    ids=["repeated-id", "bad-id", "marked-twice", "dollars", "link", "braces", "one-part"],
)
def test_malformed_breakdowns_are_rejected(change):
    payload = equation_payload()
    change(payload)
    with pytest.raises(ValidationError):
        equation.EquationDraft.model_validate(payload)


# A made-up second tool, to show that a plug-in needs no changes to shared code.


class Note(BaseModel):
    id: str
    title: str
    text: str
    secret: str
    message_id: int | None = None


@tool
def create_note(runtime: ToolRuntime[Any], topic: str) -> str:
    """Write a note."""
    storage.save_artifact(
        runtime.context.session.id,
        Note(id="note-1", title=f"Note on {topic}", text="Visible", secret="HIDDEN"),
    )
    return "Saved note-1."


NOTE = ToolKind(
    name="note",
    model=Note,
    tool=create_note,
    teacher_rule="For a note, call `create_note`.",
    mock=lambda session_id: Note(id="note-mock", title="[MOCK] Note", text="", secret="HIDDEN"),
    mock_word="jot",
    public=lambda note: {"text": note.text},
    describe=lambda data: {"text": data["text"]},
)


def test_a_new_plug_in_works_without_shared_changes(
    client, session_id, teacher_model, monkeypatch
):
    monkeypatch.setattr(tools, "KINDS", [*tools.KINDS, NOTE])
    teacher_model.script += [
        named_tool_call("create_note", {"topic": "memory"}),
        AIMessage("Here is your note."),
        AIMessage("It says Visible."),
    ]
    send(client, session_id, "Make a note")

    assert "For a note, call `create_note`." in teacher_model.seen[0][0].content
    [note] = view(client, session_id)["artifacts"]
    assert note == {
        "kind": "note", "id": "note-1", "title": "Note on memory",
        "message_id": note["message_id"], "data": {"text": "Visible"},
    }
    assert "HIDDEN" not in client.get(f"/sessions/{session_id}").text
    assert "HIDDEN" not in client.get(f"/sessions/{session_id}/artifacts/note-1").text

    send(client, session_id, "What does it say?", "r2", {"kind": "note", "id": "note-1"})
    assert selected_payload(teacher_model.seen[-1][-1].content)["text"] == "Visible"


def test_unknown_kinds_are_still_refused(client, session_id):
    response = send(client, session_id, context={"kind": "note", "id": "note-1"})
    assert response.status_code == 422
