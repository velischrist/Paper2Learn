import threading
import time

import pytest
from langchain_core.messages import AIMessage
from pydantic import ValidationError

from app import budget, main, personalize, storage
from app.personalize import Personalized, choose, fallback, requested, requested_color
from app.schemas import Paper, Passage, Preferences
from tests.conftest import SENTENCE, make_pdf, named_tool_call, personalized, valid_guide_payload
from tests.test_artifacts import quiz_payload


def upload(client, fake_model, background: str = ""):
    fake_model[0].append(valid_guide_payload())
    pdf = make_pdf([f"{SENTENCE}\nPage {n} has more evidence." for n in (1, 2)])
    created = client.post(
        "/sessions",
        files={"file": ("paper.pdf", pdf, "application/pdf")},
        data={"background": background},
    )
    return created.json()["id"]


def view(client, session_id):
    return client.get(f"/sessions/{session_id}").json()


def put(client, session_id, **body):
    return client.put(f"/sessions/{session_id}/preferences", json=body)


# Choosing: the rules in code.


@pytest.mark.parametrize(
    ("scores", "expected"),
    [
        # Every tool scoring 2 or more, best first; ties in tab order.
        ({"equation": 3, "picture": 2, "linkup": 2}, ["equation", "picture", "linkup"]),
        # At least two, even when nothing fits well.
        ({"primer": 1}, ["primer", "visual"]),
        ({}, ["visual", "quiz"]),
        # At most five.
        ({tool: 3 for tool in personalize.TOOL_IDS}, ["visual", "quiz", "equation", "picture", "primer"]),
    ],
)
def test_choosing_keeps_between_two_and_five_tools(scores, expected):
    assert choose(scores, "") == expected


def test_a_tool_the_learner_asks_for_is_always_chosen():
    scores = {"visual": 3, "quiz": 3, "picture": 3, "primer": 3, "linkup": 3}
    assert "equation" in choose(scores, "Please show me the math.")


@pytest.mark.parametrize(
    ("background", "expected"),
    [
        ("CS student, I love math and puzzles", ["equation", "linkup"]),
        ("Engineer who loves maths", ["equation"]),
        ("New to biology; quiz me often", ["quiz", "primer"]),
        ("I'm a visual learner", ["visual"]),
        # Named but not asked for.
        ("Artist, not a math person", []),
        ("Painter; I haven't done math since school", []),
        ("I don’t like quizzes", []),
        ("I hate quizzes", []),
        ("PhD in game theory", []),
        ("Software engineer", []),
    ],
)
def test_requests_are_read_from_the_background(background, expected):
    assert requested(background) == expected


@pytest.mark.parametrize(
    ("background", "expected"),
    [
        ("My favorite color is purple", "plum"),
        ("My favourite colour is purple", "plum"),  # British spelling works too.
        ("Visual learner. Color: teal please", "teal"),
        ("I study red blood cells", None),
        ("Green chemistry researcher", None),
        ("Archaeologist; color: mustard yellow", "ochre"),
        ("I'd like a pink color", "rose"),
        ("I study gold nanoparticles", None),
    ],
)
def test_only_a_color_named_as_a_color_is_used(background, expected):
    assert requested_color(background) == expected


def test_no_background_gets_visuals_quizzes_and_blue():
    preferences = fallback("  ")
    assert preferences.tools == ["visual", "quiz"]
    assert preferences.theme == "blue"
    assert preferences.initial_tools == ["visual", "quiz"]


def test_the_fallback_keeps_what_the_learner_asked_for():
    assert fallback("I like puzzles. Favorite color: green").tools == ["linkup", "visual"]
    assert fallback("I like puzzles. Favorite color: green").theme == "green"


def test_the_model_must_score_each_tool_exactly_once():
    fits = [{"tool": "visual", "score": 3, "reason": "R"}] * 6
    with pytest.raises(ValidationError, match="exactly once"):
        Personalized.model_validate({"fits": fits, "theme": {"theme": "blue", "reason": "R"}})


# The call.


