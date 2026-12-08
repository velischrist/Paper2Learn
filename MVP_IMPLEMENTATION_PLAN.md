# Paper2Learn — simple MVP implementation plan

> **Update, December 8, 2026:** Four more tools are built as plug-ins: equation breakdowns, big pictures, primers and Linkup puzzles. Each learner starts with 2 to 5 of the six tools, picked from their background, and a color theme; only the learner changes them. See `PROJECT_GOALS.md` and the README.

> **Reading and usage refinements:** Inline terms preview their definitions on hover/focus and navigate to fully visible glossary entries on click. Chat renders safe Markdown, code blocks, and LaTeX; guide, glossary, and quiz text also render equations. The usage badge reports confirmed cumulative charges only, with reservations in its details. Capped mode uses the shared allowance; explicitly uncapped mode shows session charges. The current $5 cap remains the default.

> **Demo readiness, November 5, 2026:** Reuse the guide for a paper-specific chat introduction and a primary “Walk me through the main idea” action. Follow-up messages carry the selected visual, quiz, or explicitly selected argument step, shown in an “Asking about” label. Save canonical selection references with messages, preserve them on retries, and resolve only content belonging to that session. Keep visual code and unfinished quiz answers out of teacher context. These additions require no extra startup generation.

> **Update, November 5, 2026:** The user approved the UI cleanup and $5 cumulative API testing budget described in `PROJECT_GOALS.md`. The glossary now previews on hover and pins on click; guide details are progressively disclosed; artifacts have compact title selectors and a focus view; chat suggestions move into a learning-tools menu. Budget reservations must cover every actual paid request, including repairs and teacher tool rounds. Older UI descriptions below are historical.

> **Update, November 4, 2026:** All four milestones are built. These later decisions override this plan where they conflict:
>
> - Chat is the main interface. The guide, PDF, visuals, and quizzes are artifacts in a switchable panel, so visuals and quizzes no longer appear in a learning area or in chat.
> - `create_visualization` takes a brief, and a specialist model writes the visual as code, with no prescribed format. Generated code runs only in a sandboxed iframe with no network access, after a headless browser check with one repair attempt. This replaces "do not execute generated code" and the structured diagram and comparison specifications.
> - `create_quiz` takes only a learning objective, and both specialists read the whole paper. Visuals and quizzes have their own model settings, `OPENROUTER_VISUAL_MODEL` and `OPENROUTER_QUIZ_MODEL`.
> - Citations are optional. Missing ones are fine, and unknown ones are dropped without a repair.

Updated November 4, 2026. This is the current coding-agent handoff and supersedes the earlier, more extensive plan. Keep the implementation small, readable, and easy to change. Application implementation has not started in this planning conversation.

## 1. What to build

A learner uploads one text-based research PDF and optionally describes their background. The app creates a short summary, a glossary, and a flowchart of the paper's argument. A teacher chat answers questions and creates visuals or quizzes on request.

- Desktop: learning content on the left, teacher chat on the right. Stack on mobile.
- “Terms to know” stays in the top-right header, collapsed until clicked. Open a popover; support Close, outside click, Escape, and keyboard access.
- “Show me visually,” “Quiz me,” and “Explain more simply” are suggested messages **inside chat**, using the same path as typed messages.
- Visuals appear in the learning area; quiz questions and feedback appear in chat.
- Source links show the supporting passage and PDF page.

## 2. Stack and LLM access

- **Backend:** Python, FastAPI, LangChain `create_agent`, Pydantic, pypdf.
- **Frontend:** React, TypeScript, Vite; HTML/SVG components for visuals.
- **Storage:** SQLite for sessions/content and a local directory for uploaded PDFs.
- **LLM provider: OpenRouter. The user already has an OpenRouter API key available.** Load it from backend environment variable `OPENROUTER_API_KEY`. Never commit it or send it to the browser. Providing a key is not a claim that it has already been configured locally.
- Use the current LangChain OpenRouter integration, with one shared model configuration for the teacher and generation calls. Set `OPENROUTER_MODEL` to a supported model ID; verify tool calling and structured output with a small live test before building around it. Keep the model switchable.
- Include `.env.example`, dependency lockfiles, and short local run instructions. Fake model responses can support development/tests, but clearly label mock mode.

