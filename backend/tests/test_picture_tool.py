import json
from io import BytesIO

import pytest
from langchain_core.messages import AIMessage
from PIL import Image, ImageDraw
from pydantic import ValidationError

from app import budget, models, storage
from app.tools import picture
from tests.conftest import make_pdf, named_tool_call, valid_guide_payload


def concept_payload(**changes) -> dict:
    def part(part_id, name, obj, clue):
        return {"id": part_id, "name": name, "what_it_is": f"What {name} is.",
                "contribution": f"Without {name}, it breaks.", "clue": clue,
                "depicted_as": obj, "source_ids": ["p1-1"]}

    return {
        "title": "How BM25 ranks",
        "caption": "A score adds up how rare and how frequent each query word is.",
        "metaphor": "A librarian weighs each requested word on a scale.",
        "style": "storybook watercolor",
        "scene": "On the left the librarian with a list, in the middle the brass scale, "
                 "on the right the tall stack of books.",
        "parts": [
            part("query", "Query words", "the librarian with a list", "I hold what the reader asked for."),
            part("idf", "Rarity", "the brass scale", "I weigh rare things more than common ones."),
            part("score", "Score $s$", "the tall stack of books", "I am the order everything ends up in."),
        ],
        **changes,
    }


def boxes(**changes) -> dict:
    spots = {"query": [200, 50, 800, 300], "idf": [300, 380, 700, 620], "score": [100, 700, 900, 950]}
    hotspots = [{"id": key, "found": True, "box_2d": value} for key, value in spots.items()]
    for key, value in changes.items():
        for spot in hotspots:
            if spot["id"] == key:
                spot.update(value)
    return {"hotspots": hotspots, "visible_text": ""}


def painting(width=1344, height=768) -> bytes:
    image = Image.new("RGB", (width, height), "#dbe9f4")
    ImageDraw.Draw(image).ellipse([100, 100, 500, 500], fill="#5b8fc9")
    out = BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


@pytest.fixture
def session_id(client, fake_model):
    fake_model[0].append(valid_guide_payload())
    pdf = make_pdf(["Sparse attention reduces memory use on long documents everywhere."])
    created = client.post("/sessions", files={"file": ("paper.pdf", pdf, "application/pdf")})
    return created.json()["id"]


@pytest.fixture
def painter(monkeypatch):
    """Fake image and vision calls. Queue results; an exception in a queue is raised."""
    queues = {"paintings": [], "boxes": [], "prompts": [], "vision": [], "models": []}

    def generate_image(prompt, model_name, aspect_ratio="16:9"):
        queues["prompts"].append(prompt)
        queues["models"].append(("image", model_name))
        result = queues["paintings"].pop(0) if queues["paintings"] else painting()
        if isinstance(result, Exception):
            raise result
        return result, "image/png"

    def vision_structured_call(schema, messages, model_name):
        queues["vision"].append(messages)
        queues["models"].append(("vision", model_name))
        result = queues["boxes"].pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(models, "generate_image", generate_image)
    monkeypatch.setattr(models, "vision_structured_call", vision_structured_call)
    return queues


class HTTPError(Exception):
    def __init__(self, status_code):
        super().__init__(f"HTTP {status_code}")
        self.status_code = status_code


def send(client, session_id, content="Show the big picture", request_id="r1", context=None):
    return client.post(
        f"/sessions/{session_id}/messages",
        json={"content": content, "request_id": request_id, "context": context},
    )


def view(client, session_id):
    return client.get(f"/sessions/{session_id}").json()


def make_picture(client, session_id, fake_model, teacher_model, painter, concepts=None, spots=None):
    fake_model[0].extend(concepts or [concept_payload()])
    painter["boxes"].extend(spots or [boxes()])
    teacher_model.script += [
        named_tool_call("create_big_picture", {"idea": "the overall method"}),
        AIMessage("Explore the painting."),
    ]
    send(client, session_id)
    return view(client, session_id)


def selected_payload(message):
    return json.loads(message.split("<selected_content>\n", 1)[1].split("\n</selected_content>", 1)[0])


