import json
import sys

import pytest
from langchain_core.messages import AIMessage

from app import storage
from app.schemas import Guide
from export_data import main as export_data
from tests.conftest import make_pdf, named_tool_call, valid_guide_payload
from tests.test_artifacts import (
    SECRET_EXPLANATION,
    answer,
    make_quiz,
    right_and_wrong,
    send,
    view,
)


@pytest.fixture
def session_id(client, fake_model):
    fake_model[0].append(valid_guide_payload())
    pdf = make_pdf(["Sparse attention reduces memory use on long documents everywhere."])
    created = client.post(
        "/sessions",
        files={"file": ("paper.pdf", pdf, "application/pdf")},
        data={"background": "PRIVATE-BACKGROUND"},
    )
    return created.json()["id"]


def post_feedback(client, session_id, **body):
    return client.post(f"/sessions/{session_id}/feedback", json=body)


def test_feedback_is_saved_restored_and_replaced(client, session_id):
    assert post_feedback(client, session_id, clarity=4, enjoyment=5).status_code == 200
    assert view(client, session_id)["feedback"]["enjoyment"] == 5

    post_feedback(client, session_id, clarity=2, comment="Too fast")

    feedback = view(client, session_id)["feedback"]
    assert feedback == {"clarity": 2, "enjoyment": None, "comment": "Too fast"}


@pytest.mark.parametrize("body", [{}, {"comment": "  "}, {"clarity": 0}, {"enjoyment": 6}])
def test_bad_feedback_is_refused(client, session_id, body):
    assert post_feedback(client, session_id, **body).status_code == 422


def test_feedback_needs_a_real_session(client):
    assert post_feedback(client, "missing", clarity=3).status_code == 404


def test_generations_are_recorded(client, session_id, fake_model, teacher_model):
    fake_model[0].extend([{}, {}])  # The visual fails, and the turn still succeeds.
    teacher_model.script += [
        named_tool_call("create_visualization", {"concept": "cost"}),
        AIMessage("In words instead."),
    ]
    send(client, session_id)

    generations = storage.export_sessions()[0]["generations"]

    # Personalizing runs beside the guide, so either may finish first.
    assert sorted((g["kind"], g["succeeded"]) for g in generations[:2]) == [
        ("guide", True),
        ("personalize", True),
    ]
    assert [(g["kind"], g["succeeded"]) for g in generations[2:]] == [
        ("visual", False),
        ("teacher_turn", True),
    ]
    assert all(g["seconds"] >= 0 and g["model"] == "test/model" for g in generations)


def test_failed_turn_is_recorded(client, session_id, teacher_model):
    teacher_model.script.append(RuntimeError("boom"))
    send(client, session_id)
    last = storage.export_sessions()[0]["generations"][-1]
    assert (last["kind"], last["succeeded"]) == ("teacher_turn", False)


def test_export_has_attempts_in_order_but_no_private_content(
    client, session_id, fake_model, teacher_model
):
    quiz = make_quiz(client, session_id, fake_model, teacher_model)
    first = quiz["questions"][0]
    right, wrong = right_and_wrong(first)
    answer(client, session_id, quiz, first, wrong, "a1")
    answer(client, session_id, quiz, first, right, "a2")
    post_feedback(client, session_id, clarity=5)

    exported = storage.export_sessions()[0]

    assert exported["paper_title"] == "A Paper"
    assert exported["learner_messages"] == 1
    assert exported["feedback"]["clarity"] == 5
    assert exported["tools"] == {
        "initial": ["visual", "quiz"],
        "final": ["visual", "quiz"],
        "theme": "blue",
        "changes": 0,
    }
    assert [(a["attempt"], a["correct"]) for a in exported["quiz_attempts"]] == [
        (1, False),
        (2, True),
    ]
    assert exported["quiz_attempts"][1]["selected"] == "CORRECT"
    text = json.dumps(exported)
    assert "PRIVATE-BACKGROUND" not in text
    assert "Quiz me" not in text
    assert "Your quiz is ready" not in text


def test_export_does_not_interrupt_active_guide_or_reply(
    client, session_id, tmp_path, monkeypatch
):
    paper = storage.get_paper(session_id)
    preparing = storage.create_session(
        "another.pdf", b"mock PDF", paper.page_count, paper.passages, "", True
    )
    storage.add_user_message(session_id, "in-progress", "Explain the result.")
    output = tmp_path / "pilot.json"
    monkeypatch.setattr(sys, "argv", ["export_data.py", str(output)])

    export_data()

    assert len(json.loads(output.read_text())["sessions"]) == 2
    assert storage.get_session(preparing).status == "preparing"
    assert storage.get_session(session_id).chat_status == "thinking"
    storage.save_guide(preparing, Guide.model_validate(valid_guide_payload()))
    storage.save_reply(session_id, "The answer can still finish.", None)
    assert storage.get_session(preparing).status == "ready"
    assert storage.get_session(session_id).messages[-1].content == "The answer can still finish."


def test_teacher_sees_finished_results_but_not_unfinished_answers(
    client, session_id, fake_model, teacher_model
):
    quiz = make_quiz(client, session_id, fake_model, teacher_model)
    first = quiz["questions"][0]
    right, wrong = right_and_wrong(first)
    answer(client, session_id, quiz, first, wrong, "a1")
    answer(client, session_id, quiz, first, wrong, "a2")
    answer(client, session_id, quiz, quiz["questions"][1], right_and_wrong(quiz["questions"][1])[1], "a3")

    teacher_model.script.append(AIMessage("Let's review."))
    send(client, session_id, "Why was I wrong?", "r2")

    prompt = teacher_model.seen[-1][0].content
    assert "Question 0?" in prompt
    assert "(wrong)" in prompt
    assert "Correct answer: 'CORRECT'" in prompt
    assert SECRET_EXPLANATION in prompt
    assert "Question 1?" not in prompt.split("Finished quiz questions:")[1]
