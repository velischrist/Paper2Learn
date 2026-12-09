# Paper2Learn evaluations with Harbor

These two fully automated evals compare Paper2Learn's quiz/visual generators with a single-call LLM baseline. **Harbor 0.25.0 owns jobs, trials, scheduling, timeouts, retries, resume, regrading, artifact collection, and result aggregation.** The code here supplies the task data, two agent adapters, and a verifier using our quiz checks, browser checks, and LLM rubrics. There are no human ratings or annotation approvals.

This measures quiz quality, visualization scientific correctness, and artifact reliability. It does not measure overall visualization quality, the full teacher conversation, actual learning gains, or enjoyment.

**Read [EVALUATION.md](EVALUATION.md) for the measurement definitions, limitations, rubric rationale, and how to compare agent improvements.** The exact judge instructions are [quiz](rubrics/quiz.txt) and [visual](rubrics/visual.txt). Current evaluator protocol: **4**, which limits visualization judging to scientific correctness. The quiz rubric and automated checks are unchanged.

## Install and run the free demo

Run from the repository root. Docker must be running. The adapters use local Python worker processes, so this setup targets local Harbor jobs on macOS/Linux.

```sh
uv sync --project backend --group eval
uv run --project backend --group eval playwright install chromium

uv run --project backend --group eval python -m evals export \
  --dataset evals/datasets/demo.json --out evals/results/harbor-demo --demo

PYTHONPATH=. uv run --project backend --group eval harbor run \
  --config evals/results/harbor-demo/quiz.json
PYTHONPATH=. uv run --project backend --group eval harbor run \
  --config evals/results/harbor-demo/visual.json

PYTHONPATH=. uv run --project backend --group eval harbor view \
  evals/results/harbor-demo/jobs
```

The fixture dataset has three fictional mini-papers and two objectives per paper: each job runs six cases against two agents, producing 12 quizzes or 12 visuals. Demo artifacts and judge ratings are deterministic fixtures, never scientific evidence. Demo mode makes no paid requests and does not touch the budget ledger. Docker may download its base image on the first run. `--task quiz` or `--task visual` limits the export to one eval.

For a **known-good end-to-end oracle**, use the [free Harbor oracle](oracle/README.md). It returns fixed reference artifacts and explicitly requires math and all supported control types to pass at both widths:

```sh
uv run --project backend --group eval python -m evals oracle --out evals/results/harbor-oracle
PYTHONPATH=. uv run --project backend --group eval harbor run --config evals/results/harbor-oracle/quiz.json
PYTHONPATH=. uv run --project backend --group eval harbor run --config evals/results/harbor-oracle/visual.json
```

Each job should have `oracle_pass=1` and zero model calls/cost. Fixed judge replies test validation only; they are excluded from LLM-quality metrics. This uses a dedicated synthetic case, not reference solutions for the real-paper cases.

## Prepare real papers

The expanded benchmark retains **Attention Is All You Need, GEPA, and ReAct** and adds **two CS and three biology papers**, for eight papers and sixteen cases. Its cases and pinned source manifest are versioned in [datasets/pilot/](datasets/pilot/README.md). Teammates can download and prepare the identical inputs without API calls:

```sh
uv run --project backend --group eval python -m evals.pilot
```

Use `--dataset evals/datasets/pilot/cases.json` when exporting that pilot. The PDFs and extracted text stay in the ignored local directory; the manifest, cases, and preparation code are shared in Git. For other papers:

```sh
uv run --project backend --group eval python -m evals prepare /absolute/path/paper.pdf \
  --paper-id paper-one --out evals/datasets/local/paper-one
```

Preparation uses the app's PDF extraction and creates `paper.json` plus two runnable cases in `cases.json`: one about the main mechanism and one about evidence and limitations. No reference annotation is required. For a custom multi-paper dataset, combine its cases into `evals/datasets/local/pilot.json`, using relative paper paths such as `paper-one/paper.json`:

```json
{
  "fixture": false,
  "cases": [
    {
      "id": "paper-one-mechanism",
      "paper": "paper-one/paper.json",
      "background": "An undergraduate reader unfamiliar with this paper.",
      "objective": "Explain the paper's main mechanism and why it addresses the stated problem."
    }
  ]
}
```

The judge receives the complete extracted paper. An optional `reference` object can supply `facts` (`text` and `source_ids`) and `misconceptions`; these are supplementary notes, not an oracle. Reference notes live in the verifier's task files and are excluded from the generator's inputs. The same paper ID must always resolve to the same content. Local papers and results are ignored by Git.

Configure the existing backend `.env`, then export and run:

