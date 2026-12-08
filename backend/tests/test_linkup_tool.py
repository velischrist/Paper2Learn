import json

import pytest
from langchain_core.messages import AIMessage
from pydantic import ValidationError

from app import budget
from app.tools import linkup
from tests.conftest import make_pdf, named_tool_call, valid_guide_payload

PAPER = (
    "TESSERA reads Sentinel-1 radar and Sentinel-2 optical time series for each pixel. "
    "It is trained with Barlow Twins, using global shuffling and a mix-up regularizer. "
    "We evaluate on PASTIS-R, TreeSatAI and Austrian crop mapping. "
    "Unlike compositing, which averages away seasonal timing, TESSERA keeps it."
)
GROUPS = [
    ("What TESSERA reads", ["Sentinel-1", "Sentinel-2", "time series"], 1),
    ("How it is trained", ["Barlow Twins", "global shuffling", "mix-up regularizer"], 3),
    ("Where it is tested", ["PASTIS-R", "TreeSatAI", "crop mapping"], 2),
]
OUTSIDERS = [("Landsat-8", "What TESSERA reads"), ("SimCLR", "How it is trained"), ("ImageNet", "Where it is tested")]


def puzzle_payload(**changes) -> dict:
    return {
        "title": "TESSERA in three groups",
        "topic": "The whole paper",
        "groups": [
            {"concept": concept, "terms": list(terms), "level": level,
             "explanation": f"These are {concept.lower()}.", "source_ids": ["p1-1"]}
            for concept, terms, level in GROUPS
        ],
        "outsiders": [
            {"term": term, "resembles": resembles, "why_not": "The paper doesn't use it.", "source_ids": ["p1-1"]}
            for term, resembles in OUTSIDERS
        ],
        **changes,
    }


def solved(**changes) -> dict:
    """The solver agreeing with the key."""
    return {"groups": [list(terms) for _, terms, _ in GROUPS], "outsiders": [t for t, _ in OUTSIDERS], **changes}


@pytest.fixture
def session_id(client, fake_model):
    fake_model[0].append(valid_guide_payload())
    created = client.post("/sessions", files={"file": ("paper.pdf", make_pdf([PAPER]), "application/pdf")})
    return created.json()["id"]


def send(client, session_id, content="Play Linkup", request_id="r1", context=None):
    return client.post(
        f"/sessions/{session_id}/messages",
        json={"content": content, "request_id": request_id, "context": context},
    )


def view(client, session_id):
    return client.get(f"/sessions/{session_id}").json()


def make_puzzle(client, session_id, fake_model, teacher_model, *payloads) -> dict:
    """Queue the specialist's and solver's replies, in call order."""
    fake_model[0].extend(payloads or [puzzle_payload(), solved()])
    teacher_model.script += [
        named_tool_call("create_linkup", {"topic": "the whole paper, for a newcomer"}),
        AIMessage("Your puzzle is ready."),
    ]
    send(client, session_id)
    return view(client, session_id)


def calls(fake_model):
    """The specialist and solver calls, after the guide."""
    return fake_model[1][1:]


def test_tool_saves_a_puzzle_for_the_learning_panel(client, session_id, fake_model, teacher_model):
    session = make_puzzle(client, session_id, fake_model, teacher_model)

    [artifact] = session["artifacts"]
    assert artifact["kind"] == "linkup"
    assert artifact["message_id"] == session["messages"][-1]["id"]
    data = artifact["data"]
    assert len(data["groups"]) == 3 and len(data["outsiders"]) == 3
    assert data["mistakes_allowed"] == 4  # Set by code, always.
    assert data["topic"] == "The whole paper"

    writer, checker = calls(fake_model)
    assert "The puzzle's topic, and what this learner finds hard: the whole paper" in writer[1].content
    assert "Reader's background:" in writer[1].content
    # The solver sees the tiles but not the answers.
    tiles = checker[1].content.split("\n\n")[0]
    assert "- Sentinel-1" in tiles and "- SimCLR" in tiles
    assert "What TESSERA reads" not in checker[1].content


def test_the_teacher_is_told_not_to_spoil_it(client, session_id, fake_model, teacher_model):
    make_puzzle(client, session_id, fake_model, teacher_model)
    system = teacher_model.seen[-1][0].content
    assert "create_linkup" in system
    assert "Never name its groups, its terms or its outsiders" in system
    receipt = teacher_model.seen[-1][-1].content
    assert "Don't reveal them" in receipt and "What TESSERA reads" in receipt


def test_puzzle_is_served_on_its_own(client, session_id, fake_model, teacher_model):
    artifact = make_puzzle(client, session_id, fake_model, teacher_model)["artifacts"][0]
    response = client.get(f"/sessions/{session_id}/artifacts/{artifact['id']}")
    assert response.status_code == 200
    assert response.json() == artifact


