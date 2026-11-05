# Paper2Learn

Upload a research paper and talk it through with an AI teacher. The chat is the main view. Beside it is a panel of artifacts you can switch between: a guide to the paper, the PDF, and any visuals and quizzes the teacher makes for you.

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

1. Upload a paper. It must be a PDF with selectable text, at most 30 pages and 20 MB. For a quick test, use [Attention Is All You Need](https://arxiv.org/pdf/1706.03762). The guide takes about 30 seconds and opens in the panel on the right.
2. Open **Terms to know** at the top right, and click a page link such as `p. 6` to see the source passage. The **Paper** tab shows the PDF.
3. Ask the teacher a question, then a follow-up that depends on the first answer.
4. Click **Show me visually**. A specialist writes a simple visual as code. It opens in the **Visualizations** tab, and you can ask the teacher to change it.
5. Click **Quiz me** and answer in the **Quizzes** tab. A wrong answer gets one more try. Then ask the teacher why you got it wrong.
6. Click **Explain more simply**.
7. Reload the page. Your work comes back, because the session ID is in the URL.
8. Fill in the optional feedback at the bottom of the **Guide** tab.

## If something goes wrong

| What you see | What to do |
| --- | --- |
| `Missing 'uv'` or `Missing 'npm'` | Install the tools listed above, then open a new terminal. |
| `Add your key to OPENROUTER_API_KEY` | Put your key in `backend/.env`, or run `./dev.sh --mock`. |
| `Port 8000 is in use` | Stop the other app, or run `BACKEND_PORT=8001 FRONTEND_PORT=5174 ./dev.sh` and open port 5174. |
| "OpenRouter rejected the API key" | Check the key in `backend/.env`, then restart. |
| "too few credits" | Add credit on OpenRouter. |
| "OpenRouter rejected the request" | The model may not support structured outputs and tool calling. Change `OPENROUTER_MODEL`. |
| `Could not install Chromium` | Install Chrome, or run `uv run playwright install chromium` in `backend`. Without a browser, visuals still work but aren't test-run first. |
| "It looks scanned" | The PDF is an image. Use one with selectable text. |
| A reply or guide fails | Click **Try again**. Details are in the terminal. |

## Configuration

Settings go in `backend/.env`. Restart the app after changing them.

| Variable | Purpose | Default |
| --- | --- | --- |
| `OPENROUTER_API_KEY` | Your key. It stays in the backend. | Required |
| `OPENROUTER_MODEL` | The teacher and guide. Needs structured outputs and tool calling. | `anthropic/claude-sonnet-5.5` |
| `OPENROUTER_VISUAL_MODEL` | Writes visuals. Needs structured outputs. | `anthropic/claude-sonnet-5.5` |
| `OPENROUTER_QUIZ_MODEL` | Writes quizzes. Needs structured outputs. | `anthropic/claude-opus-5.5` |
| `OPENROUTER_TIMEOUT_SECONDS` | Timeout for teacher and guide requests. Visuals and quizzes get 6 minutes. | 180 |
| `PAPER2LEARN_MAX_INPUT_TOKENS` | Longer papers are rejected, never cut short. | 120000 |
| `PAPER2LEARN_MOCK_LLM` | `true` uses fake content. | `false` |
| `PAPER2LEARN_DATA_DIR` | Where the databases and PDFs go. | `backend/data` |

Only these default models have been through full testing. If the provider's content filter stops a visual or quiz reply, which has happened on a harmless biology paper, that call falls back to `OPENROUTER_MODEL`. The export records which model actually ran.

In testing, a guide took 20–36 seconds, a chat reply about 5 seconds, a new visual about 25 seconds, and a quiz 15–25 seconds. A full session with two visuals and a quiz cost an estimated $0.40–$0.70, based on token counts and OpenRouter's listed prices.

## Running a pilot

**What the app stores.** `backend/data` holds uploaded PDFs, backgrounds, conversations, generated content including visual code, quiz answers, feedback, and generation times and token counts. It stays on the computer running the app and is ignored by git. Delete the folder to erase everything.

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
# Backend, with fake model responses and a real headless browser for visual checks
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

November 4, 2026, using the default models:

- Full live journeys through the chat and artifact panel on one CS paper (*Attention Is All You Need*) and one biology paper (a PLOS Biology study of gut microbiota): upload, guide, chat with follow-ups, generated visuals and revisions, quiz, Paper tab, reload, and export.
- Generated visuals run through the real pipeline, including the browser check, on both papers.
- Crash recovery with the live model: killing the backend during a reply, then retrying.
- Manual review of generated content on those two papers by the developer, not by experts in those fields.

Not tested: real users, other models, papers beyond these two, Windows, or concurrent users.

### Known limitations

- Two-column PDFs can have figure captions mixed into the extracted text.
- The app checks that cited passages exist, not that they support the claim.
- Paper search is keyword-based.
- A generated visual passing its automatic run shows that it works, not that it's accurate. Review visuals by using them.
- Branching flowcharts need sideways scrolling on phones, and most phone browsers can't show a PDF inside a page, so the Paper tab links to it.
- Replies appear all at once rather than streaming.
- If a reply fails and you send a new message instead of clicking **Try again**, the teacher doesn't see the failed question.

## How it works

```text
React frontend <-> FastAPI backend
                     |- Guide workflow: extract PDF -> generate -> validate -> save
                     |- Teacher (one LangChain agent, through OpenRouter)
                          |- read_paper_sections
                          |- create_visualization -> specialist writes code -> test-run -> save
                          |- create_quiz          -> specialist call -> validate -> save
```

The teacher decides what to do and gives the specialist a brief. The specialist has the whole paper but not the chat, and the code never enters the teacher's conversation.

Generated code is untrusted. It runs only inside a sandboxed iframe with a unique origin and no network, so it can't reach the app or anything else (`backend/app/visuals.py`). Before saving, a headless browser loads it, moves its controls, and sends any errors back to the specialist for one repair. If it still fails, the teacher explains in words instead.

Start with `backend/app/teacher.py` and `backend/app/generation.py`. Prompts are in `backend/app/prompts/`, and the interface is in `frontend/src/components/`. To run the servers separately, for example to get automatic reloads:

```sh
cd backend && uv run uvicorn app.main:app --reload
cd frontend && npm run dev
```

The backend reloads on Python changes only, so restart it after editing a prompt.

See `PROJECT_GOALS.md` for the project's goals and `MVP_IMPLEMENTATION_PLAN.md` for the plan.
