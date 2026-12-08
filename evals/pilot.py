"""Download and prepare the shared pilot inputs. Never calls a model or Harbor."""

import hashlib
from pathlib import Path
from urllib.request import Request, urlopen

from . import ROOT
from .__main__ import prepare
from .common import digest, load_dataset, read, write

PILOT = ROOT / "evals/datasets/pilot"
LOCAL = ROOT / "evals/datasets/local"


def prepare_pilot(pilot: Path = PILOT, local: Path = LOCAL) -> None:
    for source in read(pilot / "sources.json")["papers"]:
        pdf = local / "pdfs" / f"{source['id']}.pdf"
        if pdf.exists():
            data = pdf.read_bytes()
        else:
            request = Request(source["pdf_url"], headers={"User-Agent": "Paper2Learn-eval-input-preparation/1.0"})
            with urlopen(request, timeout=60) as response:
                data = response.read(20 * 1024 * 1024 + 1)
        if not data.startswith(b"%PDF-") or hashlib.sha256(data).hexdigest() != source["sha256"]:
            raise ValueError(f"{source['id']}: PDF checksum mismatch. Preserve the pinned version; inspect the source before updating the manifest.")
        if not pdf.exists():
            pdf.parent.mkdir(parents=True, exist_ok=True)
            pdf.write_bytes(data)

        destination = local / "pilot" / source["id"]
        paper_file = destination / "paper.json"
        if not destination.exists():
            prepare(pdf, destination, source["id"], max_pages=100)
            paper = read(paper_file)
            # Artifact generators consume passages, not this path. Keep stored
            # identity portable across teammates' checkouts and OS usernames.
            paper["file_path"] = f"evals/datasets/local/pdfs/{source['id']}.pdf"
            write(paper_file, paper)
        paper = read(paper_file)
        if paper["page_count"] != source["pages"]:
            raise ValueError(f"{source['id']}: unexpected page count.")
        if "passages_sha256" in source:
            if digest(paper["passages"]) != source["passages_sha256"]:
                raise ValueError(f"{source['id']}: extracted passages differ from the pinned dataset. Use the locked backend dependencies and regenerate its local paper directory.")
        # Replace the generic prepare templates with the team's tracked cases.
        cases = [dict(c, paper="paper.json") for c in read(pilot / "cases.json")["cases"]
                 if c["id"].startswith(source["id"] + "-")]
        write(destination / "cases.json", {"fixture": False, "cases": cases})
        print(f"Verified {source['id']}: {paper['page_count']} pages, {len(paper['passages'])} passages, {len(cases)} cases.")
    dataset = load_dataset(pilot / "cases.json")
    print(f"Ready: {len(dataset.cases)} cases at {pilot / 'cases.json'}. No model calls made.")


if __name__ == "__main__":
    prepare_pilot()
