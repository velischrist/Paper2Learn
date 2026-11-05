import json

import pytest
from langchain_core.messages import AIMessage
from pydantic import ValidationError

from app import generation, storage
from app.schemas import QuizDraft, VisualDraft
from tests.conftest import make_pdf, named_tool_call, valid_guide_payload

SECRET_EXPLANATION = "SECRET-EXPLANATION"


def visual_payload(**changes) -> dict:
    return {
        "title": "Two methods",
        "caption": "Notice the cost.",
        "spec": {
            "kind": "comparison",
            "columns": ["A", "B"],
            "rows": [
                {"label": "Speed", "values": ["Fast", "Slow"]},
                {"label": "Cost", "values": ["High", "Low"]},
            ],
        },
        **changes,
    }


def diagram_spec() -> dict:
    return {
        "kind": "diagram",
        "nodes": [{"id": f"n{i}", "label": f"Step {i}"} for i in range(3)],
        "edges": [
            {"source": "n0", "target": "n1", "label": "feeds"},
            {"source": "n1", "target": "n2", "label": "feeds"},
        ],
    }


def quiz_payload() -> dict:
    return {
        "title": "Check",
        "questions": [
            {
                "prompt": f"Question {n}?",
                "options": ["CORRECT", "Wrong 1", "Wrong 2", "Wrong 3"],
                "correct_option": 0,
                "explanation": SECRET_EXPLANATION,
            }
            for n in range(3)
        ],
    }


@pytest.fixture
def session_id(client, fake_model):
    responses, _ = fake_model
    responses.append(valid_guide_payload())
    pdf = make_pdf(["Sparse attention reduces memory use on long documents everywhere."])
    created = client.post(
        "/sessions", files={"file": ("paper.pdf", pdf, "application/pdf")}
    )
    return created.json()["id"]


def send(client, session_id, content="Please", request_id="r1"):
    return client.post(
        f"/sessions/{session_id}/messages",
        json={"content": content, "request_id": request_id},
    )


def view(client, session_id):
    return client.get(f"/sessions/{session_id}").json()


def make_quiz(client, session_id, fake_model, teacher_model) -> dict:
    fake_model[0].append(quiz_payload())
    teacher_model.script += [
        named_tool_call("create_quiz", {"learning_objective": "memory"}),
        AIMessage("Your quiz is ready."),
    ]
    send(client, session_id, "Quiz me")
    return view(client, session_id)["quizzes"][0]


def answer(client, session_id, quiz, question, selected, request_id):
    return client.post(
        f"/sessions/{session_id}/quizzes/{quiz['id']}/answers",
        json={
            "question_id": question["id"],
            "selected": selected,
            "request_id": request_id,
        },
    )


def right_and_wrong(question) -> tuple[int, int]:
    right = question["options"].index("CORRECT")
    return right, (right + 1) % 4


def test_visual_tool_saves_a_visual_for_the_learning_area(
    client, session_id, fake_model, teacher_model
):
    fake_model[0].append(visual_payload())
    teacher_model.script += [
        named_tool_call("create_visualization", {"concept": "cost"}),
        AIMessage("Look at the cost row."),
    ]

    send(client, session_id, "Show me visually")

    session = view(client, session_id)
    visual = session["visuals"][0]
    assert visual["title"] == "Two methods"
    assert visual["message_id"] == session["messages"][-1]["id"]
    assert "Concept to show: cost" in fake_model[1][-1][1].content
    assert "Sparse attention" in fake_model[1][-1][1].content
    fetched = client.get(f"/sessions/{session_id}/artifacts/{visual['id']}").json()
    assert fetched["spec"]["kind"] == "comparison"


def test_invalid_visual_is_repaired_once(client, session_id, fake_model, teacher_model):
    bad = visual_payload(source_ids=["p99-1"])
    fake_model[0].extend([bad, visual_payload()])
    teacher_model.script += [
        named_tool_call("create_visualization", {"concept": "cost"}),
        AIMessage("Done."),
    ]

    send(client, session_id)

    assert len(view(client, session_id)["visuals"]) == 1