References: [OpenRouter LangChain integration](https://openrouter.ai/docs/guides/community/langchain), [tool calling](https://openrouter.ai/docs/guides/features/tool-calling), [structured outputs](https://openrouter.ai/docs/guides/features/structured-outputs). Capabilities depend on the selected model/provider route; verify the actual combination used.

## 3. Architecture

```text
React frontend ↔ FastAPI backend
                    ├─ Initial workflow: extract PDF → generate guide → validate/save
                    └─ Teaching agent (LangChain + OpenRouter)
                         ├─ read_paper_sections
                         ├─ create_visualization → specialist model call → validate/save
                         └─ create_quiz          → specialist model call → validate/save
```

**One agent:** the teacher chooses whether to answer or call a tool.

**Two sets of skill instructions:** visualization and quiz prompts, stored as Markdown files. Backend generation functions load these instructions and request structured output. No dynamic skill loader or autonomous subagents.

**Three tools:**

| Tool | Inputs supplied by the model | Result |
| --- | --- | --- |
| `read_paper_sections` | Passage IDs or a search query | Relevant text with passage IDs and page numbers |
| `create_visualization` | Concept, supporting passage IDs | Saved visual ID and a short description |
| `create_quiz` | Learning objective, supporting passage IDs | Saved quiz ID and a short description; no answer key |

The backend supplies the current session/paper context. Tools cannot select another user's session. Generation is one specialist model call, Pydantic validation, and at most one repair attempt. Save the result before returning its ID. React renders the saved artifact rather than interpreting teacher prose.

### Do we need other tools?

- **Web search: defer.** The first version teaches the uploaded paper. If we later add external background research, introduce a search tool and distinguish external sources from paper evidence.
- **Bash/code execution: defer.** The MVP generates visual specifications that our components render. If we later generate arbitrary HTML/JS and test it, add an isolated code execution environment, potentially managed by a visualization subagent.
- **General read/write files: defer.** Backend code already reads PDFs, loads prompts, and saves artifacts. The teacher accesses paper content through `read_paper_sections`; it does not need unrestricted filesystem access.

These limits apply to the running Paper2Learn agent. The coding agent building the application may use its normal development tools.

## 4. Minimal data and API

Define Pydantic models for these objects; use simple SQLite records with JSON fields where convenient:

- **Paper:** ID, file path, extracted passages with stable IDs and physical PDF page numbers.
- **Guide:** short summary, 5–8 glossary terms, 4–6 argument nodes with labeled edges, learning objectives, limitations, source references.
- **Visual:** ID, title, caption, source references, and a structured diagram/comparison specification. Start with these two renderers; charts can wait until there is a concrete paper that needs them.
- **Quiz:** ID, three multiple-choice questions, options, correct answers, explanations, sources. Keep answers server-side until submission.
- **Session:** paper/guide IDs, background, messages, artifacts, quiz attempts, optional feedback.

Minimal endpoints:

| Endpoint | Purpose |
| --- | --- |
| `POST /sessions` | Upload PDF/background; create and start preparing a session |
| `GET /sessions/{id}` | Restore content, conversation, and status |
| `POST /sessions/{id}/messages` | Send a typed message or chat suggestion |
| `GET /sessions/{id}/artifacts/{artifact_id}` | Fetch a public visual/quiz representation |
| `GET /sessions/{id}/sources/{passage_id}` | Show the original supporting passage/page |
| `POST /sessions/{id}/quizzes/{quiz_id}/answers` | Grade an answer and return feedback |
| `POST /sessions/{id}/feedback` | Save optional clarity/enjoyment feedback |

Use a single-process background task and simple status polling for slow generation. Persist completed content and messages so refresh works. Allow one generation operation per session at a time. Show clear failure/retry states; after a server restart, mark unfinished work interrupted rather than silently rerunning it. No separate job platform or elaborate recovery framework.

Use LangChain conversation state with a compatible persistent checkpointer. Keep canonical artifacts and public conversation in application storage. Avoid duplicate writes when the client retries the same request ID.

## 5. Basic correctness

- Initial workflow: extract page-indexed text → generate summary/glossary/argument graph → validate/save. These sections are always generated; do not leave that decision to the teacher.
- Start with readable PDFs up to 20 MB and 30 pages. Reject unreadable/scanned PDFs and inputs exceeding the selected model's context budget with a useful message. Never silently truncate the paper.
- Paper-specific claims and generated questions/visuals should cite stored passages. Check that cited IDs belong to the current paper. Distinguish background knowledge and illustrative examples from paper claims.
- Validate graph edges and required fields. Do not execute generated code or render raw model HTML.
- Source-ID/schema checks do not establish scientific accuracy. Manually review output on the pilot papers; defer an automatic reviewer agent and multi-stage review pipeline.
- Keep correct quiz answers out of public session/artifact responses and teacher tool summaries. Grade in backend code; record retries separately.
- Configure a finite agent iteration limit and request timeout. Allow only one output-repair attempt. On failure, retain the working guide and show an actionable error.
- Keep keys in backend environment variables. Preserve existing `user-testing/` files. Target a local/private pilot, not public deployment.

## 6. Small repository layout

```text
backend/app/
  main.py          # routes and app lifecycle
  schemas.py       # guide, visual, quiz, session contracts
  storage.py       # SQLite and PDF storage
  ingestion.py     # extract passages/pages
  models.py        # shared OpenRouter model configuration
  teacher.py       # create_agent and its three tool wrappers
  generation.py    # initial guide, visual, quiz generation/validation
  prompts/         # teacher, guide, visualization, quiz instructions
frontend/src/
  App.tsx
  api.ts
  components/      # upload, guide, glossary, chat, source viewer, visual, quiz
```

Split files further only when they become hard to read. Avoid introducing generic frameworks for this small app.

## 7. Build in four milestones

1. **Upload → guide.** Set up Python/React/OpenRouter, extract a PDF, generate the base guide, and render the glossary popover and flowchart. Verify source links and reload persistence.
2. **Teacher chat.** Add `create_agent`, paper-reading tool, conversation state, and typed messages. Verify a follow-up uses earlier context and sources.
3. **Visuals and quizzes.** Add both generation tools and chat suggestions. Verify a visual renders and a three-question quiz produces feedback without leaking answers.
4. **Pilot checks.** Test one CS and one biology paper initially, fix observed problems, add optional feedback and a simple local JSON export of quiz attempts, feedback, generation duration, and token usage where available. Document how to run and test the app.

For user studies, explain what is collected. Keep pre/post learning assessments separate from generated practice quizzes; administer them outside the application initially. No assessment dashboard or study platform needed.

## 8. Done means

- A real PDF completes the full upload → guide → chat → visual → quiz journey through OpenRouter.
- The glossary stays collapsed until opened; visual/quiz suggestions are in chat.
- Sources resolve to the right paper/pages; quizzes grade correctly; reload restores completed work.
- Basic tests cover malformed outputs, source IDs, quiz answer visibility/grading, duplicate submissions, and one browser journey including error states. Use fake responses in automated tests; run a separate live-model smoke test.
- Manually inspect output on the two pilot papers and check desktop/mobile layout. Report model quality limitations honestly.
- README explains setup, environment variables, running, and the checks actually performed. If live credentials or papers are unavailable, identify the remaining verification rather than claiming completion.

## Coding-agent handoff

> Read AGENTS.md, PROJECT_GOALS.md, and MVP_IMPLEMENTATION_PLAN.md, then implement this simple MVP in the four milestones above. This plan supersedes earlier detailed proposals. Use Python/FastAPI, React, LangChain create_agent, and OpenRouter; the user has an OpenRouter key, loaded server-side as OPENROUTER_API_KEY. Keep OPENROUTER_MODEL configurable. Build one teacher with three tools, and use bounded specialist model calls for visuals/quizzes. Keep visual/quiz requests inside chat and the glossary in a collapsed top-right popover. Preserve existing prototypes. Favor small, readable modules and essential checks. Do not add web search, bash, general filesystem tools, subagents, code execution, production infrastructure, or public deployment. Complete available work and clearly report any missing live verification.
