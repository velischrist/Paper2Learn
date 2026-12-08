import json

import pytest
from langchain_core.messages import AIMessage
from pydantic import ValidationError

from app.tools import primer
from tests.conftest import make_pdf, named_tool_call, valid_guide_payload

BODY = ("Self-supervised learning makes its own labels from the data itself. "
        "Instead of a person marking each example, the model is asked to solve a puzzle "
        "built from the input, such as matching two views of one thing. ") * 2


def primer_payload(**changes) -> dict:
    return {
        "title": "Barlow Twins in five minutes",
        "concept": "Barlow Twins",
        "why_you_need_it": {"text": "The paper trains its encoder with Barlow Twins.", "source_ids": ["p1-1"]},
        "sections": [
            {"heading": "The problem", "body": BODY},
            {"heading": "How it works", "body": BODY + "The loss compares $C_{ii}$ with 1."},
        ],
        "example_title": "Two views of one pixel",
        "example_steps": ["Draw two random sets of dates.", "Encode each set.", "Compare the embeddings."],
        "takeaways": ["Two views should agree.", "Different features should not repeat.", "No labels are needed."],
        "in_this_paper": [{"text": "TESSERA uses two samples of one pixel as its two views.", "source_ids": ["p1-1"]}],
        "check": [
            {"question": "Why two views?", "answer": "Agreement is the training signal."},
            {"question": "What stops collapse?", "answer": "Pushing $C_{ij}$ toward 0, because features must differ."},
        ],
        **changes,
    }


@pytest.fixture
def session_id(client, fake_model):
    fake_model[0].append(valid_guide_payload())
    pdf = make_pdf(["Sparse attention reduces memory use on long documents everywhere."])
    created = client.post("/sessions", files={"file": ("paper.pdf", pdf, "application/pdf")})
    return created.json()["id"]


def send(client, session_id, content="Teach me what the paper assumes", request_id="r1", context=None):
    return client.post(
        f"/sessions/{session_id}/messages",
        json={"content": content, "request_id": request_id, "context": context},
    )


def view(client, session_id):
    return client.get(f"/sessions/{session_id}").json()


def make_primer(client, session_id, fake_model, teacher_model, *payloads) -> dict:
    fake_model[0].extend(payloads or [primer_payload()])
    teacher_model.script += [
        named_tool_call("create_primer", {"concept": "Barlow Twins, new to self-supervision"}),
        AIMessage("Read the primer."),
    ]
    send(client, session_id)
    return view(client, session_id)


def selected_payload(message):
    return json.loads(message.split("<selected_content>\n", 1)[1].split("\n</selected_content>", 1)[0])


def test_tool_saves_a_primer_for_the_learning_panel(client, session_id, fake_model, teacher_model):
    session = make_primer(client, session_id, fake_model, teacher_model)

    [artifact] = session["artifacts"]
    assert artifact["kind"] == "primer"
    assert artifact["title"] == "Barlow Twins in five minutes"
    assert artifact["message_id"] == session["messages"][-1]["id"]
    assert [s["heading"] for s in artifact["data"]["sections"]] == ["The problem", "How it works"]
    assert artifact["data"]["in_this_paper"][0]["source_ids"] == ["p1-1"]

    request = fake_model[1][-1][1].content
    assert "Which concept, and what this learner finds hard: Barlow Twins, new to self-supervision" in request
    assert "Reader's background:" in request
    receipt = teacher_model.seen[-1][-1].content
    assert "Saved primer" in receipt and "on 'Barlow Twins'" in receipt
    assert "Its sections: The problem; How it works." in receipt


def test_it_uses_the_visual_model(client, session_id, fake_model, teacher_model, monkeypatch):
    from app import models

    seen = []
    monkeypatch.setattr(models, "visual_model_name", lambda: seen.append(1) or "test/visual")
    make_primer(client, session_id, fake_model, teacher_model)
    assert seen


def test_teacher_is_told_when_to_use_it(client, session_id, fake_model, teacher_model):
    make_primer(client, session_id, fake_model, teacher_model)
    system = teacher_model.seen[-1][0].content
    assert "create_primer" in system
    assert "not for a one-line definition" in system
    # A request that names no concept still gets a primer, not a chat explanation.
    assert "instead of explaining in the chat" in system
    assert "If they don't name a concept, choose the one this learner most likely lacks" in system


def test_primer_is_served_on_its_own(client, session_id, fake_model, teacher_model):
    artifact = make_primer(client, session_id, fake_model, teacher_model)["artifacts"][0]
    response = client.get(f"/sessions/{session_id}/artifacts/{artifact['id']}")
    assert response.status_code == 200
    assert response.json() == artifact


