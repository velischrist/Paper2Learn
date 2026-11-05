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

---

Saved from the project description supplied by the user on November 3, 2026. This file is the durable reference for the project's purpose and goals; update it when the user explicitly changes those goals.
