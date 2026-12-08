"""Harbor contracts and task-specific verification; no live provider calls."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from harbor.models.agent.context import AgentContext
from harbor.models.job.config import JobConfig
from harbor.models.task.task import Task
from harbor.models.trial.paths import TrialPaths

from evals import adapter, harbor, judge, render, tasks, worker, protocol
from evals.__main__ import main
from evals.common import digest, read, write


def spec_for(case, kind="quiz", **changes):
    return tasks.TaskSpec(kind=kind, case=case, demo=True, generator_model="demo",
                          judge_model="demo", fallback_model="demo", generator_hash=tasks.generator_hash(),
                          evaluation_hash=protocol.identity()["sha256"]).model_copy(update=changes)


def exported(case, tmp_path, kind="both"):
    dataset = tmp_path / "cases.json"
    write(dataset, {"fixture": True, "cases": [case.model_dump()]})
    output = tmp_path / "harbor"
    tasks.export(dataset, output, demo=True, task=kind)
    return output


def test_native_task_and_job_contracts_reference_isolation(case, tmp_path):
    output = exported(case, tmp_path)
    assert read(output / "provenance.json")["generator_hash"] == tasks.generator_hash()
    for kind in ("quiz", "visual"):
        config = JobConfig.model_validate(read(output / f"{kind}.json"))
        assert len(config.agents) == 2
        assert config.retry.max_retries == 0 and config.n_concurrent_trials == 1 and config.n_attempts == 1
        assert config.verifier.import_path == "evals.harbor:ArtifactVerifier"
        assert config.agents[0].model_name == config.agents[1].model_name
        task = Task(output / "tasks" / kind / case.id)
        assert task.config.verifier.environment_mode.value == "separate"
        assert "/app/output/result.json" in task.config.artifacts
        instruction = json.loads(task.instruction)
        assert "reference" not in instruction["case"]
        assert read(task.paths.tests_dir / "case.json")["case"]["reference"]["facts"]
        assert "OPENROUTER_API_KEY" not in (output / f"{kind}.json").read_text()
    with pytest.raises(ValueError, match="new export"):
        tasks.export(tmp_path / "cases.json", output, demo=True)


def test_quiz_rewards_and_artifact_integrity(case, tmp_path):
    spec = spec_for(case)
    result = worker.generate(spec, "baseline", tmp_path / "agent")
    rewards = worker.verify(spec, result, tmp_path / "verifier")
    assert rewards["valid"] == rewards["comparison_eligible"] == 1
    assert rewards["score_correctness"] == 3
    assert read(tmp_path / "verifier/evaluation.json")["scores"]["correctness"] == 3
    result["artifact"]["title"] = "Changed"
    with pytest.raises(ValueError, match="identity"):
        worker.verify(spec, result, tmp_path / "altered")


def test_live_export_uses_sonnet_for_every_role(case, tmp_path, monkeypatch):
    # App model choices must not silently reintroduce Opus or another judge.
    monkeypatch.setenv("OPENROUTER_MODEL", "test/teacher")
    monkeypatch.setenv("OPENROUTER_QUIZ_MODEL", "test/quiz")
    monkeypatch.setenv("OPENROUTER_VISUAL_MODEL", "test/visual")
    dataset = tmp_path / "cases.json"
    write(dataset, {"fixture": False, "cases": [case.model_dump()]})
    output = tmp_path / "live"
    tasks.export(dataset, output)
    for kind in ("quiz", "visual"):
        config = read(output / f"{kind}.json")
        assert {a["model_name"] for a in config["agents"]} == {tasks.DEFAULT_EVAL_MODEL}
        spec = read(output / "tasks" / kind / case.id / "tests/case.json")
        assert spec["generator_model"] == spec["judge_model"] == spec["fallback_model"] == tasks.DEFAULT_EVAL_MODEL


def test_changed_generator_fails_before_call(case, tmp_path):
    with pytest.raises(ValueError, match="changed since export"):
        worker.generate(spec_for(case, generator_hash="old"), "baseline", tmp_path)


def test_failures_are_zero_rewards_not_dropped(case, tmp_path, monkeypatch):
    spec = spec_for(case)
    result = worker.generate(spec, "baseline", tmp_path / "agent")
    result.update(status="blocked", artifact=None, artifact_hash=digest(None))
    monkeypatch.setattr(judge, "demo_ratings", lambda *args: pytest.fail("Judge must not run after failed generation"))
    rewards = worker.verify(spec, result, tmp_path / "verifier")
    assert rewards["generated"] == rewards["valid"] == rewards["judge_evaluated"] == 0
    assert rewards["budget_blocked"] == 1 and rewards["score_correctness"] == 0


def test_invalid_judge_and_model_mismatch_are_ineligible(case, tmp_path, monkeypatch):
    spec = spec_for(case)
    result = worker.generate(spec, "paper2learn", tmp_path / "agent")
    result["metrics"]["requested_models"] = ["demo", "fallback"]
    rewards = worker.verify(spec, result, tmp_path / "mismatch")
    assert rewards["judge_evaluated"] == 1 and rewards["comparison_eligible"] == 0
    assert rewards["score_correctness"] == 0
    assert read(tmp_path / "mismatch/evaluation.json")["scores"]["correctness"] == 3
    monkeypatch.setattr(judge, "demo_ratings", lambda *args: {})
    rewards = worker.verify(spec, result, tmp_path / "invalid")
    assert rewards["judge_evaluated"] == 0
    assert read(tmp_path / "invalid/evaluation.json")["judge_status"] == "invalid"


def test_visual_checks_keep_skips_separate(case, tmp_path, monkeypatch):
    case.reference.facts = []
    spec = spec_for(case, "visual")
    result = worker.generate(spec, "baseline", tmp_path / "agent")
    monkeypatch.setattr(render, "check_render", lambda *args: {"status": "not_evaluated", "problems": ["No browser"], "screenshots": []})
    rewards = worker.verify(spec, result, tmp_path / "verifier")
    assert rewards["render_evaluated"] == rewards["render_pass"] == 0
    assert rewards["judge_evaluated"] == 1


def test_visual_check_denominators(case, tmp_path, monkeypatch):
    spec = spec_for(case, "visual")
    result = worker.generate(spec, "baseline", tmp_path / "agent")
    monkeypatch.setattr(render, "check_render", lambda *args: {"status": "fail", "checks": {
        "load": "pass", "scripts": "pass", "nonblank": "pass", "overflow": "fail",
        "math": "not_applicable", "controls": "not_evaluated"}})
    rewards = worker.verify(spec, result, tmp_path / "verifier")
    assert rewards["render_evaluated"] == rewards["render_load_pass"] == rewards["render_overflow_evaluated"] == 1
    assert rewards["render_pass"] == rewards["render_overflow_pass"] == 0
    assert rewards["render_math_not_applicable"] == 1
    assert rewards["render_math_evaluated"] == rewards["render_math_pass"] == 0
    assert rewards["render_controls_evaluated"] == rewards["render_controls_pass"] == rewards["render_controls_not_applicable"] == 0
    # A separate text-content judgment never makes a broken render pass.
    assert rewards["judge_evaluated"] == 1


def test_live_requires_existing_shared_ledger(case, tmp_path, monkeypatch):
    spec = spec_for(case, demo=False, budget_dir=str(tmp_path / "missing"))
    with pytest.raises(ValueError, match="shared budget ledger"):
        worker.configure(spec)
    monkeypatch.setenv("OPENROUTER_MODEL", "test/model")
    monkeypatch.setenv("OPENROUTER_API_KEY", "fake-test-key")
    monkeypatch.setenv("PAPER2LEARN_MOCK_LLM", "false")
    adapter.budget.status()
    import os
    original_dir = os.environ["PAPER2LEARN_DATA_DIR"]
    spec = spec.model_copy(update={"budget_dir": original_dir, "fallback_model": "test/model"})
    worker.configure(spec)
    assert os.environ["PAPER2LEARN_DATA_DIR"] == original_dir
    assert adapter.budget.status()["limit_usd"] == 5


class FakeEnvironment:
    """Only the file-transfer surface used by our external Harbor adapters."""
    def __init__(self, root):
        self.root = root
    async def exec(self, command):
        assert command == "mkdir -p /app/output"
        return SimpleNamespace(return_code=0)
    async def upload_file(self, source_path, target_path):
        target = self.root / target_path.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(Path(source_path).read_bytes())
    async def download_file(self, source_path, target_path):
        Path(target_path).write_bytes((self.root / source_path.lstrip("/")).read_bytes())


@pytest.mark.parametrize("agent_class", [harbor.Paper2LearnAgent, harbor.BaselineAgent])
def test_real_harbor_agent_verifier_interfaces(case, tmp_path, agent_class):
    output = exported(case, tmp_path, "quiz")
    task = Task(output / "tasks/quiz" / case.id)
    paths = TrialPaths(tmp_path / "trial")
    env = FakeEnvironment(tmp_path / "environment")
    agent = agent_class(logs_dir=paths.agent_dir, model_name="demo", skip_model_parsing=True)
    context = AgentContext()
    async def execute():
        await agent.setup(env)
        await agent.run(task.instruction, env, context)
        verifier = harbor.ArtifactVerifier(task=task, trial_paths=paths, environment=env)
        return await verifier.verify()
    result = asyncio.run(execute())
    assert result.rewards["valid"] == 1
    assert context.cost_usd == 0 and context.metadata["system"] == agent.system
    assert paths.reward_json_path.exists()


def test_model_override_cannot_silently_change_one_system(case, tmp_path):
    agent = harbor.BaselineAgent(logs_dir=tmp_path, model_name="different", skip_model_parsing=True)
    with pytest.raises(ValueError, match="differs"):
        asyncio.run(agent.run(spec_for(case).model_dump_json(), FakeEnvironment(tmp_path), AgentContext()))


def test_harbor_cancellation_kills_local_worker(monkeypatch, tmp_path):
    async def exercise():
        started = asyncio.Event()
        killed = []
        class Process:
            pid = 12345
            returncode = None
            async def wait(self):
                if killed:
                    self.returncode = -9
                    return -9
                started.set()
                await asyncio.Event().wait()
        async def launch(*args, **kwargs):
            assert kwargs["start_new_session"] is True
            return Process()
        monkeypatch.setattr(harbor.asyncio, "create_subprocess_exec", launch)
        monkeypatch.setattr(harbor.os, "killpg", lambda pid, sig: killed.append((pid, sig)))
        task = asyncio.create_task(harbor.worker("generate", tmp_path / "spec.json", tmp_path / "output"))
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert killed == [(12345, harbor.signal.SIGKILL)]
    asyncio.run(exercise())


def test_verifier_regrades_without_calling_generator(case, tmp_path, monkeypatch):
    spec = spec_for(case)
    generated = worker.generate(spec, "baseline", tmp_path / "agent")
    monkeypatch.setattr(adapter, "generate", lambda *args: pytest.fail("Regrading must not regenerate"))
    monkeypatch.setattr(adapter, "demo_artifact", lambda *args: pytest.fail("Regrading must not regenerate"))
    first = worker.verify(spec, generated, tmp_path / "grade1")
    ratings = judge.demo_ratings("quiz", case, generated["artifact"])
    for question in ratings["questions"]:
        question["correctness"]["score"] = 2
        question["correctness"]["issues"][0]["severity"] = "major"
    monkeypatch.setattr(judge, "demo_ratings", lambda *args: ratings)
    second = worker.verify(spec, generated, tmp_path / "grade2")
    assert first["score_correctness"] == 3 and second["score_correctness"] == 2


@pytest.mark.parametrize("command", ["generate", "score", "report", "review"])
def test_custom_orchestration_commands_removed(command):
    with pytest.raises(SystemExit) as exc:
        main([command])
    assert exc.value.code == 2