def test_tool_paints_locates_and_saves_a_picture(client, session_id, fake_model, teacher_model, painter):
    session = make_picture(client, session_id, fake_model, teacher_model, painter)

    [artifact] = session["artifacts"]
    assert artifact["kind"] == "picture"
    assert artifact["message_id"] == session["messages"][-1]["id"]
    data = artifact["data"]
    assert data["metaphor"].startswith("A librarian")
    assert (data["width"], data["height"]) == (1344, 768)
    query = data["parts"][0]
    assert query["depicted_as"] == "the librarian with a list"
    assert query["box"] == pytest.approx({"left": 0.05, "top": 0.2, "width": 0.25, "height": 0.6})

    # The concept request, the painter's prompt and the vision request.
    assert "Which big idea, and what this learner needs from it: the overall method" in fake_model[1][-1][1].content
    [prompt] = painter["prompts"]
    assert prompt.startswith("storybook watercolor illustration. On the left the librarian")
    assert ("must clearly show each of these: the librarian with a list; the brass scale; "
            "the tall stack of books.") in prompt
    assert "Absolutely no text" in prompt
    text, image = painter["vision"][0][1].content
    assert "- idf: the brass scale" in text["text"]
    assert image["image_url"]["url"].startswith("data:image/webp;base64,")

    receipt = teacher_model.seen[-1][-1].content
    assert "A librarian weighs each requested word" in receipt
    assert "Rarity (painted as the brass scale)" in receipt


def test_the_painting_is_served_as_a_small_webp(client, session_id, fake_model, teacher_model, painter):
    painter["paintings"].append(painting(3642, 2048))
    artifact = make_picture(client, session_id, fake_model, teacher_model, painter)["artifacts"][0]

    response = client.get(f"/sessions/{session_id}/artifacts/{artifact['id']}/file")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/webp"
    assert "immutable" in response.headers["cache-control"]
    with Image.open(BytesIO(response.content)) as image:
        assert image.size == (1600, 900)
    assert (artifact["data"]["width"], artifact["data"]["height"]) == (1600, 900)

    assert client.get(f"/sessions/{session_id}/artifacts/nope/file").status_code == 404
    fake_model[0].append(valid_guide_payload())
    other = client.post("/sessions", files={"file": ("p.pdf", make_pdf(["Sparse attention reduces memory use on long documents everywhere."]), "application/pdf")})
    assert other.status_code == 201, other.text
    assert client.get(f"/sessions/{other.json()["id"]}/artifacts/{artifact['id']}/file").status_code == 404


def test_each_step_uses_its_setting(client, session_id, fake_model, teacher_model, painter, monkeypatch):
    monkeypatch.setenv("OPENROUTER_IMAGE_MODEL", "test/painter")
    monkeypatch.setenv("OPENROUTER_VISION_MODEL", "test/eyes")
    seen = []
    monkeypatch.setattr(models, "visual_model_name", lambda: seen.append("visual") or "test/visual")
    make_picture(client, session_id, fake_model, teacher_model, painter)
    assert seen == ["visual"]
    assert painter["models"] == [("image", "test/painter"), ("vision", "test/eyes")]


def test_teacher_is_told_when_to_use_it(client, session_id, fake_model, teacher_model, painter):
    make_picture(client, session_id, fake_model, teacher_model, painter)
    system = teacher_model.seen[-1][0].content
    assert "create_big_picture" in system and "create_equation_explainer" in system
    # The learner's words decide, even after the teacher offered a visual.
    assert "When the learner asks for a big picture" in system
    assert "even if you offered something else just before" in system
    # The painting teaches; the chat only hands over.
    assert "short handoff of about 60 words at most" in system
    assert "Don't explain the idea or the metaphor" in system


def test_hyphenated_and_long_ids_are_tidied_without_a_repair(client, session_id, fake_model, teacher_model, painter):
    concept = concept_payload()
    concept["parts"][0]["id"] = "Query-Words"
    concept["parts"][1]["id"] = "inverse_document_frequency_weight"
    spots = boxes()
    spots["hotspots"][0]["id"] = "query_words"
    spots["hotspots"][1]["id"] = "inverse_document_frequen"
    session = make_picture(client, session_id, fake_model, teacher_model, painter, [concept], [spots])

    assert [p["id"] for p in session["artifacts"][0]["data"]["parts"]] == ["query_words", "inverse_document_frequen", "score"]
    assert len(fake_model[1]) == 2  # The guide and one concept call: no repair.


