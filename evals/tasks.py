"""Export dataset cases into ordinary Harbor tasks and job configurations."""

import hashlib
import os
import subprocess
from functools import lru_cache
from importlib import metadata
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, model_validator

from . import BACKEND, ROOT
from .common import Case, load_dataset, write

DEFAULT_EVAL_MODEL = "anthropic/claude-sonnet-5.5"


@lru_cache
def generator_hash() -> str:
    paths = [p for p in (BACKEND / "app").rglob("*") if p.suffix in {".py", ".md", ".js", ".css", ".woff2"}]
    paths += list((ROOT / "evals/prompts").glob("*.txt"))
    paths += [ROOT / "evals/adapter.py", ROOT / "evals/common.py", BACKEND / "uv.lock"]
    checksum = hashlib.sha256()
    for path in sorted(paths):
        checksum.update(str(path.relative_to(ROOT)).encode())
        checksum.update(path.read_bytes())
    return checksum.hexdigest()


class TaskSpec(BaseModel):
    kind: Literal["quiz", "visual"]
    case: Case
    demo: bool = False
    oracle: bool = False
    generator_model: str
    judge_model: str
    fallback_model: str
    generator_hash: str
    evaluation_hash: str = ""  # Old exports must be explicitly re-exported/regraded.
    budget_dir: str = ""

    @model_validator(mode="after")
    def oracle_is_free(self):
        if self.oracle and (not self.demo or self.budget_dir or
                            {self.generator_model, self.judge_model, self.fallback_model} != {"demo"}):
            raise ValueError("Oracle tasks must use free fixture mode, demo models, and no budget ledger.")
        return self


def shared_budget_dir() -> Path:
    configured = Path(os.getenv("PAPER2LEARN_DATA_DIR") or BACKEND / "data")
    return (configured if configured.is_absolute() else BACKEND / configured).resolve()


def export(dataset: Path, output: Path, demo: bool = False, task: str = "both",
           quiz_model: str | None = None, visual_model: str | None = None,
           judge_model: str | None = None, *, oracle: bool = False) -> None:
    from app import budget, models
    from harbor.models.job.config import JobConfig
    from harbor.models.task.task import Task
    from .protocol import identity

    if oracle:
        from .oracle import DATASET
        if dataset.resolve() != DATASET.resolve() or not demo or any((quiz_model, visual_model, judge_model)):
            raise ValueError("Use the oracle command with its fixed dataset and no model overrides.")
    data = load_dataset(dataset, demo=demo)
    output = output.resolve()
    if output.exists():
        raise ValueError("Choose a new export directory; Harbor locks exported task inputs for reproducibility.")
    fallback = "demo" if demo else DEFAULT_EVAL_MODEL
    judge_model = "demo" if demo else judge_model or DEFAULT_EVAL_MODEL
    ledger = shared_budget_dir()
    if not demo:
        os.environ["PAPER2LEARN_DATA_DIR"] = str(ledger)
        budget.status()  # Initialize the SAME app ledger, never a per-trial copy.
    model_names = {"quiz": quiz_model or DEFAULT_EVAL_MODEL,
                   "visual": visual_model or DEFAULT_EVAL_MODEL}
    kinds = ["quiz", "visual"] if task == "both" else [task]
    revision = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True)
    write(output / "provenance.json", {
        "repository_revision": revision.stdout.strip() if revision.returncode == 0 else None,
        "generator_hash": generator_hash(),
        "harbor_version": metadata.version("harbor"),
        "evaluation_protocol": identity(),
        "oracle": oracle,
    })
    for kind in kinds:
        model = "demo" if demo else model_names[kind]
        for case in data.cases:
            directory = output / "tasks" / kind / case.id
            spec = TaskSpec(kind=kind, case=case, demo=demo, oracle=oracle, generator_model=model,
                            judge_model=judge_model, fallback_model=fallback,
                            generator_hash=generator_hash(), evaluation_hash=identity()["sha256"],
                            budget_dir="" if demo else str(ledger))
            generator_input = spec.model_dump(mode="json")
            generator_input["case"].pop("reference", None)
            # Harbor passes this text only to our adapter; it constructs the
            # same prompts as before. Evaluator reference notes stay in tests/.
            write(directory / "instruction.md", generator_input)
            write(directory / "tests/case.json", spec.model_dump(mode="json"))
            (directory / "environment").mkdir(parents=True)
            (directory / "environment/Dockerfile").write_text(
                "FROM python:3.13-slim\nRUN mkdir -p /app/output\nWORKDIR /app\n")
            (directory / "tests/test.sh").write_text(
                "#!/bin/sh\necho 'Use the exported job config: this task requires evals.harbor:ArtifactVerifier.' >&2\nexit 1\n")
            (directory / "task.toml").write_text(
                'version = "1.0"\nartifacts = ["/app/output/result.json"]\n\n'
                '[metadata]\nbenchmark = "paper2learn"\n'
                f'kind = "{kind}"\ndemo = {str(demo).lower()}\n\n'
                '[agent]\ntimeout_sec = 2000.0\n\n'
                '[environment]\nbuild_timeout_sec = 600.0\ncpus = 1\nmemory_mb = 512\n\n'
                '[verifier]\ntimeout_sec = 500.0\nenvironment_mode = "separate"\n')
            Task(directory)  # Validate with the pinned Harbor release.
        config = JobConfig.model_validate({
            "job_name": f"{output.name}-{kind}",
            "jobs_dir": str(output / "jobs"), "n_attempts": 1, "n_concurrent_trials": 1,
            "retry": {"max_retries": 0}, "environment": {"type": "docker", "delete": True},
            "verifier": {"import_path": "evals.harbor:ArtifactVerifier"},
            "agents": [
                {"import_path": f"evals.harbor:{agent}", "model_name": model, "skip_model_parsing": True}
                for agent in (("OracleAgent",) if oracle else ("Paper2LearnAgent", "BaselineAgent"))
            ],
            "datasets": [{"path": str(output / "tasks" / kind)}],
        })
        write(output / f"{kind}.json", config.model_dump(mode="json"))
        print(f"Exported {kind}: {len(data.cases)} cases × {len(config.agents)} agents. Run with Harbor --config {output / (kind + '.json')}")
