# Paper2Learn: Interactive Research Communication

## Project purpose

Build an agent that turns a research paper—or potentially a research topic—into interactive visualizations and games that help people understand the research more deeply while being enjoyable to use.

## Background and motivation

In [Paper2Agent](https://www.nature.com/articles/s41586-026-11044-y), Miao et al. describe a system that takes a paper and its codebase and produces a chatbot that users can interact with to understand the paper.

This project explores a richer, multimodal extension: an agent that automatically designs visualizations and/or games for research communication and understanding. The motivation includes recent trends on X of people feeding papers into AI tools to create interactive explanations.

## Goal 1: Build the agent system

Build an agent system that efficiently and reliably creates interactive visualizations. Explore games and other interactive experiences when they help explain the research.

## Goal 2: Evaluate learning and enjoyment with users

Evaluate the system with users on papers they are unfamiliar with. Gain hands-on experience user-testing agents when user preferences are ambiguous.

The evaluation should gather evidence to answer:

- Does the agent promote research understanding?
- Are its interactive experiences fun to use?
- Can we collect data that supports these conclusions?

## Guiding principle

Judge design and implementation choices by how well they support reliable interactive experiences and measurable research understanding, alongside user enjoyment.

## Team-agreed MVP scope

As clarified on November 4, 2026, build an AI teacher for research papers. Start with a chat interface where a learner supplies a paper. Return a simple learning page containing prerequisite terminology, a short plain-language summary, and a flowchart of the paper's core argument. Give the agent access to visualization and quiz skills or subagents. Initially prioritize static visualizations that can render in the webpage, alongside conversational guidance and quizzes.

Try the MVP with a few computer science and biology papers, evaluating whether the explanations, visualizations, and quizzes help unfamiliar readers learn and enjoy the experience. Python is the intended agent language; React is a candidate frontend.

The agreed MVP architecture uses one LangChain teaching agent with tools for reading paper sections, creating a visualization, and creating a quiz. The generation tools wrap bounded specialist model calls with reusable instructions, validation, and persistence; autonomous subagents are deferred. Initial summary/glossary/flowchart generation is a fixed workflow. Visual and quiz requests belong in the chat interface. The glossary remains available through a collapsed top-right control that opens a popover.

See `MVP_DESIGN.md` for the agreed design and `MVP_IMPLEMENTATION_PLAN.md` for the concrete coding-agent handoff. The initial implementation targets text-based PDF uploads, a Python backend, and a React frontend. Evaluation methods and success thresholds remain team decisions. The November 4 request formalizes the implementation plan; application coding has not started in this planning conversation.

The user explicitly prioritizes a simple, understandable MVP that is easy to iterate on. Use OpenRouter for LLM calls; the user has an OpenRouter API key available. Keep the key in backend environment configuration and the model configurable. The simplified implementation plan supersedes the earlier extensive specification. Initially defer web search, general filesystem tools, and shell/code execution for the running teacher; ordinary backend code handles paper access and storage.

On November 4, 2026, after the MVP was built, the user made these decisions, which supersede the static-visual and page-layout parts above:

- Chat is the main interface. The guide, PDF, visuals, and quizzes are artifacts of the conversation, shown in a panel on the right that the learner switches between, a bit like Claude's or ChatGPT's artifacts.
- Every visual is code written by a specialist, with no prescribed format. The specialist handles all visualization, which also keeps code out of the teacher's context. For now, keep visuals simple: a clear figure, not an interactive app.
- Visuals are grouped under one Visualizations tab, and quizzes under one Quizzes tab.
- Keep generation prompts simple, use strong models for visuals and quizzes, and do not over-prescribe them. Citations are optional.

On November 5, 2026, the user approved a UI cleanup: a floating glossary that previews on hover and stays open when clicked; glossary definitions accessible from terms in the guide and chat; a shorter guide with selectable argument steps and expandable secondary sections; compact artifact title selectors with a focus view; and a learning-tools menu after chat begins. Preserve the existing chat-first workflow and evaluation features.

The user also requested a **$5 cumulative OpenRouter testing budget across all sessions**, persisted across restarts. Check and reserve budget before each paid model request, including teacher iterations and specialist repairs. Display the available budget and stop new paid calls when the remaining allowance is insufficient. Keep automated development tests free of paid model calls. The local budget guard uses conservative estimates; a matching OpenRouter key spending limit provides the provider-side backstop.

For demo readiness on November 5, 2026, the user approved a paper-specific chat introduction and a primary “Walk me through the main idea” action, reusing the existing guide without another startup model call. Connect chat to the selected visual, quiz, or explicitly selected argument step, show that scope beside the composer, and retain it with each message through retries and reloads. The server resolves selections within the session; visual code and unfinished quiz answers stay out of the teacher's context. Keep this useful for any uploaded paper, including the planned three-minute demonstration of *Attention Is All You Need*.

In subsequent UI feedback, the user requested definition bubbles over hovered terms, glossary navigation that reveals the whole selected entry, Markdown and code-block rendering, and LaTeX equations. The usage badge should show confirmed cumulative spend, with temporary reservations kept separate: all-session spend / cap when capped, and session spend alone when explicitly uncapped. Preserve the active $5 cumulative allowance unless the user changes its configuration.

On December 8, 2026, the user approved four more tools, each a teacher tool that wraps a specialist call: equation breakdowns, painted big pictures with a find-the-piece game, primers on background the paper assumes, and Linkup, a word-grouping game. Each learner starts with 2 to 5 of the six tools, chosen from their background by what they would enjoy and learn from rather than what they already know, and a color theme. The learner can change both at any time; the teacher never turns a tool on. Each tool works on the whole paper unless the learner names a section or idea.

---

On December 5, 2026, the user clarified that the standalone quiz and visualization comparison in `evals/` must be fully automated. Use programmatic validity/rendering checks and LLM rubric judgments grounded in the source papers, with no human ratings, reference-review approval, or manual evaluation requirement. Screenshots are diagnostic artifacts; the text-only judge does not assess rendered aesthetics. This artifact benchmark is separate from the broader project's user-study goal above.

The user subsequently chose Harbor for these evaluations. Use Harbor for experiment execution and results, reuse the quiz checks, browser checks, and LLM rubrics, preserve the shared cumulative budget, and remove custom infrastructure that Harbor replaces. The integration uses local external-agent and custom-verifier workers so all paid calls retain the existing app ledger; no human evaluation is introduced.

The selected three-paper pilot is *Attention Is All You Need*, *GEPA: Reflective Prompt Evolution Can Outperform Reinforcement Learning*, and *ReAct: Synergizing Reasoning and Acting in Language Models*, with two learning objectives each. Share pinned sources, case definitions, and reproducible preparation with teammates through the repository. Downloading and preparing these inputs is authorized; paid benchmark execution is deferred.

The user subsequently selected Claude Sonnet 5.5 for every eval model role and accepted approximately $5.39 in estimated new pilot charges. Keep the full-paper cases. This supersedes Opus for quiz evaluation; it does not change the application's model choices. The estimate is not a guaranteed cost ceiling or authorization for arbitrary additional spending. The exact cumulative cap and reservation headroom must be settled before paid execution; do not discard earlier charges or unresolved reservations.

The user then explicitly approved raising the shared cumulative cap to **$10** and running both paid evals. This supersedes the earlier $5 cap. Preserve all earlier charges and unresolved reservations, enforce the $10 cap, and report the pilot results and actual confirmed spending.

---

Saved from the project description supplied by the user on November 3, 2026. This file is the durable reference for the project's purpose and goals; update it when the user explicitly changes those goals.
