# Free Harbor reference oracle

The oracle runs both evals through Harbor using fixed, versioned artifacts. It tests export, the external agent, Docker artifact transfer, the real verifier, browser rendering, judge-response validation, rewards, and artifact collection. It never invokes a model or accesses the app budget ledger.

This uses **one synthetic case**, not the six research-paper benchmark cases. Its source defines the toy rule `y = 2x + 1`; it is intentionally small enough for every reference answer to be inspectable. It is not a scientific gold standard for Attention, GEPA, or ReAct.

| File | Purpose |
| --- | --- |
| `dataset.json` | Source passage, background, and learning objective |
| `quiz.json` | Three fixed questions with four options each, explanations, and citations |
| `visual.html` | Responsive reference visual with rendered math and working controls |
| `../oracle.py` | Loads artifacts, constructs a fixed judge reply, and defines oracle acceptance |

Run from the repository root after installing the eval dependencies and starting Docker:

```sh
uv run --project backend --group eval python -m evals oracle --out evals/results/harbor-oracle

PYTHONPATH=. uv run --project backend --group eval harbor run --config evals/results/harbor-oracle/quiz.json
PYTHONPATH=. uv run --project backend --group eval harbor run --config evals/results/harbor-oracle/visual.json

PYTHONPATH=. uv run --project backend --group eval harbor view evals/results/harbor-oracle/jobs
```

Use a fresh output directory for a new run. `--task quiz` or `--task visual` limits the export. No API key is needed. There is one `OracleAgent` trial per job; neither Paper2Learn nor the baseline is invoked. Model overrides and paid-mode oracle tasks are rejected.

## What a pass means

Both jobs must finish without Harbor errors and have **`oracle_pass = 1`** in the trial's `verifier/reward.json`. Harbor process completion alone is not proof of a passing oracle. Inspect `verifier/evaluation.json → oracle_result` for individual requirements.

- Both artifacts must match the fixed references and pass the ordinary structural verifier.
- The fixed full-credit judge reply must pass the ordinary score/evidence validator. This is recorded as `oracle_judge_contract_pass = 1`.
- The visual must pass all six browser checks, including **math and controls**. `not_evaluated` and `not_applicable` are insufficient here.
- At each width (700 px and 360 px), all eight planned actions must execute and produce observable DOM changes: button, range minimum/maximum, checkbox, two radio buttons, and select first/last options. Each resulting state undergoes the regular error, blank-output, overflow, and math checks.
- The visual must produce 20 screenshots: initial, eight action states, and final at each width.

The full-credit judge replies are deterministic test data, **not LLM judgments**. The visual reply contains only `scientific_correctness`; the quiz reply retains its four dimensions per question. `judge_source` is `fixed_oracle_fixture`, `judge_status` is `fixture_validated`, and the raw 4/4 ratings are saved for inspecting the scoring contract. `judge_evaluated`, `comparison_eligible`, and quality `score_*` rewards stay zero, preventing these fixtures from being counted as scientific benchmark evidence. Use `oracle_pass` to assess this run.

The reference visual's known formula and controls make a useful positive control for the evaluator. Passing does not demonstrate that arbitrary generated interactions implement the right science, or that a live LLM judge grades accurately. The negative regression fixtures in `evals/tests/` separately verify that malformed quizzes, broken/blank/overflowing visuals, unavailable checks, and invalid judge replies are rejected.
