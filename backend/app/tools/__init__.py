"""Plug-in teaching tools.

Each module here defines one tool the teacher can call and the artifact it makes, and
exports KIND. To add a tool:

1. Write a module like equation.py, with its prompt in app/prompts/.
2. List its KIND below.
3. Add its card to frontend/src/tools/registry.ts.

Storage, the teacher, the API and the panel pick it up from this list. Visuals and
quizzes predate the registry and are wired in directly.
"""

from pydantic import BaseModel

from . import equation, linkup, picture, primer
from .base import ToolKind

KINDS: list[ToolKind] = [equation.KIND, picture.KIND, primer.KIND, linkup.KIND]


def names() -> set[str]:
    return {kind.name for kind in KINDS}


def by_name(name: str) -> ToolKind | None:
    return next((kind for kind in KINDS if kind.name == name), None)


def for_artifact(artifact: BaseModel) -> ToolKind | None:
    return next((kind for kind in KINDS if isinstance(artifact, kind.model)), None)