@pytest.mark.parametrize(
    "change, problem",
    [
        (lambda c: c.update(scene=c["scene"].replace("the brass scale", "the brass scale beside eight lamps")), "counts"),
        (lambda c: c["parts"][1].update(depicted_as="the jar labelled with names"), "written text"),
        (lambda c: c.update(scene=c["scene"] + " A sign reading BM25 hangs above."), "written text"),
        (lambda c: c["parts"][1].update(clue="I am the Rarity of a word."), "gives away"),
    ],
    ids=["counts", "labelled-object", "asks-for-text", "clue-names-it"],
)
def test_concept_problems_get_one_repair(client, session_id, fake_model, teacher_model, painter, change, problem):
    bad = concept_payload()
    change(bad)
    session = make_picture(client, session_id, fake_model, teacher_model, painter, [bad, concept_payload()])
    assert len(session["artifacts"]) == 1
    assert problem in fake_model[1][-1][-1].content


def test_uncited_part_gets_one_repair(client, session_id, fake_model, teacher_model, painter):
    uncited = concept_payload()
    uncited["parts"][1]["source_ids"] = ["p99-9"]  # Unknown IDs are dropped first.
    make_picture(client, session_id, fake_model, teacher_model, painter, [uncited, concept_payload()])
    assert "Missing: ['idf']" in fake_model[1][-1][-1].content


def test_bad_boxes_get_one_repair(client, session_id, fake_model, teacher_model, painter):
    bad = boxes(idf={"box_2d": [700, 620, 300, 380]}, score={"box_2d": [0, 0, 1000, 1000]})
    session = make_picture(client, session_id, fake_model, teacher_model, painter, spots=[bad, boxes()])
    assert len(session["artifacts"]) == 1
    repair = painter["vision"][-1][-1].content
    assert "'idf': box_2d must be" in repair and "'score': the box covers most" in repair


def test_boxes_still_bad_after_a_repair_keep_the_chat_working(client, session_id, fake_model, teacher_model, painter):
    bad = boxes(idf={"box_2d": [1, 2, 3]})
    session = make_picture(client, session_id, fake_model, teacher_model, painter, spots=[bad, bad])
    assert session["artifacts"] == []
    assert session["chat_status"] == "idle"
    assert "couldn't be found in the painting" in teacher_model.seen[-1][-1].content


def test_a_missing_object_gets_one_repaint(client, session_id, fake_model, teacher_model, painter):
    missing = boxes(idf={"found": False})
    session = make_picture(client, session_id, fake_model, teacher_model, painter, spots=[missing, boxes()])
    assert len(session["artifacts"]) == 1
    assert len(painter["prompts"]) == 2
    assert "Make sure these are large and clearly visible: the brass scale." in painter["prompts"][1]


def test_an_object_missing_after_the_repaint_fails_politely(client, session_id, fake_model, teacher_model, painter):
    missing = boxes(idf={"found": False})
    session = make_picture(client, session_id, fake_model, teacher_model, painter, spots=[missing, missing])
    assert session["artifacts"] == []
    assert "The painting left out Rarity" in teacher_model.seen[-1][-1].content
    assert len(painter["prompts"]) == 2  # Never a third painting.


def test_writing_in_the_painting_gets_one_repaint_then_is_tolerated(client, session_id, fake_model, teacher_model, painter):
    written = {**boxes(), "visible_text": "BM25"}
    session = make_picture(client, session_id, fake_model, teacher_model, painter, spots=[written, written])
    assert len(session["artifacts"]) == 1
    assert "Leave out all writing." in painter["prompts"][1]


@pytest.mark.parametrize(
    "step, setting",
    [("paintings", "OPENROUTER_IMAGE_MODEL"), ("boxes", "OPENROUTER_VISION_MODEL")],
)
def test_an_unusable_model_names_its_setting(client, session_id, fake_model, teacher_model, painter, step, setting):
    painter[step].insert(0, HTTPError(404))
    session = make_picture(client, session_id, fake_model, teacher_model, painter)
    assert session["artifacts"] == []
    assert f"Set {setting} in backend/.env" in teacher_model.seen[-1][-1].content