def paper() -> Paper:
    passages = [Passage(id=f"p1-{i}", page=1, text=f"Passage {i}. " + "word " * 300) for i in range(1, 6)]
    return Paper(id="x", filename="paper.pdf", file_path="paper.pdf", page_count=1, passages=passages)


def test_the_call_sees_the_background_and_the_papers_opening_only(fake_model, personalizing):
    responses, calls = fake_model
    responses.append(personalized().model_dump())

    personalizing.original("Biologist", paper())

    prompt = calls[0][1].content
    assert "Learner's background: Biologist" in prompt
    assert "Passage 1." in prompt
    assert "Passage 5." not in prompt  # Only the opening, a few thousand characters.


def test_an_invalid_answer_gets_one_repair(fake_model, personalizing):
    responses, calls = fake_model
    responses += [{"fits": []}, personalized({"equation": 3}).model_dump()]

    result = personalizing.original("Physicist", paper())

    assert len(calls) == 2
    assert "invalid" in calls[1][-1].content
    assert {fit.tool: fit.score for fit in result.fits}["equation"] == 3


def test_reasons_cover_every_tool_and_requests_say_so(monkeypatch):
    monkeypatch.setattr(personalize, "ask", lambda background, paper: personalized({"picture": 3}, "plum"))

    preferences = personalize.personalize("Painter who likes puzzles", paper())

    assert preferences.tools == ["visual", "quiz", "picture", "linkup"]
    assert set(preferences.reasons) == set(personalize.TOOL_IDS)
    assert preferences.reasons["linkup"] == "You asked for this."
    assert preferences.theme == "plum"


# Uploading.


def test_upload_without_a_background_makes_no_call(client, fake_model, personalizing):
    session_id = upload(client, fake_model)

    session = view(client, session_id)
    assert session["status"] == "ready"
    assert session["preferences"]["tools"] == ["visual", "quiz"]
    assert session["preferences"]["theme"] == "blue"
    assert personalizing.calls == []


def test_upload_uses_the_models_scores(client, fake_model, personalizing):
    personalizing.result = personalized({"visual": 1, "quiz": 0, "equation": 3, "linkup": 2}, "teal")

    session_id = upload(client, fake_model, "CS undergraduate")

    preferences = view(client, session_id)["preferences"]
    assert preferences["tools"] == ["equation", "linkup"]
    assert preferences["theme"] == preferences["initial_theme"] == "teal"
    assert preferences["reasons"]["equation"] == "Reason for equation."


def test_a_failed_call_falls_back_and_the_session_still_opens(client, fake_model, personalizing):
    personalizing.result = budget.BudgetError("Over budget.")

    session_id = upload(client, fake_model, "Historian who likes games")

    session = view(client, session_id)
    assert session["status"] == "ready"
    assert session["preferences"]["tools"] == ["linkup", "visual"]
    kinds = {(g["kind"], g["succeeded"]) for g in storage.export_sessions()[0]["generations"]}
    assert ("personalize", False) in kinds


def test_mock_sessions_use_the_rules_without_a_call(client, fake_model, personalizing, monkeypatch):
    monkeypatch.setenv("PAPER2LEARN_MOCK_LLM", "true")

    session_id = upload(client, fake_model, "I love diagrams")

    assert view(client, session_id)["preferences"]["tools"] == ["visual", "quiz"]
    assert personalizing.calls == []


def test_personalizing_runs_beside_the_guide_and_spends_for_this_session(
    client, fake_model, monkeypatch
):
    seen = {}

    def ask(background, paper):
        seen["thread"] = threading.current_thread().name
        seen["session"] = budget._session_id.get()
        return personalized()

    monkeypatch.setattr(personalize, "ask", ask)

    session_id = upload(client, fake_model, "Economist")

    assert seen["thread"].startswith("personalize")
    assert seen["session"] == session_id


