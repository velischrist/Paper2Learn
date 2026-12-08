"""The teaching agent and its tools."""

import json
import logging
import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from langchain.agents import create_agent
from langchain.agents.middleware import ModelRequest, ToolCallRequest, dynamic_prompt, wrap_tool_call
from langchain.tools import ToolRuntime, tool
from langchain_core.messages import HumanMessage, ToolMessage
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.errors import GraphRecursionError

from . import generation, metrics, models, storage, tools
from .generation import GenerationError
from .schemas import TOOL_IDS, TOOL_LABELS, Paper, Passage, SessionView

logger = logging.getLogger(__name__)
PROMPT = (Path(__file__).parent / "prompts" / "teacher.md").read_text()
SEARCH_RESULTS = 6
MAX_REQUESTED_PASSAGES = 8
RECURSION_LIMIT = 13  # Each tool round takes two steps, so about six rounds.
CITATION = re.compile(r"\s*\[(p\d+-\d+(?:\s*,\s*p\d+-\d+)*)\]")


@dataclass
class TeacherContext:
    """Supplied by the backend on each turn. The model cannot choose or change it."""

    session: SessionView
    paper: Paper


def terms(text: str) -> list[str]:
    """Lowercase words, roughly stemmed so that 'clusters' matches 'clustering'."""
    words = re.findall(r"[a-z0-9]+", unicodedata.normalize("NFKC", text).lower())
    return [word[:6] for word in words if len(word) > 2]


def search_passages(paper: Paper, query: str) -> list[Passage]:
    """Rank passages by how many of the query's rarer terms they contain."""
    documents = [set(terms(passage.text)) for passage in paper.passages]
    frequency = Counter(term for document in documents for term in document)
    query_terms = set(terms(query))

    def score(document: set[str]) -> float:
        return sum(
            math.log(1 + len(documents) / frequency[term])
            for term in query_terms & document
        )

    scored = [(score(doc), passage) for doc, passage in zip(documents, paper.passages)]
    ranked = sorted((pair for pair in scored if pair[0] > 0), key=lambda pair: -pair[0])
    return [passage for _, passage in ranked[:SEARCH_RESULTS]]


@tool
def read_paper_sections(
    runtime: ToolRuntime[TeacherContext],
    query: str = "",
    passage_ids: list[str] | None = None,
) -> str:
    """Read the uploaded paper, by keyword search or by passage ID.

    Args:
        query: Keywords to search for, such as "training cost of the big model".
        passage_ids: Specific passages to read, such as ["p3-2"].
    """
    paper = runtime.context.paper
    by_id = {passage.id: passage for passage in paper.passages}
    requested = (passage_ids or [])[:MAX_REQUESTED_PASSAGES]

    found = [by_id[passage_id] for passage_id in requested if passage_id in by_id]
    if query.strip():
        found += [p for p in search_passages(paper, query) if p not in found]

    lines = [f"[{p.id}] (page {p.page}) {p.text}" for p in found]
    unknown = [passage_id for passage_id in requested if passage_id not in by_id]
    if unknown:
        lines.append(f"These passage IDs are not in this paper: {', '.join(unknown)}")
    return "\n\n".join(lines) or "No matching passages. Try different keywords."


@tool
def create_visualization(
    runtime: ToolRuntime[TeacherContext], concept: str, revise_visual_id: str = ""
) -> str:
    """Have a specialist build a visual as code. It opens in the learning panel.

    Args:
        concept: A brief for the specialist: what to show, and what this learner finds
            hard or wants to explore. It has the paper but not this conversation.
        revise_visual_id: To change an existing visual, its ID. Otherwise leave empty.
    """
    context = runtime.context
    previous = storage.get_visual(context.session.id, revise_visual_id)
    try:
        with metrics.record(context.session.id, "visual"):
            visual = generation.generate_visual(
                context.paper,
                context.session.background,
                concept,
                previous.html if previous else "",
            )
    except GenerationError as exc:
        return f"The visual could not be created. {exc}"
    storage.save_artifact(context.session.id, visual)
    # Title and caption only. The code stays out of the teacher's conversation.
    return f"Saved visual {visual.id}, titled '{visual.title}'. {visual.caption}"


@tool
def create_quiz(runtime: ToolRuntime[TeacherContext], learning_objective: str) -> str:
    """Create a three-question practice quiz. It opens in the learning panel.

    Args:
        learning_objective: What the quiz checks, such as "why attention is scaled".
    """
    context = runtime.context
    try:
        with metrics.record(context.session.id, "quiz"):
            quiz = generation.generate_quiz(
                context.paper, context.session.background, learning_objective
            )
    except GenerationError as exc:
        return f"The quiz could not be created. {exc}"
    storage.save_artifact(context.session.id, quiz)
    prompts = " ".join(question.prompt for question in quiz.questions)
    # Questions only. Answers must stay out of the teacher's conversation.
    return f"Saved quiz {quiz.id}, titled '{quiz.title}'. Its questions: {prompts}"