def test_a_budget_stop_is_not_hidden(client, session_id, fake_model, teacher_model, painter):
    painter["paintings"].append(budget.BudgetExceeded("API budget reached: test."))
    session = make_picture(client, session_id, fake_model, teacher_model, painter)
    assert session["chat_status"] == "failed"
    assert "API budget reached" in session["chat_error"]


def test_a_blank_painting_is_refused(client, session_id, fake_model, teacher_model, painter):
    out = BytesIO()
    Image.new("RGB", (1344, 768), "white").save(out, "PNG")
    painter["paintings"].append(out.getvalue())
    session = make_picture(client, session_id, fake_model, teacher_model, painter)
    assert session["artifacts"] == []
    assert "returned no usable image" in teacher_model.seen[-1][-1].content


def test_a_failed_turn_removes_its_painting(client, session_id, tmp_path):
    artifact = picture.mock_picture(session_id)
    storage.save_artifact(session_id, artifact)  # Saved, but its turn never finished.
    assert storage.artifact_file(session_id, artifact.id) is not None
    storage.clear_unattached_artifacts(session_id)
    assert storage.artifact_file(session_id, artifact.id) is None


def test_selected_picture_reaches_the_teacher(client, session_id, fake_model, teacher_model, painter):
    artifact = make_picture(client, session_id, fake_model, teacher_model, painter)["artifacts"][0]
    teacher_model.script.append(AIMessage("The scale is the rarity."))
    context = {"kind": "picture", "id": artifact["id"]}
    assert send(client, session_id, "Why a scale?", "r2", context).status_code == 202

    selected = selected_payload(teacher_model.seen[-1][-1].content)
    assert selected["metaphor"].startswith("A librarian")
    assert selected["parts"][1] == {
        "name": "Rarity", "painted_as": "the brass scale",
        "what_it_is": "What Rarity is.", "contribution": "Without Rarity, it breaks.",
    }
    assert "box" not in json.dumps(selected)


def test_mock_mode_makes_a_picture_with_a_painting(client, session_id, monkeypatch):
    monkeypatch.setenv("PAPER2LEARN_MOCK_LLM", "true")
    send(client, session_id, "Show the big picture")
    [artifact] = view(client, session_id)["artifacts"]
    assert artifact["kind"] == "picture" and artifact["title"].startswith("[MOCK]")
    response = client.get(f"/sessions/{session_id}/artifacts/{artifact['id']}/file")
    assert response.status_code == 200 and response.headers["content-type"] == "image/webp"


def test_tidy_id():
    assert picture.tidy_id("Self-Attention") == "self_attention"
    assert picture.tidy_id("3D conv") == "p_3d_conv"
    assert len(picture.tidy_id("a" * 40)) == 24


@pytest.mark.parametrize(
    "box, problem",
    [([0, 0, 1, 1], "tiny"), ([0, 0, 1000, 1000], "most of the image"), ([500, 0, 100, 100], "min below"),
     ([0, 0, 1001, 10], "0 to 1000")],
)
def test_box_problems(box, problem):
    assert problem in picture.box_problem(box)


def test_near_duplicate_boxes_are_refused():
    spots = picture.Hotspots(hotspots=[
        picture.Hotspot(id="a", found=True, box_2d=[100, 100, 500, 500]),
        picture.Hotspot(id="b", found=True, box_2d=[110, 100, 500, 510]),
    ], visible_text="")
    problems, _ = picture.box_problems(spots, ["a", "b"])
    assert "nearly the same box" in problems


def test_concept_rejects_bad_ids_and_too_few_parts():
    with pytest.raises(ValidationError):
        picture.ArtConcept.model_validate(concept_payload(parts=concept_payload()["parts"][:2]))
    duplicate = concept_payload()
    duplicate["parts"][1]["id"] = "query"
    with pytest.raises(ValidationError):
        picture.ArtConcept.model_validate(duplicate)


def test_a_scene_may_say_no_writing_and_describe_objects_in_its_own_words():
    concept = concept_payload(scene="A cosy library with no writing or labels anywhere. "
                                    "A librarian weighs words on scales by tall books.")
    picture.ArtConcept.model_validate(concept)  # Raises if either check is too strict.