def test_a_slow_call_is_not_waited_for_long(client, fake_model, monkeypatch):
    monkeypatch.setattr(main, "PERSONALIZE_GRACE_SECONDS", 0.05)
    release = threading.Event()

    def slow(background, paper):
        release.wait(5)
        return personalized({"equation": 3})

    monkeypatch.setattr(personalize, "ask", slow)

    started = time.monotonic()
    session_id = upload(client, fake_model, "I like puzzles")
    release.set()

    assert time.monotonic() - started < 3
    assert view(client, session_id)["preferences"]["tools"] == ["linkup", "visual"]


def test_a_failed_guide_still_fails_the_session(client, fake_model):
    fake_model[0].extend([{}, {}])  # Invalid, and invalid again after the repair.
    pdf = make_pdf([SENTENCE])
    session_id = client.post(
        "/sessions", files={"file": ("p.pdf", pdf, "application/pdf")}, data={"background": "Chemist"}
    ).json()["id"]

    assert view(client, session_id)["status"] == "failed"


# Changing tools and color.


def test_learners_can_hide_and_show_tools_and_change_color(client, fake_model, personalizing):
    personalizing.result = personalized({"visual": 2, "quiz": 1, "equation": 3, "primer": 2})
    session_id = upload(client, fake_model, "Physics student")
    assert view(client, session_id)["preferences"]["tools"] == ["equation", "visual", "primer"]

    hidden = put(client, session_id, tools=["primer", "equation"]).json()["preferences"]
    assert hidden["tools"] == ["equation", "primer"]  # Kept in best-fit order.

    shown = put(client, session_id, tools=["primer", "equation", "linkup", "visual"]).json()["preferences"]
    assert shown["tools"] == ["equation", "visual", "primer", "linkup"]

    colored = put(client, session_id, theme="rust").json()["preferences"]
    assert colored["theme"] == "rust"
    assert colored["initial_theme"] == "blue"
    assert colored["tools"] == shown["tools"]
    assert colored["changes"] == 3
    assert colored["initial_tools"] == ["equation", "visual", "primer"]


def test_a_change_to_nothing_is_not_counted(client, fake_model):
    session_id = upload(client, fake_model)
    assert put(client, session_id, tools=["quiz", "visual"]).json()["preferences"]["changes"] == 0


def test_every_tool_can_be_hidden(client, fake_model):
    session_id = upload(client, fake_model)
    assert put(client, session_id, tools=[]).json()["preferences"]["tools"] == []


@pytest.mark.parametrize(
    "body",
    [
        {"tools": ["visual", "visual"]},
        {"tools": ["essay"]},
        {"theme": "pink"},
        {"tools": "visual"},
    ],
)
def test_bad_preferences_are_refused(client, fake_model, body):
    session_id = upload(client, fake_model)
    assert client.put(f"/sessions/{session_id}/preferences", json=body).status_code == 422
    assert view(client, session_id)["preferences"]["changes"] == 0


def test_preferences_wait_for_the_guide(client, fake_model):
    session_id = upload(client, fake_model)
    with storage.connect() as db:
        db.execute("UPDATE sessions SET status = 'preparing' WHERE id = ?", (session_id,))
    assert put(client, session_id, theme="green").status_code == 409


def test_unknown_session_is_404(client):
    assert put(client, "missing", theme="green").status_code == 404


def make_quiz(client, session_id, fake_model, teacher_model, request_id="r1"):
    fake_model[0].append(quiz_payload())
    teacher_model.script += [
        named_tool_call("create_quiz", {"learning_objective": "memory"}),
        AIMessage("Done."),
    ]
    client.post(f"/sessions/{session_id}/messages", json={"content": "Quiz me", "request_id": request_id})


def test_hidden_tools_keep_their_artifacts(client, fake_model, teacher_model):
    session_id = upload(client, fake_model)
    make_quiz(client, session_id, fake_model, teacher_model)

    put(client, session_id, tools=["visual"])
    assert len(view(client, session_id)["quizzes"]) == 1  # Hidden, not deleted.

    put(client, session_id, tools=["visual", "quiz"])
    assert len(view(client, session_id)["quizzes"]) == 1


