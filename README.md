# Paper2Learn

Upload a research paper and get a plain-language summary, a glossary, and a flowchart of its argument. Then ask an AI teacher about it, request visuals, and take practice quizzes.

This is a course project for local use and small pilot studies. It has no user accounts, so don't put it on the public internet.

## Quick start

You need:

- macOS or Linux (on Windows, use WSL)
- [uv](https://docs.astral.sh/uv/getting-started/installation/), which also installs the right Python
- [Node.js](https://nodejs.org/) 20 or later
- An [OpenRouter API key](https://openrouter.ai/keys) with a few dollars of credit

Then:

```sh
git clone https://github.com/velischrist/Paper2Learn.git
cd Paper2Learn
cp backend/.env.example backend/.env
```

Open `backend/.env`, paste your key after `OPENROUTER_API_KEY=`, and start the app:

```sh
./dev.sh
```

Open **http://localhost:5173**. Press `Ctrl+C` in the terminal to stop.

**No API key?** Run `./dev.sh --mock` to try the interface with fake content. A banner marks everything as fake, and no model is called. In mock mode, chat messages containing "quiz" or "visual" create fake examples.

## What to try

1. Upload a paper. It must be a PDF with selectable text, at most 30 pages and 20 MB. For a quick test, use [Attention Is All You Need](https://arxiv.org/pdf/1706.03762). The guide takes about 30 seconds.
2. Open **Terms to know** at the top right, and click a page link such as `p. 6` to see the source passage.
3. Ask the teacher a question, then a follow-up that depends on the first answer.
4. Click **Show me visually**. The visual appears in the learning area on the left.
5. Click **Quiz me** and answer in the chat. A wrong answer gets one more try. Then ask the teacher why you got it wrong.
6. Click **Explain more simply**.
7. Reload the page. Your work comes back, because the session ID is in the URL.
8. Fill in the optional feedback at the bottom of the page.

## If something goes wrong

| What you see | What to do |
| --- | --- |
| `Missing 'uv'` or `Missing 'npm'` | Install the tools listed above, then open a new terminal. |
| `Add your key to OPENROUTER_API_KEY` | Put your key in `backend/.env`, or run `./dev.sh --mock`. |
| `Port 8000 is in use` | Stop the other app, or run `BACKEND_PORT=8001 FRONTEND_PORT=5174 ./dev.sh` and open port 5174. |
| "OpenRouter rejected the API key" | Check the key in `backend/.env`, then restart. |
| "too few credits" | Add credit on OpenRouter. |
| "OpenRouter rejected the request" | The model may not support structured outputs and tool calling. Change `OPENROUTER_MODEL`. |
| "It looks scanned" | The PDF is an image. Use one with selectable text. |
| A reply or guide fails | Click **Try again**. Details are in the terminal. |

## Configuration

Settings go in `backend/.env`. Restart the app after changing them.

| Variable | Purpose | Default |
| --- | --- | --- |
| `OPENROUTER_API_KEY` | Your key. It stays in the backend. | Required |
| `OPENROUTER_MODEL` | Any OpenRouter model with structured outputs and tool calling. | `anthropic/claude-sonnet-5.5` |
| `OPENROUTER_TIMEOUT_SECONDS` | Timeout for each model request. | 180 |
| `PAPER2LEARN_MAX_INPUT_TOKENS` | Longer papers are rejected, never cut short. | 120000 |
| `PAPER2LEARN_MOCK_LLM` | `true` uses fake content. | `false` |
| `PAPER2LEARN_DATA_DIR` | Where the databases and PDFs go. | `backend/data` |

Only `anthropic/claude-sonnet-5.5` has been tested. Other models may need prompt changes.

In our two pilot sessions, a guide took 23–37 seconds, a chat reply 3–7 seconds, and a visual or quiz 9–22 seconds. A full session cost an estimated $0.30–$0.60, based on token counts and OpenRouter's listed prices.

## Running a pilot

**What the app stores.** `backend/data` holds uploaded PDFs, backgrounds, conversations, generated content, quiz answers, feedback, and generation times and token counts. It stays on the computer running the app and is ignored by git. Delete the folder to erase everything.

**What leaves that computer.** Papers, backgrounds, and messages go to OpenRouter and its model providers. Tell participants what is collected and sent before they start. The upload page says this too.

**Exporting data.** With or without the app running:

```sh
cd backend
uv run python export_data.py
```

This writes `backend/data/pilot-export.json`, or the path you pass as an argument. For each session it has the paper title and page count, whether it was mock, the number of learner messages, every quiz attempt, feedback including free-text comments, and each generation's time, tokens, and model. Conversations, backgrounds, and PDFs are left out.

In the export, `attempt: 1` is a learner's first try, which is the fairer measure for scoring. A `teacher_turn` record's tokens already include any visual or quiz made in that turn, so don't add those together.

**Measuring learning.** The in-app quizzes are practice, and their scores don't show that someone learned from the app. Give separate, human-reviewed tests before and after, outside the app. Generated content can also be wrong, so review it for each paper before a study.

## Tests

```sh
# Backend, with fake model responses
cd backend && uv run pytest

# Type check and build
cd frontend && npm run build

# Browser journey and error states, in mock mode (no key needed)
cd frontend
npx playwright install chromium   # once; or set PW_CHANNEL=chrome to use Chrome
npm run test:e2e

# The real guide workflow through OpenRouter (spends credits)
cd backend && uv run python live_smoke.py path/to/paper.pdf
```

### Checks performed

November 4, 2026, using `anthropic/claude-sonnet-5.5`:

- Full live journeys on one CS paper (*Attention Is All You Need*) and one biology paper (a PLOS Biology study of gut microbiota): upload, guide, chat with follow-ups, both kinds of visual, quiz, feedback, reload, and export.
- Crash recovery with the live model: killing the backend during a reply, then retrying.
- Manual review of the generated content on those two papers by the developer, not by experts in those fields.

Not tested: real users, other models, papers beyond these two, Windows, or concurrent users.

### Known limitations

- Two-column PDFs can have figure captions mixed into the extracted text.
- The app checks that cited passages exist, not that they support the claim.
- Paper search is keyword-based.
- Branching flowcharts need sideways scrolling on phones.
- Replies appear all at once rather than streaming.
- If a reply fails and you send a new message instead of clicking **Try again**, the teacher doesn't see the failed question.

## How it works

```text
React frontend <-> FastAPI backend
                     |- Guide workflow: extract PDF -> generate -> validate -> save
                     |- Teacher (LangChain agent, through OpenRouter)
                          |- read_paper_sections
                          |- create_visualization -> model call -> validate -> save
                          |- create_quiz          -> model call -> validate -> save
```

Start with `backend/app/teacher.py` and `backend/app/generation.py`. Prompts are in `backend/app/prompts/`, and the interface is in `frontend/src/components/`. To run the servers separately, for example to get automatic reloads:

```sh
cd backend && uv run uvicorn app.main:app --reload
cd frontend && npm run dev
```

The backend reloads on Python changes only, so restart it after editing a prompt.

See `PROJECT_GOALS.md` for the project's goals and `MVP_IMPLEMENTATION_PLAN.md` for the plan.