def test_failed_visual_keeps_the_chat_working(
    client, session_id, fake_model, teacher_model
):
    fake_model[0].extend([{}, {}])
    teacher_model.script += [
        named_tool_call("create_visualization", {"concept": "cost"}),
        AIMessage("I couldn't draw that, so here it is in words."),
    ]

    send(client, session_id)

    session = view(client, session_id)
    assert session["chat_status"] == "idle"
    assert session["visuals"] == []
    assert "could not be created" in teacher_model.seen[-1][-1].content


def test_retry_after_a_failed_turn_does_not_double_artifacts(
    client, session_id, fake_model, teacher_model
):
    fake_model[0].extend([visual_payload(), visual_payload()])
    tool = named_tool_call("create_visualization", {"concept": "cost"})
    teacher_model.script += [
        tool,
        RuntimeError("after the tool ran"),
        tool,
        AIMessage("Done."),
    ]
    send(client, session_id)
    failed = view(client, session_id)
    assert failed["chat_status"] == "failed"
    assert failed["visuals"] == []

    client.post(f"/sessions/{session_id}/messages/retry")

    assert len(view(client, session_id)["visuals"]) == 1


def test_answers_are_hidden_everywhere_until_a_question_is_finished(
    client, session_id, fake_model, teacher_model
):
    quiz = make_quiz(client, session_id, fake_model, teacher_model)

    public = [
        client.get(f"/sessions/{session_id}").text,
        client.get(f"/sessions/{session_id}/artifacts/{quiz['id']}").text,
    ]
    for body in public:
        assert SECRET_EXPLANATION not in body
        assert all(q["correct_option"] is None for q in quiz["questions"])
        assert '"correct_option":0' not in body.replace(" ", "")

    teacher_saw = json.dumps(
        [str(message.content) for message in teacher_model.seen[-1]]
    )
    assert "Question 0?" in teacher_saw
    assert SECRET_EXPLANATION not in teacher_saw
    assert "CORRECT" not in teacher_saw


def test_correct_answer_finishes_the_question(
    client, session_id, fake_model, teacher_model
):
    quiz = make_quiz(client, session_id, fake_model, teacher_model)
    first = quiz["questions"][0]
    right, _ = right_and_wrong(first)

    result = answer(client, session_id, quiz, first, right, "a1").json()

    graded = result["questions"][0]
    assert graded["finished"] is True
    assert graded["attempts"] == [{"selected": right, "correct": True}]
    assert graded["correct_option"] == right
    assert graded["explanation"] == SECRET_EXPLANATION
    assert result["questions"][1]["explanation"] is None  # Others stay hidden.


def test_wrong_answer_gets_one_retry_before_the_answer_is_revealed(
    client, session_id, fake_model, teacher_model
):
    quiz = make_quiz(client, session_id, fake_model, teacher_model)
    first = quiz["questions"][0]
    _, wrong = right_and_wrong(first)

    once = answer(client, session_id, quiz, first, wrong, "a1").json()["questions"][0]
    assert once["finished"] is False
    assert once["correct_option"] is None
    assert once["explanation"] is None

    twice = answer(client, session_id, quiz, first, wrong, "a2").json()["questions"][0]
    assert twice["finished"] is True
    assert twice["explanation"] == SECRET_EXPLANATION
    assert [a["correct"] for a in twice["attempts"]] == [False, False]

    assert answer(client, session_id, quiz, first, 0, "a3").status_code == 409


def test_resubmitted_answer_counts_once(client, session_id, fake_model, teacher_model):
    quiz = make_quiz(client, session_id, fake_model, teacher_model)
    first = quiz["questions"][0]
    _, wrong = right_and_wrong(first)

    answer(client, session_id, quiz, first, wrong, "same")
    again = answer(client, session_id, quiz, first, wrong, "same").json()

    assert len(again["questions"][0]["attempts"]) == 1