def test_the_teacher_cannot_make_a_hidden_tool_or_turn_it_on(client, fake_model, teacher_model):
    session_id = upload(client, fake_model)
    put(client, session_id, tools=["visual"])

    make_quiz(client, session_id, fake_model, teacher_model)

    session = view(client, session_id)
    assert session["quizzes"] == []
    assert session["preferences"]["tools"] == ["visual"]
    assert session["messages"][-1]["content"] == "Done."
    refusal = teacher_model.seen[-1][-1]
    assert "turned Quizzes off" in refusal.content
    assert "not an error" in refusal.content
    assert "Choose tools and color" in refusal.content
    assert fake_model[0] == [quiz_payload()]  # The quiz specialist was never called.


def test_a_hidden_plug_in_tool_is_refused_before_it_runs(client, fake_model, teacher_model, monkeypatch):
    from app.tools import picture

    session_id = upload(client, fake_model)  # Visuals and Quizzes only.
    monkeypatch.setattr(picture, "generate_picture", lambda *args, **kwargs: pytest.fail("Ran a hidden tool."))
    teacher_model.script += [
        named_tool_call("create_big_picture", {"idea": "the main idea"}),
        AIMessage("Big picture is turned off."),
    ]

    client.post(f"/sessions/{session_id}/messages", json={"content": "Show me the big picture", "request_id": "r1"})

    session = view(client, session_id)
    assert session["artifacts"] == []
    assert session["preferences"]["tools"] == ["visual", "quiz"]
    assert "turned Big picture off" in teacher_model.seen[-1][-1].content
    kinds = [g["kind"] for g in storage.export_sessions()[0]["generations"]]
    assert "picture" not in kinds


def test_mock_mode_makes_nothing_for_a_hidden_tool(client, fake_model, monkeypatch):
    session_id = upload(client, fake_model)
    put(client, session_id, tools=["visual"])
    monkeypatch.setenv("PAPER2LEARN_MOCK_LLM", "true")

    client.post(f"/sessions/{session_id}/messages", json={"content": "Quiz me visually", "request_id": "r1"})

    session = view(client, session_id)
    assert session["quizzes"] == []
    assert len(session["visuals"]) == 1
    assert session["preferences"]["tools"] == ["visual"]


def test_sessions_from_before_personalizing_show_every_tool(client, fake_model):
    session_id = upload(client, fake_model)
    with storage.connect() as db:
        db.execute("UPDATE sessions SET preferences = NULL WHERE id = ?", (session_id,))

    assert view(client, session_id)["preferences"]["tools"] == list(personalize.TOOL_IDS)


def test_the_export_has_first_and_final_tools(client, fake_model):
    session_id = upload(client, fake_model)
    put(client, session_id, tools=["visual", "primer"], theme="slate")

    assert storage.export_sessions()[0]["tools"] == {
        "initial": ["visual", "quiz"],
        "final": ["visual", "primer"],
        "theme": "slate",
        "changes": 1,
    }


def test_preferences_round_trip():
    preferences = Preferences(tools=["quiz"], reasons={"quiz": "R"}, theme="green")
    assert Preferences.model_validate_json(preferences.model_dump_json()) == preferences


# The teacher.


def system_prompt(client, session_id, teacher_model) -> str:
    teacher_model.script.append(AIMessage("Hello."))
    client.post(f"/sessions/{session_id}/messages", json={"content": "Hi", "request_id": "r1"})
    return teacher_model.seen[-1][0].content


def test_the_teacher_is_told_the_learners_tools(client, fake_model, teacher_model):
    session_id = upload(client, fake_model)
    put(client, session_id, tools=["quiz", "picture"])

    prompt = system_prompt(client, session_id, teacher_model)

    assert "has on: Quizzes (create_quiz), Big picture (create_big_picture)." in prompt
    assert "Turned off: Visuals (create_visualization), Equations" in prompt
    assert "Never call a tool that is off." in prompt


def test_a_learner_with_every_tool_gets_no_tool_line(client, fake_model, teacher_model):
    session_id = upload(client, fake_model)
    put(client, session_id, tools=list(personalize.TOOL_IDS))

    assert "Turned off" not in system_prompt(client, session_id, teacher_model)