```sh
uv run --project backend --group eval python -m evals export \
  --dataset evals/datasets/local/pilot.json --out evals/results/pilot

# These two commands spend API credits.
PYTHONPATH=. uv run --project backend --group eval harbor run --config evals/results/pilot/quiz.json
PYTHONPATH=. uv run --project backend --group eval harbor run --config evals/results/pilot/visual.json
```

All eval roles default to **`anthropic/claude-sonnet-5.5`**: quiz generation, visual generation, judging, and the specialist filter fallback. These eval defaults are independent of the app's teacher/specialist model choices. `--quiz-model` and `--visual-model` override the model for **both systems** in that task; `--judge-model` overrides the judge. The task model is checked against the agent configuration before generation, so overriding only one agent cannot silently change the comparison. Export is free and initializes the existing app ledger if it has never been used; real generation requires the configured API key.

## How the Harbor integration works

Each exported task has `instruction.md`, `task.toml`, an `environment/Dockerfile`, and `tests/`. The quiz and visual JSON files are ordinary Harbor `JobConfig` files with both agents, one sample, one concurrent trial, and zero automatic retries.

`provenance.json` records the repository revision, generator source fingerprint (including uncommitted generator changes), evaluator fingerprint, and Harbor version. Workers reject changed or unversioned evaluator exports before making paid requests.

| Component | Responsibility |
| --- | --- |
| `tasks.py` / `python -m evals export` | Convert cases to native Harbor tasks and job configs; no experiment execution |
| `harbor.py:Paper2LearnAgent` | Call the existing specialist pipeline, including its validation, repair, option shuffle, and fallback |
| `harbor.py:BaselineAgent` | One structured-output model call, with no repair or fallback |
| `harbor.py:ArtifactVerifier` | Run the checks and LLM grading; return named numeric rewards to Harbor |
| `worker.py` | Execute one bounded generation or verification phase; no scheduler or results database |
| `checks.py`, `render.py`, `browser_measure.js`, `judge.py`, `rubrics/` | Independent benchmark contracts/measurements and judge definitions; reuse the app sandbox/runtime |

Both systems receive the same paper, objective, background, schema, model, token limit, and default sampling settings. The baseline gets the same sandbox/library specifications for visual code. Paper2Learn may make more calls; its additional latency and cost are recorded. This is a comparison of pipelines, not equal total compute.

The integrations use Harbor's **external agent** and **custom verifier** interfaces. Generation and grading execute in local worker processes with the existing backend environment. Harbor's Docker environment stores the artifact, and a separate verifier environment receives it through Harbor's declared-artifact transfer. This keeps model credentials and the shared budget on the host; no container gets a fresh budget or a copied API key. Generated HTML still runs only through the existing isolated browser/CSP checks. Harbor cancellation kills the local worker and its browser descendants.

Use the exported job configs: the task's shell verifier intentionally fails if someone accidentally runs it with Harbor's default verifier. The custom verifier is what supplies the real grading. Remote/cloud execution is not configured; local paths and the app ledger are required.

## What is scored

| Eval | Programmatic checks | Text-only LLM rubric (1–4) |
| --- | --- | --- |
| Quiz | Exactly three questions; four nonempty distinct options; integer answer key 0–3; nonempty question/explanation; normalized duplicate detection; optional citation IDs | Correctness, unambiguity, learning value, distractor quality; averaged over the three questions |
| Visual | Schema; rendering at 700/360 px; script errors, blank output, overflow, math failures; bounded control exercises | Scientific correctness only, from code/caption and the paper |

Rubric anchors: **1 = seriously flawed, 2 = substantial weaknesses, 3 = adequate with minor issues, 4 = strong**, with dimension-specific definitions. Factual judgments require supporting passage IDs and exact source quotes. Deductions require exact artifact excerpts and concrete issues consistent with the score. Missing evidence permits abstention; malformed judgments and abstentions are unscored, never silently passed. Judge prompts exclude system/model identity and treat paper/artifact content as untrusted data. The rubric and raw replies are saved. Quote validation establishes traceability, not the truth of the judge's reasoning.

The visual judge does not see screenshots. Objective alignment, explanatory clarity, rendered aesthetics, and visual usefulness are not scored. An accurate but off-topic or unhelpful visual can score well; scientific correctness is not overall quality. Screenshots are diagnostics, not rating forms. A missing browser is `not_evaluated`, never a rendering pass.

### Read Harbor's results

Use `harbor view` or inspect each job's `result.json` and trial directories. Important trial files are:

- `agent/generation/`: generation result, prompt/response trace, usage, ledger attribution, and failures.
- `artifacts/app/output/result.json`: the artifact Harbor transfers to the verifier.
- `verifier/reward.json`: named numeric metrics consumed by Harbor.
- `verifier/evaluation.json`: structural/rendering results, original rubric scores, judge status, and the rubric text.
- `verifier/judge/`: raw judge result, prompt/response trace, usage, and ledger attribution.
- `verifier/screenshots/`: initial and exercised states at both widths, when rendering is available.

