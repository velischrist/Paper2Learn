"""Data contracts shared by storage, generation, and the API."""

from typing import Literal

from pydantic import BaseModel, Field, model_validator

SessionStatus = Literal["preparing", "ready", "failed", "interrupted"]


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
    source_ids: list[str] = Field(min_length=1, description="Supporting passage IDs.")


class GlossaryTerm(BaseModel):
    term: str
    definition: str = Field(description="One or two plain-language sentences.")
    origin: Literal["paper", "background"] = Field(
        description="'paper' if the paper defines this term; 'background' if the "
        "definition comes from general knowledge."
    )
    source_ids: list[str] = Field(
        default_factory=list,
        description="Passages that define or use the term. Required for 'paper' terms.",
    )

    @model_validator(mode="after")
    def paper_terms_need_sources(self) -> "GlossaryTerm":
        if self.origin == "paper" and not self.source_ids:
            raise ValueError(f"Paper term '{self.term}' needs at least one source ID.")
        return self


class ArgumentNode(BaseModel):
    id: str = Field(description="Short unique ID, such as 'n1'.")
    label: str = Field(max_length=60, description="A few words for the flowchart box.")
    detail: str = Field(description="One or two sentences explaining this step.")
    source_ids: list[str] = Field(min_length=1, description="Supporting passage IDs.")


class ArgumentEdge(BaseModel):
    source: str = Field(description="ID of the node this edge leaves.")
    target: str = Field(description="ID of the node this edge enters.")
    label: str = Field(
        max_length=24, description="One to three words, such as 'motivates'."
    )


class Limitation(BaseModel):
    text: str
    source_ids: list[str] = Field(min_length=1, description="Supporting passage IDs.")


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
        ids = [node.id for node in self.argument_nodes]
        if len(set(ids)) != len(ids):
            raise ValueError("Argument node IDs must be unique.")

        pairs = [(edge.source, edge.target) for edge in self.argument_edges]
        if len(set(pairs)) != len(pairs):
            raise ValueError("Argument edges must not repeat.")
        for source, target in pairs:
            if source not in ids or target not in ids:
                raise ValueError(f"Edge {source}->{target} uses an unknown node ID.")

        unconnected = set(ids) - {node for pair in pairs for node in pair}
        if unconnected:
            raise ValueError(f"Nodes have no edges: {sorted(unconnected)}.")

        # Repeatedly remove nodes with no incoming edge; a cycle leaves some behind.
        remaining, edges = set(ids), set(pairs)
        while True:
            roots = remaining - {target for _, target in edges}
            if not roots:
                break
            remaining -= roots
            edges = {pair for pair in edges if pair[0] not in roots}
        if remaining:
            raise ValueError("The argument flowchart must not contain cycles.")
        return self

    def source_ids(self) -> set[str]:
        groups = [*self.summary, *self.glossary, *self.argument_nodes, *self.limitations]
        return {source_id for item in groups for source_id in item.source_ids}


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
