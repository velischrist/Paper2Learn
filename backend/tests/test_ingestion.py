import pytest

from app import ingestion
from app.ingestion import PaperRejected, extract_passages, split_page
from tests.conftest import SENTENCE, make_pdf


def test_passages_keep_their_physical_pages():
    page_count, passages = extract_passages(make_pdf([SENTENCE, SENTENCE, SENTENCE]))
    assert page_count == 3
    assert [(p.id, p.page) for p in passages] == [("p1-1", 1), ("p2-1", 2), ("p3-1", 3)]
    assert SENTENCE in passages[0].text


def test_splitting_keeps_every_word_and_respects_the_size_limit():
    text = " ".join(f"Sentence number {n} ends here." for n in range(200))
    text += " " + "word " * 500  # A long run with no sentence punctuation.
    chunks = split_page(text)
    assert " ".join(chunks).split() == text.split()
    assert all(len(chunk) <= ingestion.PASSAGE_CHARS for chunk in chunks)


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"not a pdf at all", "not a PDF"),
        (b"%PDF-1.7 broken", "could not be read"),
        (make_pdf(["", "", ""]), "scanned"),
        (make_pdf([SENTENCE] * 31), "limit is 30"),
        (b"%PDF-" + b"0" * ingestion.MAX_BYTES, "20 MB"),
    ],
)
def test_unusable_uploads_are_rejected_with_a_reason(data, message):
    with pytest.raises(PaperRejected, match=message):
        extract_passages(data)


def test_paper_over_the_context_budget_is_rejected_not_truncated(monkeypatch):
    monkeypatch.setenv("PAPER2LEARN_MAX_INPUT_TOKENS", "5")
    with pytest.raises(PaperRejected, match="rather than a partial reading"):
        extract_passages(make_pdf([SENTENCE]))