def test_terms_are_checked_against_the_paper_text(client, session_id, fake_model, teacher_model):
    invented = puzzle_payload()
    invented["groups"][1]["terms"][2] = "contrastive warmup"
    session = make_puzzle(client, session_id, fake_model, teacher_model, invented, puzzle_payload(), solved())
    assert len(session["artifacts"]) == 1
    assert "['contrastive warmup'] not found in the paper" in calls(fake_model)[1][-1].content


def test_hyphens_and_case_dont_hide_a_term(client, session_id, fake_model, teacher_model):
    relaxed = puzzle_payload()
    relaxed["groups"][0]["terms"] = ["sentinel 1", "SENTINEL-2", "Time-series"]
    session = make_puzzle(client, session_id, fake_model, teacher_model, relaxed, solved(
        groups=[["sentinel 1", "SENTINEL-2", "Time-series"]] + [list(t) for _, t, _ in GROUPS[1:]]))
    assert len(session["artifacts"]) == 1
    assert len(calls(fake_model)) == 2  # No repair.


@pytest.mark.parametrize(
    "outsider, problem",
    [
        ({"term": "compositing"}, "appear in the paper"),  # Mentioned only to set it aside.
        ({"term": "seasonal timing"}, "appear in the paper"),  # Mentioned in passing.
        ({"source_ids": []}, "Cite at least one passage for each outsider"),
    ],
    ids=["mentioned-to-set-aside", "mentioned-in-passing", "uncited"],
)
def test_outsiders_must_be_outside_the_paper(client, session_id, fake_model, teacher_model, outsider, problem):
    bad = puzzle_payload()
    bad["outsiders"][0].update(outsider)
    make_puzzle(client, session_id, fake_model, teacher_model, bad, puzzle_payload(), solved())
    assert problem in calls(fake_model)[1][-1].content


def test_an_ambiguous_puzzle_is_written_once_more(client, session_id, fake_model, teacher_model):
    confused = solved(groups=[["Sentinel-1", "Sentinel-2", "PASTIS-R"], ["time series", "TreeSatAI", "crop mapping"],
                              list(GROUPS[1][1])])
    session = make_puzzle(client, session_id, fake_model, teacher_model,
                          puzzle_payload(), confused, puzzle_payload(title="Clearer"), solved())
    assert session["artifacts"][0]["title"] == "Clearer"
    rewrite = calls(fake_model)[2][1].content
    assert "A previous puzzle on this was ambiguous" in rewrite
    assert "grouped Sentinel-1, Sentinel-2, PASTIS-R together" in rewrite


def test_a_puzzle_the_solver_still_misreads_is_kept(client, session_id, fake_model, teacher_model):
    wrong = solved(groups=[["Sentinel-1", "Sentinel-2", "Landsat-8"], list(GROUPS[1][1]), list(GROUPS[2][1])],
                   outsiders=["time series", "SimCLR", "ImageNet"])
    session = make_puzzle(client, session_id, fake_model, teacher_model,
                          puzzle_payload(), wrong, puzzle_payload(title="Second try"), wrong)
    assert session["artifacts"][0]["title"] == "Second try"
    assert len(calls(fake_model)) == 4  # Never a third puzzle.
    assert "picked time series, SimCLR, ImageNet as the terms not in the paper" in calls(fake_model)[2][1].content


def test_a_failed_solver_does_not_block_a_valid_puzzle(client, session_id, fake_model, teacher_model):
    nonsense = {"groups": [["a", "b", "c"]] * 3, "outsiders": ["x", "y", "z"]}
    session = make_puzzle(client, session_id, fake_model, teacher_model, puzzle_payload(), nonsense, nonsense)
    assert len(session["artifacts"]) == 1


def test_a_budget_stop_in_the_solver_is_not_hidden(client, session_id, fake_model, teacher_model):
    session = make_puzzle(client, session_id, fake_model, teacher_model,
                          puzzle_payload(), budget.BudgetExceeded("API budget reached: test."))
    assert session["chat_status"] == "failed"
    assert "API budget reached" in session["chat_error"]


def test_failed_puzzle_keeps_the_chat_working(client, session_id, fake_model, teacher_model):
    bad = puzzle_payload(groups=puzzle_payload()["groups"][:2])
    session = make_puzzle(client, session_id, fake_model, teacher_model, bad, bad)
    assert session["artifacts"] == []
    assert session["chat_status"] == "idle"
    assert "could not be created" in teacher_model.seen[-1][-1].content


