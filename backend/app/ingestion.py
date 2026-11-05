"""Validate an uploaded PDF and extract page-indexed passages."""

import io
import os
import re
import textwrap

from pypdf import PdfReader

from .schemas import Passage

MAX_BYTES = 20 * 1024 * 1024
MAX_PAGES = 30
PASSAGE_CHARS = 900
MIN_PAGE_CHARS = 40
MAX_UNREADABLE_PAGE_SHARE = 0.25
CHARS_PER_TOKEN = 3.5  # Deliberately cautious; dense scientific text tokenizes poorly.


class PaperRejected(Exception):
    """The upload cannot be used. The message is written for the learner."""


def extract_passages(data: bytes) -> tuple[int, list[Passage]]:
    """Return (page_count, passages), or raise PaperRejected."""
    if len(data) > MAX_BYTES:
        raise PaperRejected("This PDF is larger than the 20 MB limit.")
    if not data.lstrip()[:5] == b"%PDF-":
        raise PaperRejected("This file is not a PDF.")

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise PaperRejected("This PDF is password protected. Upload an unlocked copy.")
        page_count = len(reader.pages)
        if page_count > MAX_PAGES:
            raise PaperRejected(
                f"This PDF has {page_count} pages; the limit is {MAX_PAGES}. "
                "Upload a shorter version rather than a partial reading."
            )
        page_texts = [(page.extract_text() or "").replace("\x00", "") for page in reader.pages]
    except PaperRejected:
        raise
    except Exception as exc:
        raise PaperRejected("This PDF could not be read. It may be damaged.") from exc

    unreadable = sum(len(text.strip()) < MIN_PAGE_CHARS for text in page_texts)
    if page_count == 0 or unreadable > page_count * MAX_UNREADABLE_PAGE_SHARE:
        raise PaperRejected(
            f"No readable text was found on {unreadable} of {page_count} pages. "
            "It looks scanned; upload a PDF with selectable text."
        )

    passages = [
        Passage(id=f"p{page}-{index}", page=page, text=chunk)
        for page, text in enumerate(page_texts, start=1)
        for index, chunk in enumerate(split_page(text), start=1)
    ]

    max_tokens = int(os.getenv("PAPER2LEARN_MAX_INPUT_TOKENS", "120000"))
    estimated_tokens = int(sum(len(p.text) for p in passages) / CHARS_PER_TOKEN)
    if estimated_tokens > max_tokens:
        raise PaperRejected(
            f"This paper is about {estimated_tokens:,} tokens; the limit is "
            f"{max_tokens:,}. Upload a shorter version rather than a partial reading."
        )
    return page_count, passages


def split_page(text: str) -> list[str]:
    """Pack a page's sentences into passages, keeping all of its words."""
    text = re.sub(r"([a-z])-\n([a-z])", r"\1\2", text)  # Rejoin line-broken words.
    text = re.sub(r"\s+", " ", text).strip()
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9(\[])", text)

    chunks: list[str] = []
    current = ""
    for sentence in sentences:
        # Tables and reference lists can run far past one sentence-sized piece.
        for piece in textwrap.wrap(sentence, PASSAGE_CHARS, break_long_words=False):
            if current and len(current) + len(piece) + 1 > PASSAGE_CHARS:
                chunks.append(current)
                current = piece
            else:
                current = f"{current} {piece}".strip()
    if current:
        chunks.append(current)
    return chunks
