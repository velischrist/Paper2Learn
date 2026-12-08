"""Free checks for repeatable team input preparation; no external downloads."""

import hashlib
import io

import pytest
from reportlab.pdfgen.canvas import Canvas

from app import ingestion
from evals import pilot
from evals.__main__ import prepare
from evals.common import digest, read, write


def pdf_bytes(pages=1):
    output = io.BytesIO()
    canvas = Canvas(output)
    for _ in range(pages):
        canvas.drawString(40, 700, "A synthetic research paper with enough readable text for extraction testing.")
        canvas.showPage()
    canvas.save()
    return output.getvalue()


def test_offline_page_limit_is_explicit_and_restored(tmp_path):
    pdf = tmp_path / "paper.pdf"
    pdf.write_bytes(pdf_bytes(2))
    original = ingestion.MAX_PAGES
    with pytest.raises(ingestion.PaperRejected, match="limit is 1"):
        prepare(pdf, tmp_path / "rejected", "sample", max_pages=1)
    assert ingestion.MAX_PAGES == original
    prepare(pdf, tmp_path / "accepted", "sample", max_pages=2)
    assert read(tmp_path / "accepted/paper.json")["page_count"] == 2
    assert ingestion.MAX_PAGES == original


def test_download_cache_and_extraction_integrity(tmp_path, monkeypatch):
    shared, local = tmp_path / "pilot", tmp_path / "local"
    data = pdf_bytes()
    source = {"id": "sample", "pdf_url": "https://example.invalid/paper.pdf",
              "sha256": hashlib.sha256(data).hexdigest(), "pages": 1}
    write(shared / "sources.json", {"papers": [source]})
    write(shared / "cases.json", {"fixture": False, "cases": [
        {"id": "sample-mechanism", "paper": "../local/pilot/sample/paper.json",
         "background": "A new reader", "objective": "Explain the mechanism."}]})
    monkeypatch.setattr(pilot, "urlopen", lambda *args, **kwargs: io.BytesIO(data))
    pilot.prepare_pilot(shared, local)
    pdf = local / "pdfs/sample.pdf"
    assert pdf.read_bytes() == data
    paper_path = local / "pilot/sample/paper.json"
    original = paper_path.read_bytes()
    source["passages_sha256"] = digest(read(paper_path)["passages"])
    write(shared / "sources.json", {"papers": [source]})
    monkeypatch.setattr(pilot, "urlopen", lambda *args, **kwargs: pytest.fail("Cached PDFs must not download again"))
    pilot.prepare_pilot(shared, local)
    assert paper_path.read_bytes() == original
    paper = read(paper_path)
    paper["passages"][0]["text"] = "Changed evidence"
    write(paper_path, paper)
    with pytest.raises(ValueError, match="extracted passages differ"):
        pilot.prepare_pilot(shared, local)
    pdf.write_bytes(b"not the expected paper")
    with pytest.raises(ValueError, match="checksum mismatch"):
        pilot.prepare_pilot(shared, local)
