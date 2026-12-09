# Paper2Learn

Upload a research paper and talk it through with an AI teacher. The chat is the main view. Beside it is a learning panel where you can switch between a guide to the paper, the PDF, and what the teacher makes for you: visuals, quizzes, equation breakdowns, big pictures, primers and Linkup puzzles.

This is a course project for local use and small pilot studies. It has no user accounts, so don't put it on the public internet.

## Quick start

You need:

- macOS or Linux (on Windows, use WSL)
- [uv](https://docs.astral.sh/uv/getting-started/installation/), which also installs the right Python
- [Node.js](https://nodejs.org/en/download) 20 or later, with npm; use a supported LTS release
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

Wait for **Paper2Learn is ready**, then open **http://localhost:5173**. The launcher waits for the backend before starting the interface and stops if either server fails. Press `Ctrl+C` in the terminal to stop.

**No API key?** Run `./dev.sh --mock` to try the interface with fake content. A banner marks everything as fake, and no model is called. In mock mode, chat messages containing "quiz", "visual", "equation", "picture", "assumes" or "linkup" create fake examples, for tools that are turned on.

### Taking part in the human study

Start with the [participant guide](survey.md), [PDF guide](survey.pdf), and [video walkthrough](study-walkthrough.mp4) for ZIP setup, one-time installation steps, and the study walkthrough. GitHub access is not needed when using the ZIP.

After extracting the ZIP or cloning, run **`./study.sh`** from the project folder. It asks for your OpenRouter key once if needed, downloads the two fixed study PDFs, starts all three local services, and opens the study in your browser. Use the participant code given to you by the person who invited you; the study prepares your assigned learning pages automatically after each prequiz. Click **Start learning** to open the page and start its countdown together; at ten minutes it locks and returns you to the questionnaire. Quiz answers, six software ratings, and the final preference are required; “I don’t know” and “No preference / Not sure” remain available, and written comments stay optional. At the end, click **Download results ZIP** and send that file to the person who invited you. Results are saved locally; they are not submitted automatically.

For a free rehearsal, run **`./study.sh --demo`**. This uses fake model responses and separate study/app data. The launcher offers six assigned codes by default; the team can set `--participants 4` or another count, using the same count on everyone's installation. Keep the terminal open during the study, then press `Ctrl+C` to stop all services. Restart the same command to resume. Node 20+, npm, uv and curl are needed; project dependencies install automatically on the first run. See the [human study runbook](evaluation/human/README.md) for setup, assignments and exports. Ordinary **`./dev.sh`** use remains independent of the study.

## What to try

1. Upload a paper. It must be a PDF with selectable text, at most 30 pages and 20 MB. Optionally describe your background; it picks your starting tools and color. For a quick test, use [Attention Is All You Need](https://arxiv.org/pdf/1706.03762). The guide takes about 30 seconds and opens in the panel on the right.
2. Hover over an underlined term (or focus it with the keyboard) for a small definition bubble. Click it to open the glossary and bring the full entry into view. Hover over **Glossary** to preview the whole glossary, or click it to keep it open while you read and chat. Escape or Close dismisses it. Click a page link such as `p. 6` to see the source passage; the **Paper** tab shows the PDF.
3. The chat opens with the paper's title and a short introduction from its guide. Click **Walk me through the main idea** for a concise explanation of the problem, mechanism, evidence, and a limitation. Or type your own question. The buttons below it are the 2 to 5 learning tools picked from your background (Visuals and Quizzes if you gave none); **Change** shows all six. The steps below assume Visuals and Quizzes are among them.
4. Open **Learning tools** and click **Show me visually**. A specialist writes a simple visual as code. It opens in the **Visuals** tab, and you can ask the teacher to change it. Use **Previous visual** / **Next visual** to move between saved visuals, or **Browse visuals** to choose from their numbered titles and captions. Numbers follow creation order, and switching preserves each visual's controls. Use **Focus learning panel** for more room.
5. Choose **Quiz me** from **Learning tools** and answer in the **Quizzes** tab. A wrong answer gets one more try. Then ask the teacher why you got it wrong.
6. Select a visual, quiz, or argument step, then ask a follow-up such as “Explain this more simply.” The **Asking about** label above the composer shows what the teacher will receive. Clear it to return to a general conversation about the paper. On a phone, the selection stays with you when you switch back to **Chat**.
7. Reload the page. Your work comes back, because the session ID is in the URL. Saved messages retain their selected topic; resending after a connection failure preserves the original message and selection.
8. **Choose tools and color** in the header shows or hides any of the six tools and switches between eight colors. Hiding a tool keeps anything you made with it. On a keyboard, Delete on a focused tool tab also hides it, and **Undo** brings it back. Only you add tools: if you ask the teacher for a hidden one, such as "quiz me", it says the tool is off and where to add it.
9. Click a step in the guide's argument map to open its explanation in a floating card. One card opens at a time, beside the step when there is room or above/below it on narrow screens. Click the same step again, use Close, or press Escape to dismiss it. The map scrolls with the guide. Expand **Share feedback** at the bottom of the **Guide** tab to leave optional ratings and comments.

On desktop, drag the divider between chat and the learning panel to resize the panes. The pointer changes to a horizontal resize cursor. You can also focus the divider with Tab and use the left/right arrow keys; Home and End move to the limits. Double-click to restore the default layout. The browser remembers your preferred split.

Drag **Glossary** itself anywhere in the learning panel, whether it is open or closed. It stays where you drop it, in the same relative spot when the panel resizes, and this browser remembers it. The popover opens toward the side with more room and stays inside the panel. Clicking still pins or closes it. You can also focus the button and use the arrow keys to move it (Shift moves further); Home returns it to the top right. When the learning panel is closed, the glossary uses the visible chat area.

Chat supports Markdown, including bold text, lists, tables, links, and fenced code blocks. Equations render with `$...$` / `$$...$$` or `\(...\)` / `\[...\]`. Guide text, argument-map labels, glossary definitions, quizzes, and visual captions also render equations. Code stays literal, and Markdown content cannot execute HTML.

Generated visuals include an offline math renderer inside their sandbox, including for equations that change when you move a control. No external scripts or fonts are needed. Math needs LaTeX delimiters; existing plain-text formulas are not automatically rewritten.

## If something goes wrong

| What you see | What to do |
| --- | --- |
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
| `OPENROUTER_IMAGE_MODEL` | Paints big pictures. | `google/gemini-2.5-flash-image` |
| `OPENROUTER_VISION_MODEL` | Finds each part in a big picture's painting. | `google/gemini-4-hydrogen` |
| `OPENROUTER_TIMEOUT_SECONDS` | Timeout for teacher and guide requests. Visuals and quizzes get 6 minutes. | 180 |
| `PAPER2LEARN_MAX_INPUT_TOKENS` | Longer papers are rejected, never cut short. | 120000 |
| `PAPER2LEARN_API_BUDGET_USD` | Cumulative app allowance across sessions and restarts. `0` blocks paid calls; explicit `none` disables the cap. | 5.00 |
| `PAPER2LEARN_MOCK_LLM` | `true` uses fake content. | `false` |
| `PAPER2LEARN_DATA_DIR` | Where the databases and PDFs go. | `backend/data` |

Only these default models have been through full testing. If the provider's content filter stops a visual or quiz reply, which has happened on a harmless biology paper, that call falls back to `OPENROUTER_MODEL`. The export records which model actually ran.

### Testing with a budget

The header shows **confirmed cumulative charges / cap**, across all sessions. Temporary reservations appear separately in the details, so releasing a reservation does not make the displayed spend go down. Click the badge for session charges, pending reservations, and the available allowance. The default cap is **$5 total across all sessions**, not $5 per paper. Set `PAPER2LEARN_API_BUDGET_USD` in `backend/.env` to change it, then restart. Setting it to `0` blocks paid requests. Mock mode remains free.

Setting the allowance explicitly to `none` disables the cap; the badge then shows only the current session's cumulative confirmed charges, with no denominator. Outside a session it shows all-session charges. Leaving the setting absent still uses the $5 default. Calls recorded before session attribution was added remain in the global total and are shown as unassigned; their session cannot be reconstructed reliably. A failed usage refresh preserves the last known amount and marks it as stale.

Before every model request, including teacher tool rounds, repairs, and fallbacks, the backend reserves a conservative maximum estimate. It uses OpenRouter's public endpoint prices, restricts provider routing to the quoted prices, and includes the output-token limit. Confirmed response costs release the unused reservation. A timeout, missing cost, or interrupted process keeps the reservation counted because the charge is unknown. Concurrent calls share one SQLite ledger, and restarting or uploading a new paper does not reset it. Unknown or unsupported pricing blocks the request before generation.

The ledger is `backend/data/budget.sqlite3` (or inside `PAPER2LEARN_DATA_DIR`). It starts with this feature's calls; it cannot reconstruct earlier charges or spending by other applications. Keep this file when clearing paper/session data. Increasing the configured cap increases the lifetime allowance; it does not reset spending. This guard supports ordinary OpenRouter credit billing. If OpenRouter reports bring-your-own-provider-key (BYOK) billing, the app preserves the reservation and blocks further paid calls because it cannot bound that separate provider bill.

For a provider-side backstop, use a dedicated OpenRouter key with its own **$5 spending limit and no automatic reset**, configured in [OpenRouter's key settings](https://openrouter.ai/settings/keys). The local guard estimates usage conservatively and may stop early; OpenRouter is the authority for actual billing. See [OpenRouter's credit-limit documentation](https://openrouter.ai/docs/api-reference/limits).

In testing, a guide took 20–36 seconds, a chat reply about 5 seconds, a new visual about 25 seconds, and a quiz 15–25 seconds. A full session with two visuals and a quiz cost an estimated $0.40–$0.70, based on token counts and OpenRouter's listed prices.

## Running a pilot

For the December human pilot, use the optional [human evaluation kit](evaluation/human/README.md): a configurable participant count, two CS papers, one basic paper-chatbot session and one Paper2Learn session each, ten minutes per paper. It includes the baseline chatbot, condition assignments, four repeated pre/post questions plus four new post-only application questions per paper, software surveys, saved progress, and reproducible exports. The two quiz scores are reported separately. Allow about 45–55 minutes per person.

**Without the study:** run `./dev.sh` and use Paper2Learn normally at port 5173; no study server or questionnaire is required. **With the study:** keep the app running and follow the kit's three-service setup, entering through the study at port 8766. A free study preview is `python3 evaluation/human/server.py serve --demo --participants 4` (or `6`); use `./dev.sh --mock` and the mock baseline for free learning-app rehearsals. Paper banks remain drafts for review. The software questionnaire is in [SURVEY.md](evaluation/human/SURVEY.md), and the assessment bank is in [study.json](evaluation/human/study.json).

**What the app stores.** `backend/data` holds uploaded PDFs, backgrounds, conversations, generated content including visual code, quiz answers, feedback, generation metrics, and the API budget ledger. It stays on the computer running the app and is ignored by git. Deleting the folder also resets the local budget accounting; keep `budget.sqlite3` to preserve the cumulative cap.

**What leaves that computer.** Papers, backgrounds, and messages go to OpenRouter and its model providers. Tell participants what is collected and sent before they start. The upload page says this too.

**Exporting data.** With or without the app running:

```sh
cd backend
uv run python export_data.py
```

This writes `backend/data/pilot-export.json`, or the path you pass as an argument. For each session it has the paper title and page count, whether it was mock, the number of learner messages, every quiz attempt, feedback including free-text comments, which tools were picked and which the learner ended with (and how many changes they made), and each generation's time, tokens, and model. Conversations, backgrounds, and PDFs are left out.

In the export, `attempt: 1` is a learner's first try, which is the fairer measure for scoring. A `teacher_turn` record's tokens already include any visual or quiz made in that turn, so don't add those together.

**Measuring learning.** The in-app quizzes are practice, and their scores don't show that someone learned from the app. Give separate, human-reviewed tests before and after, outside the app. Generated content can also be wrong, so review it for each paper before a study.

## Tests

For the separate quiz and visualization comparison against a plain LLM, see
[`evals/README.md`](evals/README.md). Harbor runs both systems and collects results;
the evals reuse the quiz checks, browser checks, and LLM rubrics. Install the
optional `eval` dependency group to run the free synthetic demo or export a real
dataset. Paid evals share the app's existing cumulative budget. No human-rating
or approval step is required.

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

# How personalizing picks tools for 15 sample backgrounds (about 15 small calls)
cd backend && uv run python spikes/eval_personalize.py --pdf path/to/paper.pdf
```

### Checks performed

December 8, 2026: 362 backend tests, 102 of 103 mock browser scenarios, and the production build passed. New coverage includes the equation, big picture, primer and Linkup tools, personalized tools and colors (including WCAG AA contrast for all eight colors), hiding and restoring tools, and image-call budget accounting. The one failing scenario, a touch-drag-then-tap test of the glossary, also failed before these changes.

Live checks with the default models: a big-picture spike on three papers (concept, painting and object location, with all 30 parts boxed correctly), and runs of every tool on the TESSERA paper in the app. Tool picking was checked on one background ("I love art and have no STEM background" gave Big picture, Primers and Visuals). Not yet run live: the 15-background check script (`spikes/eval_personalize.py`) and the latest Big picture scoping change.

November 6, 2026: 186 backend tests, 66 mock browser scenarios, and the production build passed, covering budget accounting, recovery, UI interactions, Markdown/LaTeX, and sandbox restrictions. Headless rendering checks and desktop/mobile screenshot reviews were included. No paid model calls were made; the updated prompts and budget transport have not been live-tested.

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
                     |    '- beside it: personalize -> score 6 tools -> rules in code -> save
                     |- Teacher (one LangChain agent, through OpenRouter)
                          |- read_paper_sections
                          |- create_visualization -> specialist writes code -> test-run -> save
                          |- create_quiz          -> specialist call -> validate -> save
                          |- plug-in tools (backend/app/tools), such as:
                             create_equation_explainer -> specialist call -> validate -> save
                             create_big_picture        -> concept call -> paint -> find parts -> save
                             create_primer             -> specialist call -> validate -> save
                             create_linkup            -> specialist call -> validate -> solver check -> save
```

The teacher decides what to do and gives the specialist a brief. The specialist has the whole paper but not the chat, and the code never enters the teacher's conversation.

Generated code is untrusted. It runs only inside a sandboxed iframe with a unique origin and no network, so it can't reach the app or anything else (`backend/app/visuals.py`). Before saving, a headless browser loads it, moves its controls, and sends any errors back to the specialist for one repair. If it still fails, the teacher explains in words instead.

**Your tools and color.** Six tools are more than most learners need at once, so each learner starts with 2 to 5 of them (`backend/app/personalize.py`). While the guide is written, a second, small call runs beside it on its own thread. It reads only the background and the paper's opening, scores each tool from 0 to 3 with a one-line reason, and suggests a color. The prompt asks what the learner would enjoy and learn from, not what they already know: a computer scientist who knows the math may want equations more, an artist may learn more from the big picture, and every tool already adjusts its depth to the background. Code then decides, so the result is predictable:

- No background: Visuals and Quizzes in blue, and no call.
- A tool the learner names, such as "quiz me", "I love math" or "I like puzzles", is always picked; negated mentions such as "not a math person" don't count. A color counts only when named as one ("favorite color: green").
- Otherwise every tool scoring 2 or more, best first, kept between 2 and 5.
- If the call fails, is over budget, or is still running 20 seconds after the guide is done, the session opens with those rules alone. The session never fails because of it.

The chat's starting buttons and **Learning tools** show the learner's tools, best fit first. Only the learner adds a tool, in **Choose tools and color**. The teacher is told which tools are off, and a middleware in `backend/app/teacher.py` refuses a hidden tool even if the model calls it, so nothing is made and the teacher says where to add it instead. Hiding a tool hides its tab only; its artifacts stay saved, and clicking an old card from a hidden tool opens the dialog to add it back. The eight colors set the accent, the near-white page and chat bubbles (each with a faint trace of the tint opposite the accent: cream with blue), and a contrasting tint for things set apart, such as Linkup's outsiders and the primer's "Background" badge. Warnings and right/wrong answers keep their usual colors. Each passes WCAG AA contrast (`frontend/src/themes.ts`, checked in `e2e/themes.spec.ts`). Sessions from before this change show all six tools.

**Equation breakdowns.** Choose **Break down an equation** from **Learning tools**, or ask for one. A specialist rewrites one equation from the paper in LaTeX, marks its meaningful parts, and explains each. In the **Equations** tab, hover over or tap a part, or use the buttons below it, to see what that part does. PDF text extraction garbles math, so the equation is reconstructed: check it against the page link.

**Big pictures.** Choose **Show the big picture** from **Learning tools**, or ask how the pieces of an idea fit together. It paints the paper's overall method, unless you name a section, result or idea. It takes about a minute and costs roughly $0.10 to $0.20. Three model calls make it, each checked by code (`backend/app/tools/picture.py`):

1. **Concept.** The visual model turns the idea into one everyday metaphor scene, with 3 to 6 parts. Each part names the object that paints it, a clue for the game, and the passages it comes from. The scene may not ask for writing or counts, which painters garble.
2. **Paint.** An image model (`OPENROUTER_IMAGE_MODEL`) paints the scene from a prompt the code writes. The painting is saved beside the artifact as a WebP of at most 1600 px.
3. **Find the parts.** A vision model (`OPENROUTER_VISION_MODEL`) boxes each object. Bad boxes get one repair; a missing object, or writing in the painting, gets one repaint.

In the **Big picture** tab, **Explore** spotlights an object when you hover or tap it, and says which part of the paper it stands for and its role in the whole. **Find it** gives one clue per part; tap the object it describes. A small object inside a larger one gets the tap, and tiny objects get a larger tap area. Image and vision calls go through the same API budget guard as text: it pins one endpoint, reserves the worst case first, and skips slower "flex" tiers.

**Primers.** Choose **Teach me what the paper assumes** from **Learning tools**, and the teacher picks the background concept you most likely lack; or name one, such as "teach me the basics of Barlow Twins". A specialist writes a short textbook chapter in the **Primers** tab: why the paper needs the concept, 2 to 4 short sections, a worked example, three takeaways, how the paper uses it, and two questions whose answers you reveal. The glossary says what a term means in a sentence or two; a primer teaches how the idea works. The chapter is marked as background knowledge, and every claim about the paper itself cites a passage, checked in code (`backend/app/tools/primer.py`).

**Linkup.** Choose **Play Linkup** from **Learning tools**, or ask for a game, on the whole paper or one section of it. The board has 12 tiles on that topic: 9 form 3 groups of 3, each group tied to one concept in the paper, and 3 are outsiders the paper never mentions, each resembling one of the groups. The outsiders count as a fourth group, "Not in this paper", and are meant to be slightly tricky: the same kind of thing as their group, from the same field. Once three groups are found, the fourth completes itself. Select three tiles and **Submit**; a near miss says "Two of three are right", a repeated guess costs nothing, and you have four mistakes. Each solved group shows its concept, its difficulty (*Warm-up*, meant to be obvious, *Steady* or *Close reading*) and why, with a page link. The specialist only writes the puzzle, worded for the learner's background, and the game is ordinary code. Code checks that every group term is quoted from the paper and that no outsider appears in it. A second call then solves the board without the answer key; if it reads the board differently, the puzzle is written once more with that feedback (`backend/app/tools/linkup.py`). The format is a generic grouping game in the app's own design, not a copy of any newspaper's game.

**Adding a tool.** Visuals and quizzes are wired in directly. Newer tools are plug-ins, so adding one doesn't touch storage, the teacher, or the panel:

1. Write `backend/app/tools/<name>.py`, with its schema, specialist call, `@tool` function, mock and a `KIND`, and its prompt in `backend/app/prompts/`. `equation.py` is the example.
2. Add its `KIND` to `backend/app/tools/__init__.py`.
3. Write `frontend/src/tools/<name>/`, with its card and tab settings, and add it to `frontend/src/tools/registry.ts`.

The tool then gets a tab, a Learning tools button, chat cards, "Asking about" selection, mock mode and the API budget guard. `backend/tests/test_equation_tool.py` includes a test that plugs in a made-up tool.

Start with `backend/app/teacher.py` and `backend/app/generation.py`. Prompts are in `backend/app/prompts/`, and the interface is in `frontend/src/components/`. To run the servers separately, for example to get automatic reloads:

```sh
cd backend && uv run uvicorn app.main:app --reload
cd frontend && npm run dev
```

The backend reloads on Python changes only, so restart it after editing a prompt or the bundled visual-rendering assets.

See `PROJECT_GOALS.md` for the project's goals and `MVP_IMPLEMENTATION_PLAN.md` for the plan.
