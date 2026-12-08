"""Harbor integrations. Harbor owns scheduling, retries, persistence and results.

External agents and the custom verifier run bounded local worker processes so
all paid requests use the app's existing SQLite budget ledger. Docker is used
for Harbor's artifact exchange, not for copying credentials or budget state.
"""

import asyncio
import os
import signal
import sys
from pathlib import Path

from harbor.agents.base import BaseAgent
from harbor.models.verifier.result import VerifierResult
from harbor.verifier.base import BaseVerifier

from . import ROOT
from .common import read, write


async def worker(phase: str, spec: Path, output: Path, *args: str) -> None:
    output.mkdir(parents=True, exist_ok=True)
    # A separate process avoids environment-variable races between trials and
    # lets Harbor timeouts cancel model/repair work, rather than orphan a thread.
    with (output / "stdout.txt").open("w") as stdout, (output / "stderr.txt").open("w") as stderr:
        process = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "evals.worker", phase, "--spec", str(spec.resolve()),
            "--output", str(output.resolve()), *args, cwd=ROOT,
            stdout=stdout, stderr=stderr, start_new_session=True,
        )
        try:
            code = await process.wait()
        finally:
            if process.returncode is None:
                # Kill the worker and any browser descendants on cancellation.
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                await process.wait()
    if code:
        raise RuntimeError(f"Eval {phase} worker exited {code}; see {output / 'stderr.txt'}")


class ArtifactAgent(BaseAgent):
    system: str

    def version(self):
        from .tasks import generator_hash
        return generator_hash()

    async def setup(self, environment):
        result = await environment.exec("mkdir -p /app/output")
        if result.return_code:
            raise RuntimeError("Could not prepare Harbor artifact directory.")

    async def run(self, instruction, environment, context):
        from .tasks import TaskSpec
        spec = TaskSpec.model_validate_json(instruction)
        if self.model_name != spec.generator_model:
            raise ValueError("The agent model differs from the exported task model; re-export both systems with the desired model.")
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        spec_path = self.logs_dir / "input.json"
        write(spec_path, spec.model_dump(mode="json"))
        output = self.logs_dir / "generation"
        await worker("generate", spec_path, output, "--system", self.system)
        result = read(output / "result.json")
        metrics = result["metrics"]
        context.n_input_tokens = metrics.get("input_tokens")
        context.n_output_tokens = metrics.get("output_tokens")
        context.cost_usd = metrics["confirmed_cost_usd"] if not metrics["uncertain_calls"] else None
        context.metadata = {"system": self.system, "generation_status": result["status"],
                            "demo": spec.demo, "artifact_hash": result["artifact_hash"], **metrics}
        # Known generation failures are artifacts too, so the verifier records
        # zero reliability instead of dropping them from the benchmark.
        await environment.upload_file(output / "result.json", "/app/output/result.json")


class Paper2LearnAgent(ArtifactAgent):
    system = "paper2learn"

    @staticmethod
    def name():
        return "paper2learn"


class BaselineAgent(ArtifactAgent):
    system = "baseline"

    @staticmethod
    def name():
        return "plain-llm"


class OracleAgent(ArtifactAgent):
    system = "oracle"

    @staticmethod
    def name():
        return "fixed-reference-oracle"


class ArtifactVerifier(BaseVerifier):
    async def verify(self):
        directory = self.trial_paths.verifier_dir
        directory.mkdir(parents=True, exist_ok=True)
        # Separate-verifier artifacts are restored by Harbor at the declared
        # path. This also works with Harbor's native regrade command.
        artifact = directory / "generation.json"
        await self.environment.download_file("/app/output/result.json", artifact)
        await worker("verify", self.task.paths.tests_dir / "case.json", directory,
                     "--artifact", str(artifact.resolve()))
        rewards = read(self.trial_paths.reward_json_path)
        return VerifierResult(rewards=rewards)
