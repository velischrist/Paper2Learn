import pytest
from langchain_core.messages import AIMessage, ToolMessage

from app import storage, teacher
from app.schemas import Paper, Passage
from tests.conftest import make_pdf, tool_call, valid_guide_payload

PAGES = [
    "Sparse attention reduces memory use on long documents in every test we ran.",
    "Clustering of bacteria increased with niche size in the mouse cecum samples.",
]


@pytest.fixture
def session_id(client, fake_model):
    responses, _ = fake_model
    responses.append(valid_guide_payload())
    created = client.post(
        "/sessions",
        files={"file": ("paper.pdf", make_pdf(PAGES), "application/pdf")},
        data={"background": "I studied history"},
    )
    return created.json()["id"]


def send(client, session_id, content="Why?", request_id="r1"):
    return client.post(
        f"/sessions/{session_id}/messages",
        json={"content": content, "request_id": request_id},
    )


def view(client, session_id):
    return client.get(f"/sessions/{session_id}").json()


def paper_of(*texts: str) -> Paper:
    passages = [
        Passage(id=f"p{n}-1", page=n, text=text) for n, text in enumerate(texts, start=1)
    ]
    return Paper(id="x", filename="x", file_path="x", page_count=1, passages=passages)


def test_teacher_reads_the_paper_and_cites_it(client, session_id, teacher_model):
    teacher_model.script += [tool_call("memory use"), AIMessage("It saves memory [p1-1].")]

    assert send(client, session_id, "What does it save?").status_code == 202

    session = view(client, session_id)
    assert session["chat_status"] == "idle"
    assert [(m["role"], m["content"]) for m in session["messages"]] == [
        ("user", "What does it save?"),
        ("teacher", "It saves memory [p1-1]."),
    ]
    tool_result = teacher_model.seen[1][-1]
    assert isinstance(tool_result, ToolMessage)
    assert "[p1-1] (page 1) Sparse attention" in tool_result.content


def test_prompt_has_background_but_not_guide_source_ids(client, session_id, teacher_model):
    teacher_model.script.append(AIMessage("Hello."))
    send(client, session_id)

    system_prompt = teacher_model.seen[0][0].content
    assert "I studied history" in system_prompt
    assert "Point 0" in system_prompt
    assert "p1-1" not in system_prompt


def test_follow_up_sees_earlier_turns_even_after_a_restart(
    client, session_id, teacher_model
):
    teacher_model.script += [
        tool_call("memory"),
        AIMessage("First answer [p1-1]."),
        AIMessage("Second answer."),
    ]
    send(client, session_id, "First question", "r1")
    storage.init()
    send(client, session_id, "Follow-up question", "r2")

    sent = " ".join(str(message.content) for message in teacher_model.seen[-1])
    assert "First question" in sent
    assert "First answer [p1-1]." in sent
    assert "Sparse attention" in sent  # The earlier tool result is still there.
    assert "Follow-up question" in sent


def test_resending_a_request_id_changes_nothing(client, session_id, teacher_model):
    teacher_model.script.append(AIMessage("Only answer."))

    assert send(client, session_id, request_id="same").status_code == 202
    assert send(client, session_id, request_id="same").status_code == 202

    assert len(view(client, session_id)["messages"]) == 2
    assert len(teacher_model.seen) == 1


def test_only_one_turn_runs_at_a_time(client, session_id, teacher_model):
    with storage.connect() as db:
        db.execute("UPDATE sessions SET chat_status = 'thinking'")

    response = send(client, session_id, request_id="second")

    assert response.status_code == 409
    assert view(client, session_id)["messages"] == []


def test_failed_tool_turn_can_retry_with_a_valid_history(
    client, session_id, teacher_model
):
    error = RuntimeError("secret upstream detail")
    teacher_model.script += [
        AIMessage("Good first answer."),
        tool_call("memory"),
        error,
        AIMessage("Recovered answer."),
    ]
    send(client, session_id, "First", "r1")
    send(client, session_id, "Second", "r2")

    failed = view(client, session_id)
    assert failed["chat_status"] == "failed"
    assert "secret" not in failed["chat_error"]
    assert failed["guide"] is not None

    assert client.post(f"/sessions/{session_id}/messages/retry").status_code == 202

    session = view(client, session_id)
    assert session["chat_status"] == "idle"
    assert [m["content"] for m in session["messages"]] == [
        "First",
        "Good first answer.",
        "Second",
        "Recovered answer.",
    ]
    history = teacher_model.seen[-1]
    assert [m.content for m in history if m.type == "human"] == ["First", "Second"]
    assert not any(getattr(m, "tool_calls", None) for m in history)