def test_uncited_claims_about_the_paper_get_one_repair(client, session_id, fake_model, teacher_model):
    uncited = primer_payload(
        why_you_need_it={"text": "It uses Barlow Twins.", "source_ids": ["p99-9"]},  # Dropped first.
        in_this_paper=[{"text": "It uses two views.", "source_ids": []}],
    )
    session = make_primer(client, session_id, fake_model, teacher_model, uncited, primer_payload())

    assert session["artifacts"][0]["data"]["why_you_need_it"]["source_ids"] == ["p1-1"]
    repair = fake_model[1][-1][-1].content
    assert "why_you_need_it.source_ids" in repair and "Missing: [1]" in repair


def test_a_too_short_section_gets_one_repair(client, session_id, fake_model, teacher_model):
    short = primer_payload()
    short["sections"][1]["body"] = "Too short."
    session = make_primer(client, session_id, fake_model, teacher_model, short, primer_payload())
    assert len(session["artifacts"]) == 1
    assert "has 2 words; write 40 to 180" in fake_model[1][-1][-1].content


def test_failed_primer_keeps_the_chat_working(client, session_id, fake_model, teacher_model):
    bad = primer_payload(takeaways=["Only one."])
    session = make_primer(client, session_id, fake_model, teacher_model, bad, bad)

    assert session["artifacts"] == []
    assert session["chat_status"] == "idle"
    assert "could not be created" in teacher_model.seen[-1][-1].content


def test_selected_primer_reaches_the_teacher(client, session_id, fake_model, teacher_model):
    artifact = make_primer(client, session_id, fake_model, teacher_model)["artifacts"][0]
    teacher_model.script.append(AIMessage("Because features must differ."))

    context = {"kind": "primer", "id": artifact["id"]}
    assert send(client, session_id, "Why no collapse?", "r2", context).status_code == 202

    sent = view(client, session_id)["messages"][-2]
    assert sent["context"] == {**context, "label": "Barlow Twins in five minutes"}
    selected = selected_payload(teacher_model.seen[-1][-1].content)
    assert {key: selected[key] for key in ("concept", "takeaways", "in_this_paper")} == {
        "concept": "Barlow Twins",
        "takeaways": ["Two views should agree.", "Different features should not repeat.", "No labels are needed."],
        "in_this_paper": ["TESSERA uses two samples of one pixel as its two views."],
    }


def test_mock_mode_makes_a_labelled_primer(client, session_id, monkeypatch):
    monkeypatch.setenv("PAPER2LEARN_MOCK_LLM", "true")
    send(client, session_id, "Teach me what the paper assumes")

    [artifact] = view(client, session_id)["artifacts"]
    assert artifact["kind"] == "primer"
    assert artifact["title"].startswith("[MOCK]")


@pytest.mark.parametrize(
    "change",
    [
        lambda p: p.update(sections=p["sections"][:1]),
        lambda p: p.update(sections=p["sections"] * 3),
        lambda p: p["sections"][1].update(heading="The Problem"),
        lambda p: p["sections"][0].update(body=BODY * 4),
        lambda p: p.update(takeaways=p["takeaways"][:2]),
        lambda p: p["takeaways"].__setitem__(0, "word " * 26),
        lambda p: p.update(check=p["check"][:1]),
        lambda p: p.update(example_steps=["Only one step."]),
        lambda p: p.update(in_this_paper=[]),
        lambda p: p["check"][0].update(answer="Because $x is unbalanced."),
        lambda p: p.update(sections=[{"heading": f"Part {i}", "body": BODY * 2} for i in range(4)],
                           example_steps=[BODY] * 6),
    ],
    ids=["one-section", "five-sections", "same-heading", "long-section", "two-takeaways",
         "long-takeaway", "one-question", "one-step", "no-paper-link", "unbalanced-dollar", "too-long"],
)
def test_malformed_primers_are_rejected(change):
    payload = primer_payload()
    change(payload)
    with pytest.raises(ValidationError):
        primer.PrimerDraft.model_validate(payload)


def test_escaped_dollars_are_not_math():
    payload = primer_payload()
    payload["check"][0]["answer"] = r"It costs \$5, and $x$ is a variable."
    primer.PrimerDraft.model_validate(payload)


def test_the_mock_passes_its_own_checks():
    primer.PrimerDraft.model_validate(primer.mock_primer().model_dump())
