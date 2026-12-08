"""The only generation adapter: existing pipeline versus one guarded model call."""

import os
import time
from contextvars import ContextVar
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.tracers.context import register_configure_hook

from app import budget, generation, models
from app.schemas import QuizDraft, VisualDraft

from .common import Case, artifact_content, write

PROMPTS = Path(__file__).parent / "prompts"
trace_context = ContextVar("paper2learn_eval_trace", default=None)
register_configure_hook(trace_context, inheritable=True)


class Trace(BaseCallbackHandler):
    """Save only model input/output, never clients, headers, or API credentials."""

    def __init__(self, path: Path):
        self.path = path
        self.calls = {}

    def save(self):
        write(self.path, list(self.calls.values()))

    def on_chat_model_start(self, serialized, messages, *, run_id, **kwargs):
        params = kwargs.get("invocation_params", {})
        self.calls[str(run_id)] = {
            "messages": [[{"role": m.type, "content": m.content} for m in batch] for batch in messages],
            "settings": {k: params[k] for k in ("model", "model_name", "temperature", "max_tokens", "response_format") if k in params},
        }
        self.save()

    def on_llm_end(self, response, *, run_id, **kwargs):
        call = self.calls.setdefault(str(run_id), {})
        replies = []
        for batch in response.generations:
            for item in batch:
                message = getattr(item, "message", None)
                if message is not None:
                    metadata = message.response_metadata
                    replies.append({
                        "content": message.content,
                        "model": metadata.get("model_name") or metadata.get("model"),
                        "finish_reason": metadata.get("finish_reason"),
                        "usage": getattr(message, "usage_metadata", None),
                    })
        call["replies"] = replies
        self.save()

    def on_llm_error(self, error, *, run_id, **kwargs):
        self.calls.setdefault(str(run_id), {})["error_type"] = type(error).__name__
        self.save()


def tracked(operation, directory: Path) -> dict:
    """Attribute all requests, including repairs/fallbacks, to one ledger session."""
    session = f"eval-{uuid4().hex}"
    trace = Trace(directory / "trace.json")
    token = trace_context.set(trace)
    started = time.monotonic()
    result = {"status": "failed", "artifact": None, "session_id": session}
    write(directory / "started.json", result)
    try:
        with budget.for_session(session):
            result["artifact"] = operation()
        result["status"] = "complete"
    except budget.BudgetError as exc:
        result.update(status="blocked", error=str(exc))
    except KeyboardInterrupt:
        result.update(status="interrupted", error="Interrupted; inspect saved trace and ledger before retrying.")
    except Exception as exc:
        # Provider exceptions may include request details; do not persist secrets.
        result["error"] = f"{type(exc).__name__}: operation failed; inspect trace.json."
    finally:
        trace_context.reset(token)
        trace.save()
        with budget.connect() as db:
            rows = [dict(row) for row in db.execute(
                "SELECT id, model, cost_nanos, reserved_nanos, state FROM calls WHERE session_id = ? ORDER BY created, id",
                (session,),
            )]
        replies = [reply for call in trace.calls.values() for reply in call.get("replies", [])]
        usages = [reply["usage"] for reply in replies if reply.get("usage")]
        complete_usage = bool(rows) and len(usages) == len(rows)
        result["metrics"] = {
            "seconds": round(time.monotonic() - started, 3),
            "calls": len(rows),
            "input_tokens": sum(u.get("input_tokens", 0) for u in usages) if complete_usage else None,
            "output_tokens": sum(u.get("output_tokens", 0) for u in usages) if complete_usage else None,
            "observed_input_tokens": sum(u.get("input_tokens", 0) for u in usages),
            "observed_output_tokens": sum(u.get("output_tokens", 0) for u in usages),
            "confirmed_cost_usd": sum(row["cost_nanos"] or 0 for row in rows) / 1e9,
            "uncertain_calls": sum(row["cost_nanos"] is None for row in rows),
            "reserved_usd": sum(row["reserved_nanos"] for row in rows if row["cost_nanos"] is None) / 1e9,
            "requested_models": [row["model"] for row in rows],
            "response_models": [reply["model"] for reply in replies if reply.get("model")],
            "ledger_calls": rows,
        }
    write(directory / "result.json", result)
    return result


def one_call(schema, messages, model_name: str) -> dict:
    """Exactly one request: bypass structured_call's provider-filter fallback."""
    model = models.build_model(model_name, models.SPECIALIST_TIMEOUT_SECONDS, 0)
    reply = model.with_structured_output(schema, method="json_schema", include_raw=True).invoke(messages)["raw"]
    return models.parse_json_object(reply.text)


def baseline_messages(case: Case, task: str) -> list:
    prefix = "Learning objective" if task == "quiz" else "What to show"
    passages = "\n\n".join(f"[{p.id}] (page {p.page}) {p.text}" for p in case.paper.passages)
    return [
        SystemMessage((PROMPTS / f"baseline_{task}.txt").read_text()),
        HumanMessage(f"{prefix}: {case.objective}\n\nReader's background: {case.background.strip()}\n\nPaper passages:\n\n{passages}"),
    ]


def generate(case: Case, task: str, system: str, model: str) -> dict:
    if system == "baseline":
        schema = QuizDraft if task == "quiz" else VisualDraft
        return one_call(schema, baseline_messages(case, task), model)
    key = "OPENROUTER_QUIZ_MODEL" if task == "quiz" else "OPENROUTER_VISUAL_MODEL"
    with patch.dict(os.environ, {key: model}):
        function = generation.generate_quiz if task == "quiz" else generation.generate_visual
        return artifact_content(task, function(case.paper, case.background, case.objective).model_dump())


def demo_artifact(case: Case, task: str) -> dict:
    """Deterministic smoke-test content, never evidence about either system."""
    passage = case.paper.passages[0]
    if task == "visual":
        return {"title": "Synthetic demo", "caption": "A fixture, not a research result.",
                "html": '<svg viewBox="0 0 300 100"><rect x="10" y="10" width="90" height="70" fill="steelblue"/><text x="120" y="50">Synthetic example</text></svg>',
                "source_ids": [case.paper.passages[0].id]}
    return {"title": "Synthetic demo", "questions": [
        {"prompt": f"Fixture question {i + 1}: which statement matches the passage?",
         "options": [passage.text, "An unsupported claim.", "Another unsupported claim.", "A third unsupported claim."],
         "correct_option": 0, "explanation": passage.text,
         "source_ids": [passage.id]} for i in range(3)
    ]}
