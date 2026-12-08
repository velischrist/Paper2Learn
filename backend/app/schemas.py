"""Data contracts shared by storage, generation, and the API."""

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

SessionStatus = Literal["preparing", "ready", "failed", "interrupted"]
BUILT_IN_CONTEXT_KINDS = {"visual", "quiz", "argument"}  # Plus each plug-in tool's name.
ChatStatus = Literal["idle", "thinking", "failed", "interrupted"]
SOURCES = "Optional supporting passage IDs."
MAX_QUIZ_ATTEMPTS = 2  # A second wrong answer reveals the correct one.


def check_flow(node_ids: list[str], pairs: list[tuple[str, str]]) -> None:
    """Require a drawable graph: known nodes, no repeats, no loose nodes, no cycles."""
    if len(set(node_ids)) != len(node_ids):
        raise ValueError("Node IDs must be unique.")
    if len(set(pairs)) != len(pairs):
        raise ValueError("Edges must not repeat.")
    for source, target in pairs:
        if source not in node_ids or target not in node_ids:
            raise ValueError(f"Edge {source}->{target} uses an unknown node ID.")
        if source == target:
            raise ValueError(f"Edge {source}->{target} must join two different nodes.")

    unconnected = set(node_ids) - {node for pair in pairs for node in pair}
    if unconnected:
        raise ValueError(f"Nodes have no edges: {sorted(unconnected)}.")

    # Repeatedly remove nodes with no incoming edge; a cycle leaves some behind.
    remaining, edges = set(node_ids), set(pairs)
    while True:
        roots = remaining - {target for _, target in edges}
        if not roots:
            break
        remaining -= roots
        edges = {pair for pair in edges if pair[0] not in roots}
    if remaining:
        raise ValueError("The flowchart must not contain cycles.")


class Passage(BaseModel):
    id: str  # "p{page}-{n}"; the frontend reads the page number from this format.
    page: int  # Physical PDF page, starting at 1.
    text: str


class Paper(BaseModel):
    id: str
    filename: str
    file_path: str
    page_count: int
    passages: list[Passage]


class SummaryPoint(BaseModel):
    text: str = Field(description="One or two plain-language sentences.")
    source_ids: list[str] = Field(default_factory=list, description=SOURCES)


class GlossaryTerm(BaseModel):
    term: str
    definition: str = Field(description="One or two plain-language sentences.")
    origin: Literal["paper", "background"] = Field(
        description="'paper' if the paper defines this term; 'background' if the "
        "definition comes from general knowledge."
    )
    source_ids: list[str] = Field(default_factory=list, description=SOURCES)


class ArgumentNode(BaseModel):
    id: str = Field(description="Short unique ID, such as 'n1'.")
    label: str = Field(max_length=60, description="A few words for the flowchart box.")
    detail: str = Field(description="One or two sentences explaining this step.")
    source_ids: list[str] = Field(default_factory=list, description=SOURCES)


class ArgumentEdge(BaseModel):
    source: str = Field(description="ID of the node this edge leaves.")
    target: str = Field(description="ID of the node this edge enters.")
    label: str = Field(
        max_length=24, description="One to three words, such as 'motivates'."
    )


class Limitation(BaseModel):
    text: str
    source_ids: list[str] = Field(default_factory=list, description=SOURCES)


class Guide(BaseModel):
    """The base learning guide, and the schema requested from the model."""

    paper_title: str
    summary: list[SummaryPoint] = Field(min_length=3, max_length=5)
    glossary: list[GlossaryTerm] = Field(min_length=5, max_length=8)
    argument_nodes: list[ArgumentNode] = Field(min_length=4, max_length=6)
    argument_edges: list[ArgumentEdge] = Field(min_length=3)
    learning_objectives: list[str] = Field(min_length=2, max_length=4)
    limitations: list[Limitation] = Field(min_length=1, max_length=4)

    @model_validator(mode="after")
    def argument_is_a_connected_flow(self) -> "Guide":
        check_flow(
            [node.id for node in self.argument_nodes],
            [(edge.source, edge.target) for edge in self.argument_edges],
        )
        return self


class VisualDraft(BaseModel):
    """The schema requested from the model."""

    title: str
    caption: str = Field(description="At most two sentences on what to try or notice.")
    html: str = Field(
        min_length=1,
        description="Body content of the page, including <style> and <script> tags.",
    )
    source_ids: list[str] = Field(default_factory=list, description=SOURCES)


class Visual(VisualDraft):
    """Includes the code, which the browser gets only through the sandboxed frame."""

    id: str
    message_id: int | None = None

    def to_public(self) -> "PublicVisual":
        return PublicVisual(**self.model_dump(exclude={"html"}))


class PublicVisual(BaseModel):
    id: str
    title: str
    caption: str
    source_ids: list[str]
    message_id: int | None


class QuizQuestionDraft(BaseModel):
    prompt: str
    options: list[str] = Field(min_length=4, max_length=4)
    correct_option: int = Field(description="Index of the correct option, from 0 to 3.")
    explanation: str
    source_ids: list[str] = Field(default_factory=list, description=SOURCES)

    @model_validator(mode="after")
    def has_one_answer_among_distinct_options(self) -> "QuizQuestionDraft":
        if len(set(self.options)) != len(self.options):
            raise ValueError("Options must be distinct.")
        if not 0 <= self.correct_option < len(self.options):
            raise ValueError("correct_option must index one of the options.")
        return self


class QuizDraft(BaseModel):
    """The schema requested from the model."""

    title: str
    questions: list[QuizQuestionDraft] = Field(min_length=3, max_length=3)


