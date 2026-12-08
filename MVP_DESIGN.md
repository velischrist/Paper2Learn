# Paper2Learn — MVP design summary

> **Update, December 8, 2026:** Four more tools are built as plug-ins: equation breakdowns, big pictures, primers and Linkup puzzles. Each learner starts with 2 to 5 of the six tools, picked from their background, and a color theme; only the learner changes them. See `PROJECT_GOALS.md` and the README.

> **Update, November 4, 2026:** The MVP is built. Since this summary was written, chat became the main interface, with the guide, PDF, visuals, and quizzes as switchable artifacts. Visuals are now code written by a specialist model and run in a sandbox, replacing the diagram and comparison specifications. Citations are optional. See `PROJECT_GOALS.md` and the README. Text below that conflicts with this note is out of date.

Updated November 4, 2026. The user has requested a small, understandable MVP that can be iterated on quickly. `MVP_IMPLEMENTATION_PLAN.md` is the current coding-agent handoff and supersedes the earlier detailed proposal.

## Learning experience

Upload one research PDF and optionally describe your background. Get a short plain-language summary, prerequisite glossary, and flowchart of the core argument. Ask the teacher questions, request a visual, or take a short quiz.

- Learning content on the left and teacher chat on the right; stack on mobile.
- Glossary in a persistent top-right “Terms to know” control, closed by default and opened as a dismissible popover.
- “Show me visually,” “Quiz me,” and “Explain more simply” are suggestions inside chat, not standalone page actions.
- Requested visuals appear in the learning area. Quizzes and feedback appear in chat.
- Source links show supporting paper passages and page numbers.

## Architecture

One LangChain teaching agent, with three tools:

1. `read_paper_sections`: retrieve passages from the uploaded paper.
2. `create_visualization`: call a bounded generation function using specialist instructions, validate, and save a visual.
3. `create_quiz`: call a bounded generation function using specialist instructions, validate, and save a quiz.

The generation functions use separate model calls, not autonomous subagent loops. Skill instructions are reusable prompts, not executable agents. Initial summary/glossary/flowchart creation is a fixed backend workflow.

Start with diagram and comparison specifications rendered through React HTML/SVG components. General generated HTML/JS, code execution, subagents, and Deep Agents can be revisited if richer visuals require them.

## Stack and scope

Python/FastAPI backend, React/TypeScript frontend, Pydantic output validation, SQLite/local PDF storage. Use **OpenRouter for all LLM calls; the user has an API key available**. Load `OPENROUTER_API_KEY` only in the backend and keep `OPENROUTER_MODEL` configurable. Verify tool-calling and structured-output support for the selected model.

The running teacher does not initially need web search, bash, or general file tools. Backend code handles PDF access, prompt loading, and artifact storage. Add external search only when external research becomes part of the learning experience; add isolated code execution only if visuals require generated code.

Keep basic schema/source checks, one repair attempt, clear errors, conversation persistence, and manual content review. Defer elaborate job recovery, automatic review agents, charts without a demonstrated need, and study dashboards. See the implementation plan for the minimal data/API contracts and four milestones.

## Evaluation

Start with one CS and one biology paper. Manually review claim accuracy, sources, diagram clarity, and quiz correctness. Collect optional enjoyment/clarity feedback and export quiz attempts plus basic generation metrics. Keep human-reviewed pre/post assessments separate from practice quizzes and administer them outside the app initially. Pilot usability and practice scores alone do not establish causal learning improvement.

This revision changes the plan and documentation only; no application code has been implemented.