def test_selected_puzzle_reaches_the_teacher(client, session_id, fake_model, teacher_model):
    artifact = make_puzzle(client, session_id, fake_model, teacher_model)["artifacts"][0]
    teacher_model.script.append(AIMessage("Think about what the model takes in."))
    context = {"kind": "linkup", "id": artifact["id"]}
    assert send(client, session_id, "A hint?", "r2", context).status_code == 202

    message = teacher_model.seen[-1][-1].content
    selected = json.loads(message.split("<selected_content>\n", 1)[1].split("\n</selected_content>", 1)[0])
    assert selected["topic"] == "The whole paper"
    assert selected["groups"][0]["concept"] == "What TESSERA reads"  # Sorted by level.
    assert [o["term"] for o in selected["outsiders"]] == ["Landsat-8", "SimCLR", "ImageNet"]
    assert "hints before answers" in selected["note"]


def test_mock_mode_makes_a_playable_puzzle(client, session_id, monkeypatch):
    monkeypatch.setenv("PAPER2LEARN_MOCK_LLM", "true")
    send(client, session_id, "Play Linkup")
    [artifact] = view(client, session_id)["artifacts"]
    assert artifact["kind"] == "linkup" and artifact["title"].startswith("[MOCK]")
    assert len(artifact["data"]["outsiders"]) == 3


@pytest.mark.parametrize(
    "change",
    [
        lambda p: p.update(groups=p["groups"][:2]),
        lambda p: p.update(outsiders=p["outsiders"][:2]),
        lambda p: p["groups"][0].update(terms=["Sentinel-1", "Sentinel-2"]),
        lambda p: p["groups"][1].update(level=1),
        lambda p: p["groups"][1].update(level=4),
        lambda p: p["groups"][1].update(concept="WHAT TESSERA READS"),
        lambda p: p["groups"][2]["terms"].__setitem__(0, "sentinel 1"),
        lambda p: p["outsiders"][0].update(term="TreeSatAI"),
        lambda p: p["groups"][0]["terms"].__setitem__(0, "a very long tile name indeed"),
        lambda p: p["groups"][0]["terms"].__setitem__(0, "x" * 29),
        lambda p: p.pop("topic"),
        lambda p: p.update(topic="x" * 81),
    ],
    ids=["two-groups", "two-outsiders", "two-terms", "repeated-level", "level-four", "repeated-concept",
         "repeated-tile", "outsider-in-a-group", "too-many-words", "too-many-characters", "no-topic", "long-topic"],
)
def test_malformed_puzzles_are_rejected(change):
    payload = puzzle_payload()
    change(payload)
    with pytest.raises(ValidationError):
        linkup.LinkupDraft.model_validate(payload)


def test_mistakes_are_always_four_whatever_the_model_says():
    draft = linkup.LinkupDraft.model_validate(puzzle_payload(mistakes_allowed=9))  # Ignored.
    assert linkup.Linkup(**draft.model_dump(), id="lu1").mistakes_allowed == 4


def test_norm():
    assert linkup.norm("Self-\nSupervised") == linkup.norm("self supervised")
    assert linkup.norm("ﬁne-tuning") == "fine tuning"  # The "fi" ligature PDFs produce.


def test_the_mock_passes_its_own_checks():
    linkup.LinkupDraft.model_validate(linkup.mock_linkup().model_dump())


def test_a_puzzle_saved_in_an_older_format_doesnt_break_the_session(client, session_id, fake_model, teacher_model):
    """Puzzles from the earlier 5-group format are skipped, not a crash for the whole page."""
    from app import storage

    session = make_puzzle(client, session_id, fake_model, teacher_model)
    message_id = session["messages"][-1]["id"]
    old = {
        "id": "lu-old", "title": "Old format", "topic": "The whole paper",
        "groups": [{"concept": f"Group {i}", "terms": [f"a{i}", f"b{i}", f"c{i}"], "level": i,
                    "explanation": "", "source_ids": []} for i in range(1, 6)],
        "decoy": {"term": "kriging", "kind": "not_in_paper", "why_tempting": "", "why_not": "", "source_ids": []},
        "mistakes_allowed": 5, "message_id": None,
    }
    with storage.connect() as db:
        db.execute(
            "INSERT INTO artifacts (id, session_id, kind, data, message_id) VALUES (?, ?, 'linkup', ?, ?)",
            ("lu-old", session_id, json.dumps(old), message_id),
        )

    response = client.get(f"/sessions/{session_id}")
    assert response.status_code == 200
    assert [a["title"] for a in response.json()["artifacts"]] == ["TESSERA in three groups"]
    assert client.get(f"/sessions/{session_id}/artifacts/lu-old").status_code == 404
    # The teacher can still be asked about the current puzzle.
    teacher_model.script.append(AIMessage("A hint."))
    current = response.json()["artifacts"][0]["id"]
    assert send(client, session_id, "Hint?", "r2", {"kind": "linkup", "id": current}).status_code == 202