def quiz_results(session: SessionView) -> str:
    """Describe finished questions only, so unfinished answers stay hidden."""
    lines = []
    for quiz in session.quizzes:
        for question in quiz.questions:
            if question.finished:
                picks = ", ".join(
                    f"'{question.options[attempt.selected]}' "
                    f"({'right' if attempt.correct else 'wrong'})"
                    for attempt in question.attempts
                )
                lines.append(
                    f"- {question.prompt} The learner chose: {picks}. "
                    f"Correct answer: '{question.options[question.correct_option]}'. "
                    f"{question.explanation}"
                )
    return "\n".join(lines)


@dynamic_prompt
def teacher_prompt(request: ModelRequest) -> str:
    session = request.runtime.context.session
    guide = session.guide
    # The guide's source IDs are left out so that citations come from passages
    # the teacher actually read this conversation, not from the overview.
    summary = "\n".join(f"- {point.text}" for point in guide.summary)
    steps = "\n".join(f"- {node.label}: {node.detail}" for node in guide.argument_nodes)
    results = quiz_results(session)
    # Each plug-in tool (app/tools) brings its own rule for when to use it.
    rules = "\n".join(f"- {kind.teacher_rule}" for kind in tools.KINDS)
    return (
        f"{PROMPT}\n"
        + (f"Your other tools:\n{rules}\n\n" if rules else "")
        + learner_tools(session)
        + f"Learner's background: {session.background.strip() or 'Not provided.'}\n\n"
        f"Paper title: {guide.paper_title}\n\n"
        f"Guide summary:\n{summary}\n\n"
        f"Guide's outline of the argument:\n{steps}"
        + (f"\n\nFinished quiz questions:\n{results}" if results else "")
    )


# Only the learner adds tools, in the app; the teacher never turns one on.
WHERE_TO_ADD = "**Choose tools and color** (the sliders button at the top right)"


def tool_names() -> dict[str, str]:
    """Each learning tool's function name, by tool ID."""
    return {
        "visual": create_visualization.name,
        "quiz": create_quiz.name,
        **{kind.name: kind.tool.name for kind in tools.KINDS},
    }


def turned_off(session: SessionView) -> list[str]:
    """The learner's hidden tools. Plug-ins that personalizing doesn't know are always on."""
    return [tool for tool in TOOL_IDS if tool not in session.preferences.tools]


def learner_tools(session: SessionView) -> str:
    """Which tools this learner has on (app/personalize.py), when not all of them."""
    off = turned_off(session)
    if not off:
        return ""
    names = tool_names()
    describe = lambda ids: ", ".join(f"{TOOL_LABELS[tool]} ({names[tool]})" for tool in ids) or "none"
    on = [tool for tool in TOOL_IDS if tool not in off]
    return (
        f"Learning tools this learner has on: {describe(on)}. Turned off: {describe(off)}. "
        "Never call a tool that is off. If the learner asks for one, say in one sentence that it "
        f"is turned off and that they can add it with {WHERE_TO_ADD}, then help another way, "
        "such as in words.\n\n"
    )


@wrap_tool_call
def only_learner_tools(request: ToolCallRequest, handler):
    """Refuse a hidden tool even if the model calls it, so nothing is made for it."""
    session = request.runtime.context.session
    call = request.tool_call
    tool_id = {name: tool for tool, name in tool_names().items()}.get(call["name"])
    if tool_id in turned_off(session):
        return ToolMessage(
            content=(
                f"Not called, on purpose: the learner has turned {TOOL_LABELS[tool_id]} off, so "
                "nothing was made. This is their choice, not an error or a failure, and retrying "
                f"won't help. Tell them in one sentence that {TOOL_LABELS[tool_id]} is turned off "
                f"and that they can add it with {WHERE_TO_ADD}, then help another way."
            ),
            tool_call_id=call["id"],
            name=call["name"],
        )
    return handler(request)


def clean_citations(text: str, paper: Paper) -> str:
    """Remove citations to passages outside this paper, keeping the valid ones."""
    known = {passage.id for passage in paper.passages}

    def replace(match: re.Match) -> str:
        ids = [passage_id.strip() for passage_id in match[1].split(",")]
        kept = [passage_id for passage_id in ids if passage_id in known]
        if len(kept) < len(ids):
            logger.warning("Removed unknown citations: %s", set(ids) - known)
        return f" [{', '.join(kept)}]" if kept else ""

    return CITATION.sub(replace, text).strip()


