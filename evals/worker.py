"""One generation or verification phase, invoked by Harbor adapters.

No scheduler, resume database, or report implementation lives here. Harbor owns
those. This module just adapts the existing generators/checks to reward.json.
"""

import argparse
import os
from pathlib import Path

from app import models

from . import adapter, judge, render, protocol, oracle
from .checks import check_artifact
from .common import digest, read, write
from .tasks import TaskSpec, generator_hash


def input_hash(spec: TaskSpec) -> str:
    return digest([spec.kind, spec.case.model_dump(exclude={"reference"}), spec.generator_model, spec.generator_hash])


def configure(spec: TaskSpec) -> None:
    if spec.demo:
        return
    ledger = Path(spec.budget_dir)
    if not ledger.is_absolute() or not (ledger / "budget.sqlite3").is_file():
        raise ValueError("The exported shared budget ledger is missing; re-export using the app's existing data directory.")
    os.environ["PAPER2LEARN_DATA_DIR"] = str(ledger)
    os.environ["OPENROUTER_MODEL"] = spec.fallback_model
    if models.mock_enabled():
        raise ValueError("Disable PAPER2LEARN_MOCK_LLM for real evals; export --demo for free fixtures.")
    if error := models.config_error():
        raise ValueError(error)


def demo_result(artifact: dict) -> dict:
    return {"status": "complete", "artifact": artifact,
            "metrics": {"seconds": 0, "calls": 0, "input_tokens": 0, "output_tokens": 0,
                        "confirmed_cost_usd": 0, "uncertain_calls": 0, "reserved_usd": 0,
                        "requested_models": ["demo"], "response_models": ["demo"], "ledger_calls": []}}


def generate(spec: TaskSpec, system: str, output: Path) -> dict:
    check_protocol(spec)
    if (system == "oracle") != spec.oracle:
        raise ValueError("Oracle agent and task mode must match; oracle cannot run paid tasks.")
    if generator_hash() != spec.generator_hash:
        raise ValueError("Generator code/prompts/dependencies changed since export; create a new task export.")
    configure(spec)
    if spec.oracle:
        result = demo_result(oracle.artifact(spec.case, spec.kind))
    else:
        result = demo_result(adapter.demo_artifact(spec.case, spec.kind)) if spec.demo else adapter.tracked(
            lambda: adapter.generate(spec.case, spec.kind, system, spec.generator_model), output)
    result.update(system=system, demo=spec.demo, oracle=spec.oracle, input_hash=input_hash(spec), artifact_hash=digest(result["artifact"]))
    write(output / "result.json", result)
    return result


def check_protocol(spec: TaskSpec) -> None:
    if spec.evaluation_hash != protocol.identity()["sha256"]:
        raise ValueError("Evaluator changed or export predates protocol versioning; create a new export. Regrade saved artifacts with its task directory to avoid mixed evaluations.")


