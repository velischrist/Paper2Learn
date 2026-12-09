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

On December 8, the user narrowed the standalone visualization LLM judge in `evals/` to **scientific correctness only**, removing objective alignment and explanatory clarity. Keep the quiz rubric and automated artifact/browser checks unchanged. This measures visualization correctness and technical reliability, not overall visual usefulness; an accurate but off-topic visual may score well. Update tests/docs without running paid evaluations.

The user also requested simpler standalone eval prompts that give generators freedom to choose what to teach and how. Use broad learning requests instead of detailed content checklists, while retaining technical output/runtime requirements and evidence-based judging. This changes the eval requests, not the application’s established generation scope.

The user subsequently extended this simplification to the application’s quiz and visualization generation prompts: remove arbitrary code-length and answer-length rules, let specialists choose the teaching approach, and allow interactive visuals or simulations when useful. This supersedes the earlier simple-figure-only restriction. Preserve the quiz schema, factual grounding, and visual runtime/rendering requirements.

## December 7 human evaluation scope

For the December 8 pilot, the user narrowed human evaluation to three participants, each spending ten minutes with each of two papers, followed by a small quiz and survey/feedback. Edward owns this preparation; Ethan is improving the UI and agent, and Veli is evaluating quizzes and visualizations using five papers, LLM rubrics, and deterministic tests. Keep the human evaluation infrastructure separate from their implementation work.

The earlier proposal and midway report describe larger controlled studies and delayed retention testing. They are historical context, not requirements for this pilot. Participants will have either CS experience or no technical background. The user tentatively selected *Attention Is All You Need* and requested options for the second paper; bundled question banks remain editable drafts, not final team selections. See `evaluation/human/README.md` for administration and analysis.

The user then clarified that **each participant uses a basic paper chatbot for one paper and Paper2Learn for the other**. The baseline supports paper Q&A without generated visualizations or quizzes. Use the same configured teacher model and existing cumulative spending guard for both systems. Assign both papers to both conditions across participants and vary order, while acknowledging that three people cannot fully balance every combination. Use the same held-out pre/post assessment for a given paper in either condition and neutral, shared survey items. Report condition, paper, order, individual changes, preferences, and failures. This is an exploratory comparison of whole learning experiences, not a statistically powered causal test or an isolated test of visualizations.

The user explicitly **scrapped the biology angle**: current paper selection and evaluation are CS-only. This supersedes earlier cross-domain CS/biology plans; historical demo records remain historical. The pilot does not test delayed retention. Do not commit or push the evaluation changes until requested.

The participant count is now flexible: the team may recruit four or six people. Generate assignments in repeating four-participant blocks, keeping one baseline and one Paper2Learn session per person. Four permits full paper/condition/order balance; six keeps each paper split evenly between conditions and each condition first equally often, with a residual paper-order imbalance. Preserve all collected records if recruitment expands and report actual participation and allocation, including incomplete runs. This supersedes the initial three-person count.

The user further requires the two papers to have similar difficulty for a better comparison. Match prerequisite burden, learning scope, and assessment reasoning demands, in addition to time and question count. The revised draft pairs *Attention Is All You Need* with *Deep Residual Learning for Image Recognition* (ResNet), replacing *Lost in the Middle* as the default. Both are neural architecture papers; this is a content-based choice, not an empirically established difficulty match. Review the paired questions and, where feasible, try both papers under the same learning condition with comparable readers before freezing the study. Retain counterbalancing, familiarity measures, paper-specific results, and the limitation that learning can transfer between papers.

The user approved keeping four repeated pre/post questions and adding fresh application questions after learning, then increased the additional bank to four per paper. Submit the repeated postquiz before revealing the four new scenarios. Report the repeated-question gain and the post-only application score separately; the latter has no pretest and is not a learning-gain measure or a remedy for pretest exposure. Keep the same paper-specific instrument in both software conditions. Allow roughly 45–55 minutes per participant with the added questions.

