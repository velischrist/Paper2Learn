"""The shape of a plug-in teaching tool. See tools/__init__.py."""

from collections.abc import Callable
from dataclasses import dataclass

from langchain_core.tools import BaseTool
from pydantic import BaseModel


def everything_but_ids(artifact: BaseModel) -> dict:
    """The default public view: the whole record. The ID travels separately."""
    return artifact.model_dump(exclude={"id", "message_id"})


def nothing_extra(data: dict) -> dict:
    return {}


@dataclass(frozen=True)
class ToolKind:
    """One teaching tool and the artifact it makes.

    The artifact model needs `id`, `title` and `message_id` fields. Storage keeps it
    as JSON in the artifacts table, with `kind` set to `name`, and it stays hidden
    until the teacher's turn succeeds, like visuals and quizzes.
    """

    name: str  # The artifacts.kind value and the frontend registry key, such as "equation".
    model: type[BaseModel]  # The saved record.
    tool: BaseTool  # What the teacher calls. It saves its artifact with storage.save_artifact.
    teacher_rule: str  # One line for the teacher's prompt: when and how to use the tool.
    # A labelled fake for mock mode. Gets the session ID, for a tool that saves files.
    mock: Callable[[str], BaseModel]
    mock_word: str  # In mock mode, a message containing this word makes the fake.
    # What the browser may see. Leave out anything secret, as Quiz.to_public does.
    public: Callable[[BaseModel], dict] = everything_but_ids
    # Extra facts for the teacher when the learner selects one and asks about it.
    # Receives the public view.
    describe: Callable[[dict], dict] = nothing_extra
