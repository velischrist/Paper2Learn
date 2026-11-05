import pytest
from pydantic import ValidationError

from app import models, storage
from app.schemas import Guide
from tests.conftest import valid_guide_payload


def upload(client, pdf: bytes, background: str = ""):
    return client.post(
        "/sessions",
        files={"file": ("paper.pdf", pdf, "application/pdf")},
        data={"background": background},
    )


def test_upload_creates_a_guide_that_survives_a_restart(client, paper_pdf, fake_model):
    responses, calls = fake_model
    responses.append(valid_guide_payload())

    created = upload(client, paper_pdf, "I studied biology")
    assert created.status_code == 201
    session_id = created.json()["id"]

    session = client.get(f"/sessions/{session_id}").json()
    assert session["status"] == "ready"
    assert session["mock"] is False
    assert session["guide"]["paper_title"] == "A Paper"
    assert "I studied biology" in calls[0][1].content
    assert "[p2-1] (page 2)" in calls[0][1].content

    storage.init()  # What a restarted server runs; finished work must be untouched.
    assert client.get(f"/sessions/{session_id}").json()["guide"] == session["guide"]


def test_invalid_output_gets_exactly_one_repair(client, paper_pdf, fake_model):
    responses, calls = fake_model
    responses += [{"paper_title": "Missing everything else"}, valid_guide_payload()]

    session_id = upload(client, paper_pdf).json()["id"]

    assert client.get(f"/sessions/{session_id}").json()["status"] == "ready"
    assert len(calls) == 2
    assert "summary" in calls[1][-1].content


def test_output_still_invalid_after_repair_fails_clearly(client, paper_pdf, fake_model):
    responses, calls = fake_model
    responses += [{}, {}, valid_guide_payload()]

    session = client.get(f"/sessions/{upload(client, paper_pdf).json()['id']}").json()

    assert session["status"] == "failed"
    assert "repair" in session["error"]
    assert session["guide"] is None
    assert len(calls) == 2


def test_guide_without_citations_is_accepted():
    payload = valid_guide_payload()
    for section in ("summary", "argument_nodes", "limitations"):
        for item in payload[section]:
            item["source_ids"] = []
    payload["glossary"][0]["origin"] = "paper"
    Guide.model_validate(payload)


def test_unknown_citations_are_dropped_without_a_repair(client, paper_pdf, fake_model):
    responses, calls = fake_model
    payload = valid_guide_payload()
    payload["summary"][0]["source_ids"] = ["p1-1", "p99-1"]
    responses.append(payload)

    session = client.get(f"/sessions/{upload(client, paper_pdf).json()['id']}").json()

    assert session["status"] == "ready"
    assert len(calls) == 1
    assert session["guide"]["summary"][0]["source_ids"] == ["p1-1"]


def test_failed_session_can_retry(client, paper_pdf, fake_model):
    responses, _ = fake_model
    error = RuntimeError("secret upstream detail")
    error.status_code = 402
    responses += [error, valid_guide_payload()]

    session_id = upload(client, paper_pdf).json()["id"]
    failed = client.get(f"/sessions/{session_id}").json()
    assert failed["status"] == "failed"
    assert "credits" in failed["error"]
    assert "secret" not in failed["error"]

    assert client.post(f"/sessions/{session_id}/retry").status_code == 202
    assert client.get(f"/sessions/{session_id}").json()["status"] == "ready"


def test_ready_session_cannot_regenerate(client, paper_pdf, fake_model):
    responses, _ = fake_model
    responses.append(valid_guide_payload())
    session_id = upload(client, paper_pdf).json()["id"]
    assert client.post(f"/sessions/{session_id}/retry").status_code == 409


def test_unfinished_work_is_marked_interrupted_on_startup(client, paper_pdf, fake_model):
    responses, _ = fake_model
    responses.append(valid_guide_payload())
    session_id = upload(client, paper_pdf).json()["id"]
    with storage.connect() as db:
        db.execute("UPDATE sessions SET status = 'preparing', guide = NULL")

    storage.init()

    session = client.get(f"/sessions/{session_id}").json()
    assert session["status"] == "interrupted"
    assert "restarted" in session["error"]


def test_late_result_cannot_overwrite_an_interrupted_session(client, paper_pdf, fake_model):
    responses, _ = fake_model
    responses.append(valid_guide_payload())
    session_id = upload(client, paper_pdf).json()["id"]
    guide = storage.get_session(session_id).guide
    with storage.connect() as db:
        db.execute("UPDATE sessions SET status = 'preparing', guide = NULL")
    storage.init()

    storage.save_guide(session_id, guide)
    storage.fail_session(session_id, "late failure")

    session = client.get(f"/sessions/{session_id}").json()
    assert session["status"] == "interrupted"
    assert session["guide"] is None
    assert "restarted" in session["error"]


def test_sources_resolve_only_within_their_own_session(client, paper_pdf, fake_model):
    responses, _ = fake_model
    responses.append(valid_guide_payload())
    session_id = upload(client, paper_pdf).json()["id"]

    source = client.get(f"/sessions/{session_id}/sources/p2-1")
    assert source.status_code == 200
    assert source.json()["page"] == 2
    assert "Sparse attention" in source.json()["text"]

    assert client.get(f"/sessions/{session_id}/sources/p99-1").status_code == 404
    assert client.get("/sessions/unknown/sources/p1-1").status_code == 404


def test_rejected_upload_saves_nothing(client):
    response = upload(client, b"not a pdf")
    assert response.status_code == 422
    assert "not a PDF" in response.json()["detail"]
    assert not list((storage.data_dir() / "uploads").iterdir())


def test_missing_configuration_is_reported_before_upload(client, paper_pdf, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY")
    response = upload(client, paper_pdf)
    assert response.status_code == 503
    assert "OPENROUTER_API_KEY" in response.json()["detail"]


def test_mock_mode_is_labelled_and_needs_no_key(client, paper_pdf, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY")
    monkeypatch.setenv("PAPER2LEARN_MOCK_LLM", "true")

    session = client.get(f"/sessions/{upload(client, paper_pdf).json()['id']}").json()

    assert session["status"] == "ready"
    assert session["mock"] is True
    assert session["guide"]["paper_title"].startswith("[MOCK]")


@pytest.mark.parametrize(
    ("text", "expected"),
    [('{"a": 1}', {"a": 1}), ('{"a": ', {}), ("[1]", {}), ("", {})],
    ids=["object", "cut-off", "not-an-object", "empty"],
)
def test_model_replies_are_parsed_without_raising(text, expected):
    assert models.parse_json_object(text) == expected


@pytest.mark.parametrize(
    "change",
    [
        lambda g: g["argument_edges"].append({"source": "n0", "target": "n9", "label": "x"}),
        lambda g: g["argument_edges"].append({"source": "n3", "target": "n0", "label": "x"}),
        lambda g: g["argument_edges"].append(dict(g["argument_edges"][0])),
        lambda g: g["argument_nodes"].__setitem__(1, {**g["argument_nodes"][0]}),
        lambda g: g["argument_nodes"].append(
            {"id": "n8", "label": "Alone", "detail": "D", "source_ids": ["p1-1"]}
        ),
        lambda g: g.update(glossary=g["glossary"][:4]),
    ],
    ids=[
        "unknown-node",
        "cycle",
        "repeated-edge",
        "repeated-node",
        "unconnected-node",
        "too-few-terms",
    ],
)
def test_malformed_guides_are_rejected(change):
    payload = valid_guide_payload()
    change(payload)
    with pytest.raises(ValidationError):
        Guide.model_validate(payload)