def test_quiz_progress_survives_a_reload(client, session_id, fake_model, teacher_model):
    quiz = make_quiz(client, session_id, fake_model, teacher_model)
    first = quiz["questions"][0]
    right, _ = right_and_wrong(first)
    answer(client, session_id, quiz, first, right, "a1")

    assert view(client, session_id)["quizzes"][0]["questions"][0]["finished"] is True


def test_bad_answers_are_refused(client, session_id, fake_model, teacher_model):
    quiz = make_quiz(client, session_id, fake_model, teacher_model)
    first = quiz["questions"][0]

    assert answer(client, session_id, quiz, first, 4, "a1").status_code == 422
    assert answer(client, session_id, quiz, {"id": "nope"}, 0, "a2").status_code == 404
    other = {"id": "missing"}
    assert answer(client, session_id, other, first, 0, "a3").status_code == 404


def test_artifacts_stay_inside_their_session(
    client, session_id, fake_model, teacher_model
):
    quiz = make_quiz(client, session_id, fake_model, teacher_model)
    fake_model[0].append(valid_guide_payload())
    pdf = make_pdf(["Another paper entirely, with enough readable text to pass checks."])
    other = client.post(
        "/sessions", files={"file": ("b.pdf", pdf, "application/pdf")}
    ).json()["id"]

    assert client.get(f"/sessions/{other}/artifacts/{quiz['id']}").status_code == 404
    assert answer(client, other, quiz, quiz["questions"][0], 0, "x").status_code == 404


def test_shuffling_keeps_the_correct_answer():
    drafts = QuizDraft.model_validate(quiz_payload())
    positions = set()
    for _ in range(40):
        for question in generation.build_quiz(drafts).questions:
            assert question.options[question.correct_option] == "CORRECT"
            positions.add(question.correct_option)
    assert positions == {0, 1, 2, 3}


def test_mock_mode_makes_labelled_artifacts(client, session_id, monkeypatch):
    monkeypatch.setenv("PAPER2LEARN_MOCK_LLM", "true")
    send(client, session_id, "Quiz me and show me visually")

    session = view(client, session_id)
    assert session["visuals"][0]["title"].startswith("[MOCK]")
    assert session["quizzes"][0]["title"].startswith("[MOCK]")


def test_diagram_visuals_are_accepted():
    VisualDraft.model_validate(visual_payload(spec=diagram_spec()))


def test_diagrams_may_loop_because_processes_repeat():
    spec = diagram_spec()
    spec["edges"].append({"source": "n2", "target": "n0", "label": "repeats"})
    VisualDraft.model_validate(visual_payload(spec=spec))


@pytest.mark.parametrize(
    "change",
    [
        lambda v: v["spec"]["rows"][0]["values"].pop(),
        lambda v: v["spec"].update(columns=["Only one"]),
        lambda v: v.update(spec={**diagram_spec(), "edges": []}),
        lambda v: v.update(
            spec={
                **diagram_spec(),
                "edges": [
                    {"source": "n0", "target": "n0", "label": "x"},
                    {"source": "n1", "target": "n2", "label": "x"},
                ],
            }
        ),
        lambda v: v["spec"].update(kind="chart"),
    ],
    ids=["short-row", "one-column", "no-edges", "self-loop", "unknown-kind"],
)
def test_malformed_visuals_are_rejected(change):
    payload = visual_payload()
    change(payload)
    with pytest.raises(ValidationError):
        VisualDraft.model_validate(payload)


@pytest.mark.parametrize(
    "change",
    [
        lambda q: q["questions"].pop(),
        lambda q: q["questions"][0].update(correct_option=4),
        lambda q: q["questions"][0].update(correct_option=-1),
        lambda q: q["questions"][0]["options"].pop(),
        lambda q: q["questions"][0].update(options=["Same"] * 4),
    ],
    ids=["two-questions", "index-too-high", "negative-index", "three-options", "repeats"],
)
def test_malformed_quizzes_are_rejected(change):
    payload = quiz_payload()
    change(payload)
    with pytest.raises(ValidationError):
        QuizDraft.model_validate(payload)