class QuizQuestion(QuizQuestionDraft):
    id: str


class Quiz(BaseModel):
    """Includes the answers. Never send this to the browser or the teacher."""

    id: str
    title: str
    questions: list[QuizQuestion]

    def to_public(
        self, attempts: dict[str, list["QuizAttempt"]], message_id: int | None
    ) -> "PublicQuiz":
        questions = []
        for question in self.questions:
            tries = attempts.get(question.id, [])
            finished = len(tries) >= MAX_QUIZ_ATTEMPTS or any(t.correct for t in tries)
            questions.append(
                PublicQuestion(
                    id=question.id,
                    prompt=question.prompt,
                    options=question.options,
                    attempts=tries,
                    finished=finished,
                    correct_option=question.correct_option if finished else None,
                    explanation=question.explanation if finished else None,
                    source_ids=question.source_ids if finished else [],
                )
            )
        return PublicQuiz(
            id=self.id, title=self.title, message_id=message_id, questions=questions
        )


class QuizAttempt(BaseModel):
    selected: int
    correct: bool


class PublicQuestion(BaseModel):
    """The answer fields stay empty until the question is finished."""

    id: str
    prompt: str
    options: list[str]
    attempts: list[QuizAttempt]
    finished: bool
    correct_option: int | None
    explanation: str | None
    source_ids: list[str]


class PublicQuiz(BaseModel):
    id: str
    title: str
    message_id: int | None
    questions: list[PublicQuestion]


class PublicArtifact(BaseModel):
    """An artifact made by a plug-in tool (app/tools), as the browser may see it."""

    kind: str
    id: str
    title: str
    message_id: int | None
    data: dict  # The tool's public view of its record.


class QuizAnswerRequest(BaseModel):
    question_id: str
    selected: int = Field(ge=0)
    request_id: str = Field(min_length=1, max_length=100)


class MessageContextRef(BaseModel):
    """A client may identify selected content, but cannot supply its description."""

    model_config = {"extra": "forbid"}
    kind: str = Field(description="visual, quiz, argument, or a plug-in tool's name.")
    id: str = Field(min_length=1, max_length=100)

    @field_validator("kind")
    @classmethod
    def known_kind(cls, kind: str) -> str:
        from . import tools  # Imported here because the tools import these schemas.

        if kind not in BUILT_IN_CONTEXT_KINDS and kind not in tools.names():
            raise ValueError(f"Unknown kind of selected content: {kind}.")
        return kind


class MessageContext(MessageContextRef):
    """The canonical label saved with the learner's message."""

    label: str


class Message(BaseModel):
    id: int
    role: Literal["user", "teacher"]
    content: str  # Teacher messages cite passages inline, such as [p3-2].
    context: MessageContext | None = None


class MessageRequest(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    request_id: str = Field(
        min_length=1,
        max_length=100,
        description="Chosen by the client. Resending the same ID has no further effect.",
    )
    context: MessageContextRef | None = None


class Feedback(BaseModel):
    clarity: int | None = Field(default=None, ge=1, le=5)
    enjoyment: int | None = Field(default=None, ge=1, le=5)
    comment: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def says_something(self) -> "Feedback":
        if self.clarity is None and self.enjoyment is None and not self.comment.strip():
            raise ValueError("Give a rating or a comment.")
        return self


# The six learning tools, in tab order; ties in personalizing are broken in this order.
TOOL_IDS = ("visual", "quiz", "equation", "picture", "primer", "linkup")
TOOL_LABELS = {
    "visual": "Visuals",
    "quiz": "Quizzes",
    "equation": "Equations",
    "picture": "Big picture",
    "primer": "Primers",
    "linkup": "Linkup",
}
THEMES = ("blue", "teal", "green", "plum", "rust", "slate", "rose", "ochre")


class Preferences(BaseModel):
    """The learner's tools and color (see app/personalize.py)."""

    tools: list[str]  # Enabled tools, best fit first.
    reasons: dict[str, str] = {}  # Why each tool suits this learner.
    theme: str = "blue"
    theme_reason: str = ""
    initial_tools: list[str] = []  # As first chosen, for the export.
    initial_theme: str = "blue"  # As first chosen, labeled in the color picker.
    changes: int = 0  # How many times the learner changed their tools or color.


class PreferencesUpdate(BaseModel):
    """A change from the browser. Either part may be left out."""

    tools: list[str] | None = None
    theme: str | None = None

    @field_validator("tools")
    @classmethod
    def known_tools(cls, value: list[str] | None) -> list[str] | None:
        if value is not None:
            if len(set(value)) != len(value) or not set(value) <= set(TOOL_IDS):
                raise ValueError(f"Choose distinct tools from: {', '.join(TOOL_IDS)}.")
        return value

    @field_validator("theme")
    @classmethod
    def known_theme(cls, value: str | None) -> str | None:
        if value is not None and value not in THEMES:
            raise ValueError(f"Choose a color from: {', '.join(THEMES)}.")
        return value


class SessionView(BaseModel):
    """What the browser may see about a session."""

    id: str
    status: SessionStatus
    error: str | None
    mock: bool
    filename: str
    page_count: int
    background: str
    guide: Guide | None
    messages: list[Message]
    chat_status: ChatStatus
    chat_error: str | None
    visuals: list[PublicVisual]
    quizzes: list[PublicQuiz]
    artifacts: list[PublicArtifact] = []  # From plug-in tools, oldest first.
    feedback: Feedback | None
    preferences: Preferences