def verify(spec: TaskSpec, generated: dict, output: Path) -> dict:
    check_protocol(spec)
    if generated.get("input_hash") != input_hash(spec) or generated.get("artifact_hash") != digest(generated.get("artifact")):
        raise ValueError("Artifact or case identity changed; refusing to grade mismatched output.")
    dimensions = judge.QUIZ_DIMENSIONS if spec.kind == "quiz" else judge.VISUAL_DIMENSIONS
    # Harbor's native Mean treats absent keys as zero. Explicit zero represents
    # no earned score, NOT a rubric judgment of zero. Flags retain the denominator.
    rewards = {"generated": 0, "valid": 0, "model_match": 0, "judge_evaluated": 0,
               "comparison_eligible": 0, "budget_blocked": int(generated["status"] == "blocked"),
               **{f"score_{d}": 0 for d in dimensions}}
    if spec.kind == "visual":
        rewards.update(render_evaluated=0, render_pass=0)
        for name in render.CHECK_NAMES:
            rewards.update({f"render_{name}_{suffix}": 0 for suffix in ("evaluated", "pass", "not_applicable")})
    details = {"demo": spec.demo, "generation_status": generated["status"], "scores": None,
               "oracle": spec.oracle, "judge_source": "fixed_oracle_fixture" if spec.oracle else "demo_fixture" if spec.demo else "llm",
               "evaluation_protocol": protocol.identity(),
               "rubric": (judge.RUBRICS / f"{spec.kind}.txt").read_text()}
    metrics = generated.get("metrics", {})
    for key in ("calls", "seconds", "confirmed_cost_usd", "uncertain_calls"):
        if metrics.get(key) is not None:
            rewards[f"generation_{key}"] = metrics[key]
    requested = set(metrics.get("requested_models", []))
    observed = set(metrics.get("response_models", []))
    # Conservative exclusion: a fallback or unrecognized actual model is not a
    # matched-model comparison, even when the final artifact is otherwise valid.
    rewards["model_match"] = int(requested == observed == {spec.generator_model})
    if generated["status"] == "complete":
        rewards["generated"] = 1
        known_ids = {p.id for p in spec.case.paper.passages}
        structural = check_artifact(spec.kind, generated["artifact"], known_ids)
        details["structural"] = structural
        rewards["valid"] = int(structural["status"] == "pass")
        if rewards["valid"]:
            if spec.kind == "visual":
                checked = render.check_render(generated["artifact"]["html"], output / "screenshots")
                details["render"] = checked
                rewards["render_evaluated"] = int(checked["status"] != "not_evaluated")
                rewards["render_pass"] = int(checked["status"] == "pass")
                for name, status in checked.get("checks", {}).items():
                    rewards[f"render_{name}_evaluated"] = int(status in {"pass", "fail"})
                    rewards[f"render_{name}_pass"] = int(status == "pass")
                    rewards[f"render_{name}_not_applicable"] = int(status == "not_applicable")
            configure(spec)
            if spec.oracle:
                result = demo_result(oracle.ratings(spec.case, spec.kind))
            else:
                result = demo_result(judge.demo_ratings(spec.kind, spec.case, generated["artifact"])) if spec.demo else adapter.tracked(
                    lambda: judge.evaluate(spec.case, spec.kind, generated["artifact"], spec.judge_model), output / "judge")
            write(output / "judge/result.json", result)
            details["judge_status"] = result["status"]
            details["judge_model"] = spec.judge_model
            if result["status"] == "blocked":
                rewards["budget_blocked"] = 1
            for key in ("calls", "seconds", "confirmed_cost_usd", "uncertain_calls"):
                if result["metrics"].get(key) is not None:
                    rewards[f"judge_{key}"] = result["metrics"][key]
            if result["status"] == "complete":
                try:
                    scores = judge.validate(spec.kind, result["artifact"], spec.case, generated["artifact"])
                    details["scores"] = scores
                    if spec.oracle:
                        rewards["oracle_judge_contract_pass"] = 1
                        details["judge_status"] = "fixture_validated"
                    else:
                        rewards["judge_evaluated"] = 1
                        rewards["comparison_eligible"] = rewards["model_match"]
                    if rewards["comparison_eligible"]:
                        rewards.update({f"score_{name}": score for name, score in scores.items()})
                except judge.InsufficientEvidence as exc:
                    details.update(judge_status="insufficient_evidence", judge_error=str(exc))
                except ValueError as exc:
                    details.update(judge_status="invalid", judge_error=str(exc))
    if spec.oracle:
        rewards.setdefault("oracle_judge_contract_pass", 0)
        details["oracle_result"] = oracle.outcome(spec, generated, details, rewards)
        rewards["oracle_pass"] = int(details["oracle_result"]["status"] == "pass")
    write(output / "evaluation.json", details)
    write(output / "reward.json", rewards)
    return rewards


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("generate", "verify"))
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--system", choices=("paper2learn", "baseline", "oracle"))
    parser.add_argument("--artifact", type=Path)
    args = parser.parse_args()
    spec = TaskSpec.model_validate(read(args.spec))
    if args.phase == "generate":
        if args.system is None:
            parser.error("--system is required for generation")
        generate(spec, args.system, args.output)
    else:
        if args.artifact is None:
            parser.error("--artifact is required for verification")
        verify(spec, read(args.artifact), args.output)


if __name__ == "__main__":
    main()