def contextual_message(session: SessionView, message: str) -> str:
    """Attach safe selected content to this turn and its checkpointed history."""
    latest = next(
        (entry for entry in reversed(session.messages) if entry.role == "user"), None
    )
    selected = latest.context if latest else None
    if selected is None:
        return message

    content = selected.model_dump()
    if selected.kind == "visual":
        visual = next(
            (visual for visual in session.visuals if visual.id == selected.id), None
        )
        if visual is None:
            raise GenerationError(
                "The selected visual is no longer available. "
                "Clear the selection and send a new message."
            )
        content["caption"] = visual.caption
    elif selected.kind == "quiz":
        quiz = next(
            (quiz for quiz in session.quizzes if quiz.id == selected.id), None
        )
        if quiz is None:
            raise GenerationError(
                "The selected quiz is no longer available. "
                "Clear the selection and send a new message."
            )
        questions = []
        for question in quiz.questions:
            public = {
                "id": question.id,
                "prompt": question.prompt,
                "options": question.options,
                "finished": question.finished,
            }
            if question.finished:
                public.update(
                    correct_option=question.correct_option,
                    explanation=question.explanation,
                )
            questions.append(public)
        content["questions"] = questions
    elif selected.kind != "argument":
        # A plug-in tool's artifact. Its tool decides what the teacher may see.
        kind = tools.by_name(selected.kind)
        artifact = next(
            (
                artifact
                for artifact in session.artifacts
                if artifact.kind == selected.kind and artifact.id == selected.id
            ),
            None,
        )
        if kind is None or artifact is None:
            raise GenerationError(
                "The selected item is no longer available. "
                "Clear the selection and send a new message."
            )
        content.update(kind.describe(artifact.data))
    else:
        nodes = session.guide.argument_nodes if session.guide else []
        node = next((node for node in nodes if node.id == selected.id), None)
        if node is None:
            raise GenerationError(
                "The selected argument step is no longer available. "
                "Clear the selection and send a new message."
            )
        content["detail"] = node.detail

    # Escape delimiters in generated labels so they remain data inside the block.
    encoded = (
        json.dumps(content, ensure_ascii=False)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
    )
    return f"<selected_content>\n{encoded}\n</selected_content>\n\nLearner request:\n{message}"


def run_turn(
    session: SessionView, paper: Paper, message: str, checkpoint_id: str | None
) -> tuple[str, str | None]:
    """Answer one message. Returns (reply, checkpoint to continue from).

    Each turn starts from the last successful checkpoint. A failed turn can leave a
    tool call with no result, and providers reject any history containing one.
    """
    storage.clear_unattached_artifacts(session.id)

    if session.mock or models.mock_enabled():
        off = turned_off(session)
        if "quiz" in message.lower() and "quiz" not in off:
            storage.save_artifact(session.id, generation.mock_quiz())
        if "visual" in message.lower() and "visual" not in off:
            storage.save_artifact(session.id, generation.mock_visual())
        for kind in tools.KINDS:
            if kind.mock_word in message.lower() and kind.name not in off:
                storage.save_artifact(session.id, kind.mock(session.id))
        first = paper.passages[0].id
        return f"[MOCK] No model read this. You asked: {message} [{first}]", checkpoint_id

    with SqliteSaver.from_conn_string(str(storage.checkpoints_path())) as saver:
        if checkpoint_id is None:
            saver.delete_thread(session.id)  # Discard a failed first turn.

        agent = create_agent(
            models.get_chat_model(),
            tools=[
                read_paper_sections,
                create_visualization,
                create_quiz,
                *(kind.tool for kind in tools.KINDS),
            ],
            middleware=[teacher_prompt, only_learner_tools],
            context_schema=TeacherContext,
            checkpointer=saver,
        )
        thread = {"thread_id": session.id}
        start = {**thread, "checkpoint_id": checkpoint_id} if checkpoint_id else thread
        try:
            result = agent.invoke(
                {"messages": [HumanMessage(contextual_message(session, message))]},
                config={"configurable": start, "recursion_limit": RECURSION_LIMIT},
                context=TeacherContext(session=session, paper=paper),
            )
        except GraphRecursionError as exc:
            raise GenerationError(
                "The teacher took too many steps on this question. Try asking "
                "something narrower."
            ) from exc

        reply = clean_citations(result["messages"][-1].text, paper)
        if not reply:
            raise GenerationError("The teacher returned an empty answer. Try again.")
        latest = agent.get_state({"configurable": thread})
        return reply, latest.config["configurable"]["checkpoint_id"]
