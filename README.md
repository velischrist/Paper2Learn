# Paper2Learn

Upload a research PDF and get a plain-language summary, a glossary, and a flowchart of the paper's argument, with links back to the supporting passages. Then ask a teacher about the paper, request visuals, and take practice quizzes. See `PROJECT_GOALS.md` and `MVP_IMPLEMENTATION_PLAN.md`.

Status: milestone 3 (visuals and quizzes). Pilot checks are next.

## Setup

Requires [uv](https://docs.astral.sh/uv/) and Node 20 or later.

```sh
cd backend
uv sync
cp .env.example .env   # then set OPENROUTER_API_KEY

cd ../frontend
npm install
```

| Variable | Purpose |
| --- | --- |
| `OPENROUTER_API_KEY` | Required. Stays in the backend. |
| `OPENROUTER_MODEL` | Required. Any OpenRouter model that supports structured outputs and tool calling. |
| `OPENROUTER_TIMEOUT_SECONDS` | Request timeout. Default 180. |
| `PAPER2LEARN_MAX_INPUT_TOKENS` | Larger papers are rejected, never truncated. Default 120000. |
| `PAPER2LEARN_MOCK_LLM` | `true` makes fake, labelled guides with no LLM calls. |
| `PAPER2LEARN_DATA_DIR` | Where the database and PDFs go. Default `backend/data`. |

## Run

In two terminals:

```sh
cd backend && uv run uvicorn app.main:app --reload
cd frontend && npm run dev
```

Open http://localhost:5173.

## Test

```sh
cd backend && uv run pytest                                # fake model responses
cd backend && uv run python live_smoke.py path/to/paper.pdf  # real model; spends credits
cd frontend && npm run build                               # type check and build
```