The native rewards include `generated`, `valid`, `model_match`, `judge_evaluated`, `comparison_eligible`, `budget_blocked`, and, for visuals, `render_evaluated` / `render_pass` plus separate `render_<check>_evaluated`, `_pass`, and `_not_applicable` counts. `evaluation.json` retains each intermediate browser measurement and control coverage. Generation and judging have separate cost/call/latency metrics. Harbor's agent cost is generation cost; judge charges are additional and remain in the same budget ledger.

A failed or blocked generation returns zero reliability instead of disappearing. A fallback or unknown observed model is marked ineligible for matched-model quality scoring. Original judge scores remain in `evaluation.json` for diagnosis.

**Native aggregation differs from the former custom CSV reports.** Harbor's `Mean` treats missing rewards as zero. `score_*` fields therefore award the 1–4 score only when `comparison_eligible=1`, and zero otherwise. Zero means no eligible score, not a rubric rating. Read these means alongside eligibility and error counts; dividing a score mean by the eligibility mean gives the mean among eligible outputs when eligibility is nonzero. The summaries are not paired effect sizes. Only same-case outputs with eligibility on both sides constitute a matched pair. The bespoke paired-CSV/report implementation has been removed; Harbor owns result collection and comparison views.

## Budget, resume, and regrade

Every paid call—including repairs, fallbacks, and judging—uses `BudgetedChatOpenRouter` and the app's existing ledger. Export records its absolute directory; workers refuse to start paid work if that ledger is missing. The cumulative allowance remains whatever the app configured (default $5), with uncertain charges kept reserved. Do not delete the ledger when clearing job results. The full pilot may exceed the remaining allowance. Once exhausted, later model requests remain blocked and trials record `budget_blocked`; no automatic paid retries are configured.

Resume incomplete work with Harbor:

```sh
PYTHONPATH=. uv run --project backend --group eval harbor job resume \
  --job-path evals/results/pilot/jobs/pilot-quiz
```

Resume follows Harbor's completed/error-trial policy. Known generation failures and budget blocks have recorded verifier results and are not silently regenerated; deliberately start a new job when retrying them. Transport/process failures appear as Harbor errors. A new paid attempt can spend again.

Re-run just the verifier on saved artifacts with Harbor's native regrade:

```sh
PYTHONPATH=. uv run --project backend --group eval harbor job regrade \
  evals/results/pilot/jobs/pilot-quiz \
  --task-path evals/results/pilot/tasks/quiz \
  --verifier evals.harbor:ArtifactVerifier --n-concurrent 1 \
  --jobs-dir evals/results/pilot/jobs --job-name pilot-quiz-regraded
```

Regrading real artifacts makes fresh judge calls and spends credits, but never regenerates artifacts. To use a new rubric, judge model, or updated reference notes, export a new task set with the same cases/generator settings and supply its task directory with `--task-path`. Preserve the original generator identity when regrading old artifacts. A source fingerprint rejects generation after app code, generator prompts, or dependencies have changed since export. An evaluator fingerprint also rejects changed checks/rubrics, including during resume. Harbor separately locks task inputs and records agent versions. Use a new export for changed code. Original pilot and protocol 2/3 visualization scores must not be mixed with protocol 4 scores; regrade both comparison sets under the same protocol when authorized. Existing results are preserved; this rubric change does not run paid regrading.

## Tests and migration

```sh
uv run --project backend --group eval python -m pytest evals/tests -q
```

Tests use temporary ledgers and fake provider responses. They cover quiz validity, render failures, source isolation, one-call baseline behavior, real budgeted transport wiring, Harbor task/config validation, adapter/verifier interfaces, artifact integrity, missing browsers, model mismatch, and invalid judges. Browser tests explicitly skip when a browser cannot launch. Demo Harbor jobs exercise native Docker orchestration without paid calls.

The former `evals/runner.py`, `evals/report.py`, and `generate`/`score`/`report` commands are removed. Old custom-run artifacts remain as historical files and are not Harbor jobs. Export a new Harbor dataset to use the current workflow. No human evaluation is required at any stage.


### Protocol 4 judge reliability

Judge calls preserve shared JSON-schema references and use an 8,000-token output allowance. An explicit evidence checklist clarifies citation/quote consistency. A failed mechanical validation permits at most two feedback-based repairs using the original paper and artifact; all calls remain traced and budgeted. The scientific/quiz rubrics and strict evidence validation are unchanged. Valid judgments and explicit abstentions are not retried. Exhausted invalid replies remain unscored, and budget failures remain visible. Regrade both systems under this protocol when comparing scores; do not mix earlier judge runs with these results.