The user subsequently authorized committing and pushing the evaluation work to their `edward` branch after verifying that Paper2Learn runs both independently and alongside the optional study flow. This supersedes the earlier request to leave these changes uncommitted. Normal app use must not depend on the study server.

On December 8, after pulling the new learning tools, the user approved updating the human survey to include Equations, Big picture, Primers, and Linkup in feature-use and most-helpful choices, and adding the shared rating “How well did this learning approach match your background?” Keep the assessment questions unchanged and personalization enabled. Record initial and final available-tool selections from the existing Paper2Learn export, separately from self-reported feature use. The user authorized pushing this focused update and merging it into `main` without squashing the team's shared history. Participants are people the team knows: use a friendly, brief introduction and a short reference walkthrough, with clear instructions and simple data-use/skip/stop choices.

The user then approved a self-serve local study flow for friends invited by any project teammate: one `./study.sh` command, one-time API-key setup, automatic caching of fixed paper PDFs, and fresh learning sessions prepared after each prequiz using the participant's background. Preparation stays outside the learning timer. Give people assigned participant codes in advance; independent installations do not coordinate code availability. At completion or early stop, provide a participant-only results ZIP to send to **the person who invited them**, with no named recipient or Git write-access requirement. Include responses and linked app metrics, excluding credentials and unrelated sessions. Preserve ordinary app use without the survey. Leave these new changes uncommitted and unpushed while the user tests them.

The user subsequently approved connecting the learning page to an enforced ten-minute window: preparation remains outside the timer, one Start learning action opens the page and starts timing, both learning interfaces show the countdown, and expired sessions hide content and return to the post-learning questions. Persist access restrictions across reloads and enforce them in both backends while leaving ordinary unbound sessions usable without the study. Require all core pre/post and application quiz responses, retaining “I don’t know.” The v6 default also requires the six software ratings and final preference (including No preference / Not sure); background, introductory familiarity/confidence, feature questions and written feedback remain optional, and stopping must retain partial data. Keep prior instrument data intact in its old folder; these changes remain uncommitted and unpushed for local testing.

After local testing and fixes for immediate restarts and saved-session recovery, the user authorized committing and pushing the self-serve study changes to `main`. This supersedes the temporary instruction to leave them uncommitted. The user will record a short reference video and add a participant-facing `survey.md` afterward.

---

Saved from the project description supplied by the user on November 3, 2026. This file is the durable reference for the project's purpose and goals; update it when the user explicitly changes those goals.

On December 8, the user authorized a fresh **$10 allowance** for rerunning the Paper2Learn versus plain-LLM evaluations, plus the free oracle. Preserve historical charges and unresolved reservations; implement the fresh allowance by adding $10 to the currently encumbered ledger total ($9.4659493), for a cumulative cap of **$19.4659493**. This supersedes the prior $10 cumulative cap.

On December 8, the user authorized adding $10 more to complete both artifact evaluations after fixing judge failures. The cumulative cap is now $29.4659493; preserve all historical charges/reservations. Regrade saved artifacts under the repaired evaluator, without weakening evidence checks.

On December 8, the user expanded the standalone artifact benchmark to eight papers: retain the three existing CS papers, add two CS papers and three biology papers published within the preceding twenty years. This restores biology for the automated artifact benchmark only; the human-study selection stays unchanged. Audit the small quiz correctness difference against source evidence and improve the agent or evaluator where warranted, without weakening scoring or claiming superiority from this small sample.

On December 8, the user approved the additional $20 allowance and starting the frozen eight-paper artifact benchmark with progress updates. The cumulative cap is $49.4659493. Run one generation per case/system/task (64 artifacts), retain the existing bounded judge repairs, preserve prior spending/reservations, and report all outcomes including failures. Report the five newly added papers separately from the earlier development set; do not tune prompts or rubrics in response to final scores.