def test_failed_first_turn_can_retry_with_a_valid_history(
    client, session_id, teacher_model
):
    teacher_model.script += [tool_call("memory"), RuntimeError("boom"), AIMessage("Done.")]
    send(client, session_id, "Only question")
    assert view(client, session_id)["chat_status"] == "failed"

    client.post(f"/sessions/{session_id}/messages/retry")

    history = teacher_model.seen[-1]
    assert [m.content for m in history if m.type == "human"] == ["Only question"]
    assert not any(getattr(m, "tool_calls", None) for m in history)


def test_retry_needs_a_failed_turn(client, session_id, teacher_model):
    assert client.post(f"/sessions/{session_id}/messages/retry").status_code == 409


def test_endless_tool_use_stops_with_a_clear_error(client, session_id, teacher_model):
    teacher_model.script += [tool_call("memory") for _ in range(30)]

    send(client, session_id)

    session = view(client, session_id)
    assert session["chat_status"] == "failed"
    assert "too many steps" in session["chat_error"]


def test_empty_reply_is_a_failure(client, session_id, teacher_model):
    teacher_model.script.append(AIMessage(""))
    send(client, session_id)
    assert "empty" in view(client, session_id)["chat_error"]


def test_interrupted_turn_is_reported_on_startup(client, session_id):
    with storage.connect() as db:
        db.execute("UPDATE sessions SET chat_status = 'thinking'")

    storage.init()

    session = view(client, session_id)
    assert session["chat_status"] == "interrupted"
    assert "restarted" in session["chat_error"]


def test_chat_needs_a_ready_guide(client, session_id):
    with storage.connect() as db:
        db.execute("UPDATE sessions SET status = 'preparing'")
    assert send(client, session_id).status_code == 409


def test_blank_message_is_rejected(client, session_id):
    assert send(client, session_id, "   ").status_code == 422


def test_unknown_session_is_404(client):
    assert send(client, "missing").status_code == 404


def test_mock_mode_is_labelled(client, session_id, monkeypatch):
    monkeypatch.setenv("PAPER2LEARN_MOCK_LLM", "true")
    send(client, session_id, "Hello?")
    assert view(client, session_id)["messages"][-1]["content"].startswith("[MOCK]")


def test_databases_from_milestone_1_gain_the_chat_columns(client, session_id):
    with storage.connect() as db:
        for column in storage.SESSION_COLUMNS:
            db.execute(f"ALTER TABLE sessions DROP COLUMN {column}")

    storage.init()

    assert view(client, session_id)["chat_status"] == "idle"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Claim [p1-1].", "Claim [p1-1]."),
        ("Claim [p9-9].", "Claim."),
        ("Claim [p1-1, p9-9].", "Claim [p1-1]."),
        ("Claim [p1-1,p2-1] here.", "Claim [p1-1, p2-1] here."),
        ("See [Figure 2] and [12].", "See [Figure 2] and [12]."),
    ],
)
def test_citations_outside_the_paper_are_removed(text, expected):
    assert teacher.clean_citations(text, paper_of("a", "b")) == expected


def test_search_ranks_relevant_passages_and_ignores_word_forms():
    paper = paper_of(
        "The model was trained on text.",
        "Bacteria form clusters in the gut.",
        "Overﬁtting appears in the text model.",
    )
    assert [p.id for p in teacher.search_passages(paper, "clustering")] == ["p2-1"]
    assert [p.id for p in teacher.search_passages(paper, "overfitting")] == ["p3-1"]
    assert teacher.search_passages(paper, "zebra") == []


def test_tool_reads_by_id_and_reports_unknown_ids():
    class Runtime:
        class context:
            paper = paper_of("Alpha text.", "Beta text.")

    read = teacher.read_paper_sections.func
    result = read(Runtime, passage_ids=["p2-1", "p7-7"])
    assert "[p2-1] (page 2) Beta text." in result
    assert "not in this paper: p7-7" in result
    assert "No matching" in read(Runtime, query="zebra")


def test_model_cannot_choose_the_session():
    schema = teacher.read_paper_sections.tool_call_schema.model_json_schema()
    assert set(schema["properties"]) == {"query", "passage_ids"}
