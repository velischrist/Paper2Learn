"""Big pictures: the paper's main idea painted as one scene, explored piece by piece.

Three model calls, each checked by coded rules:

1. Concept: the specialist (the visual model) turns the idea into a metaphor scene
   whose objects each stand for one part of the paper (ArtConcept), with one repair.
2. Paint: an image model paints the scene from a prompt this code writes.
3. Locate: a vision model boxes each object in the painting (Hotspots), with one
   repair. If an object is missing, or the painter wrote text, it repaints once.

The painting is saved as a WebP file beside the artifact and served by
/sessions/{id}/artifacts/{id}/file. The frontend (frontend/src/tools/picture/)
spotlights a part when the learner hovers or taps it, and runs a "Find it" game
from each part's clue. Nothing here is secret, so the browser gets it all.
"""

import base64
import logging
import re
from contextlib import contextmanager
from io import BytesIO
from typing import Any, Literal
from uuid import uuid4

from langchain.tools import ToolRuntime, tool
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from PIL import Image, ImageDraw, ImageOps, ImageStat
from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

from .. import budget, generation, metrics, models, storage
from ..schemas import Paper
from .base import ToolKind

logger = logging.getLogger(__name__)

NAME = "picture"
PROMPT_FILE = "picture.md"
LOCATE_PROMPT_FILE = "picture_locate.md"
PART_ID = re.compile(r"^[a-z][a-z0-9_]{0,23}$")
MAX_WIDTH = 1600  # Saved paintings are at most this wide, as WebP.
ASPECT_RATIO = "16:9"
# Painters garble writing, so the scene may not ask for any. Only real requests count:
# a model told to avoid text often writes "no writing or labels", which is fine.
ASKS_FOR_TEXT = re.compile(
    r"\b((?i:label(?:l)?ed|lettering|inscribed|inscription)"
    r"|(?i:reads|reading|saying|says|spelling|spells)\s+[\"'\u201c\u2018A-Z])",
)
# Painters don't keep counts ("eight spotlights" came out as seven), so leave them out.
COUNTS = re.compile(
    r"\b(\d+|three|four|five|six|seven|eight|nine|ten|eleven|twelve|dozens?|hundreds?|thousands?)\b",
    re.IGNORECASE,
)
# The code lists the objects itself, so the scene needn't repeat them word for word.
PAINT_TEMPLATE = (
    "{style} illustration. {scene} The picture must clearly show each of these: {objects}. "
    "Wide 16:9 composition. Every object is clearly visible, separate from the others and "
    "not cut off by the edges. Absolutely no text, letters, numbers, labels, signs or "
    "captions anywhere in the image.{emphasis}"
)

TEACHER_RULE = (
    "When the learner asks for a big picture, in those words or with the Show the big "
    "picture button, call `create_big_picture`, even if you offered something else just "
    "before. It paints one metaphor scene that the learner explores piece by piece and "
    "plays a find-the-piece game in, and takes about a minute. It also paints comparisons, "
    "such as this paper's method beside another approach. Paint the paper's overall "
    "method, unless the learner names a section, result or idea; then paint that alone. "
    "Say which idea or comparison and what this learner needs from it. Use "
    "`create_visualization` when they ask for a visual, diagram, chart or something "
    "interactive, or for one precise mechanism, a "
    "process in motion or data. Once a big picture is made, reply with a short handoff of "
    "about 60 words at most: one sentence naming the picture, one thing to try (Explore or "
    "Find it), and optionally one question. Don't explain the idea or the metaphor, and "
    "don't list its parts: the painting and its pieces do that."
)

Style = Literal["storybook watercolor", "paper cut-out", "isometric pixel art", "vintage poster"]


def tidy_id(value: object) -> str:
    """Models write 'self-attention' or overlong IDs however they're asked. Fixing
    that in code costs nothing, where a repair costs a model call."""
    text = re.sub(r"[^a-z0-9_]+", "_", str(value).strip().lower()).strip("_")
    if text and not text[0].isalpha():
        text = f"p_{text}"
    return text[:24].rstrip("_")


class ArtPart(BaseModel):
    id: str = Field(description="Short ID of lower-case letters, digits and underscores, such as 'self_attention'.")
    name: str = Field(max_length=60, description="The paper's name for it. Symbols as inline LaTeX.")
    what_it_is: str = Field(description="One or two plain sentences on what this part is.")
    contribution: str = Field(description="What the big picture loses, or what breaks, without this part.")
    clue: str = Field(
        description="A one-sentence riddle for a find-it game: what this part does in the "
        "paper, without its name or the object that paints it."
    )
    depicted_as: str = Field(
        max_length=100,
        description="The concrete object that stands for it in the scene, in at most 12 "
        "words, such as 'the inspector with a magnifying glass'.",
    )
    source_ids: list[str] = Field(
        default_factory=list, description="IDs of the passages that describe this part."
    )

    @field_validator("id", mode="before")
    @classmethod
    def tidy(cls, value: object) -> str:
        return tidy_id(value)


class ArtConcept(BaseModel):
    """The schema requested from the specialist."""

    title: str
    caption: str = Field(description="The big idea in one sentence.")
    metaphor: str = Field(description="One sentence: the paper's idea as an everyday scene.")
    style: Style
    scene: str = Field(max_length=900, description="Art direction for the painter, at most 120 words.")
    parts: list[ArtPart] = Field(min_length=3, max_length=6)

    @model_validator(mode="after")
    def every_part_is_painted(self) -> "ArtConcept":
        ids = [part.id for part in self.parts]
        if bad := [part_id for part_id in ids if not PART_ID.match(part_id)]:
            raise ValueError(f"Part IDs must start with a letter and use only a-z, 0-9 and _: {bad}.")
        if len(set(ids)) != len(ids):
            raise ValueError("Part IDs must be unique.")
        if match := ASKS_FOR_TEXT.search(" ".join([self.scene, *(p.depicted_as for p in self.parts)])):
            raise ValueError(
                f"The scene asks for written text ('{match.group(0)}'). Painters garble text: "
                "describe only objects, people and places."
            )
        for text in [self.scene, *(p.depicted_as for p in self.parts)]:
            if match := COUNTS.search(text):
                raise ValueError(
                    f"Leave out counts such as '{match.group(0)}': painters don't keep them. "
                    "Write 'a row of spotlights', not 'eight spotlights'."
                )
        for part in self.parts:
            clue = part.clue.lower()
            plain_name = re.sub(r"\$[^$]*\$", "", part.name).strip().lower()
            if (len(plain_name) > 3 and plain_name in clue) or part.depicted_as.strip().lower() in clue:
                raise ValueError(f"The clue for '{part.id}' gives away its name or its object.")
        return self


class Hotspot(BaseModel):
    id: str
    found: bool = Field(description="False if this object isn't in the image.")
    box_2d: list[int] = Field(description="[ymin, xmin, ymax, xmax], each from 0 to 1000.")


class Hotspots(BaseModel):
    """The schema requested from the vision model."""

    hotspots: list[Hotspot]
    visible_text: str = Field(description="Any letters or words visible in the image; empty if none.")


class Box(BaseModel):
    """Where a part is, as shares (0 to 1) of the painting's width and height."""

    left: float
    top: float
    width: float
    height: float


class PicturePart(ArtPart):
    box: Box


class Picture(BaseModel):
    id: str
    title: str
    caption: str
    metaphor: str
    style: str
    parts: list[PicturePart]
    width: int  # Of the saved painting, in pixels.
    height: int
    message_id: int | None = None


# ---- Coded checks -------------------------------------------------------------------


def cites_each_part(concept: ArtConcept) -> str | None:
    """Runs after unknown passage IDs are dropped, as generation.generate's extra check."""
    if uncited := [part.id for part in concept.parts if not part.source_ids]:
        return f"Cite at least one passage in source_ids for each part. Missing: {uncited}."
    return None


def box_problems(spots: Hotspots, ids: list[str]) -> tuple[str | None, list[str]]:
    """Problems a repair can fix, and parts the painting lacks (a repaint's job)."""
    problems, missing, seen = [], [], {}
    for spot in spots.hotspots:
        if spot.id in seen:
            problems.append(f"Give '{spot.id}' only one entry.")
        seen[spot.id] = spot
    for part_id in ids:
        spot = seen.get(part_id)
        if spot is None:
            problems.append(f"Add an entry for '{part_id}'.")
        elif not spot.found:
            missing.append(part_id)
        elif problem := box_problem(spot.box_2d):
            problems.append(f"'{part_id}': {problem}")
    placed = [seen[i] for i in ids if i in seen and seen[i].found and not box_problem(seen[i].box_2d)]
    for index, first in enumerate(placed):
        for second in placed[index + 1 :]:
            if overlap(first.box_2d, second.box_2d) > 0.8:
                problems.append(
                    f"'{first.id}' and '{second.id}' have nearly the same box; box each object on its own."
                )
    return ("\n".join(problems) or None), missing


def box_problem(box: list[int]) -> str | None:
    if len(box) != 4 or not all(0 <= value <= 1000 for value in box) or box[0] >= box[2] or box[1] >= box[3]:
        return "box_2d must be [ymin, xmin, ymax, xmax], each 0 to 1000, with each min below its max."
    share = (box[2] - box[0]) * (box[3] - box[1]) / 1_000_000
    if share < 0.003:
        return "the box is tiny; box the whole object."
    if share > 0.45:
        return "the box covers most of the image; box only this object."
    return None


def overlap(a: list[int], b: list[int]) -> float:
    """Intersection over union of two [ymin, xmin, ymax, xmax] boxes."""
    top, left, bottom, right = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    shared = max(0, bottom - top) * max(0, right - left)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - shared
    return shared / union if union else 0.0


def as_box(box_2d: list[int]) -> Box:
    top, left, bottom, right = (value / 1000 for value in box_2d)
    return Box(left=left, top=top, width=right - left, height=bottom - top)


# ---- Model calls ----------------------------------------------------------------------


@contextmanager
def calling(setting: str, model: str):
    """Turn a failed paint or locate call into a message that names the setting to change.

    Budget errors pass through unchanged, as they do for every tool.
    """
    try:
        yield
    except (generation.GenerationError, budget.BudgetError):
        raise
    except Exception as exc:
        logger.warning("Big picture call to %s failed: %r", model, exc)
        status = getattr(exc, "status_code", None)
        if status in (400, 404, 422):
            message = (
                f"OpenRouter could not use {model} for this. Set {setting} in "
                "backend/.env to another model, then restart."
            )
        elif isinstance(exc, (ValueError, OSError)):
            message = f"{model} returned no usable image. Retry, or set {setting} in backend/.env."
        else:
            message = generation.describe_failure(exc)
        raise generation.GenerationError(message) from exc


def shrink(raw: bytes) -> tuple[bytes, int, int]:
    """Re-encode the painting as WebP, at most MAX_WIDTH wide. Refuses a blank image."""
    with Image.open(BytesIO(raw)) as opened:
        image = ImageOps.exif_transpose(opened).convert("RGB")
    image.thumbnail((MAX_WIDTH, MAX_WIDTH))
    if image.width < 256 or image.height < 144:
        raise ValueError("The image is too small.")
    if ImageStat.Stat(image.convert("L")).stddev[0] < 4:
        raise ValueError("The image is blank.")
    out = BytesIO()
    image.save(out, "WEBP", quality=82, method=4)
    return out.getvalue(), image.width, image.height


def paint(concept: ArtConcept, emphasis: str = "") -> tuple[bytes, int, int]:
    model = models.image_model_name()
    objects = "; ".join(part.depicted_as.strip().rstrip(".") for part in concept.parts)
    prompt = PAINT_TEMPLATE.format(
        style=concept.style, scene=concept.scene, objects=objects, emphasis=emphasis
    )
    with calling("OPENROUTER_IMAGE_MODEL", model):
        raw, _ = models.generate_image(prompt, model, ASPECT_RATIO)
        return shrink(raw)


def locate(concept: ArtConcept, image: bytes) -> Hotspots:
    """Box each part's object, with one repair, like generation.generate."""
    model = models.vision_model_name()
    ids = [part.id for part in concept.parts]
    objects = "\n".join(f"- {part.id}: {part.depicted_as}" for part in concept.parts)
    url = f"data:image/webp;base64,{base64.b64encode(image).decode()}"
    messages: list[BaseMessage] = [
        SystemMessage((generation.PROMPTS_DIR / LOCATE_PROMPT_FILE).read_text()),
        HumanMessage(content=[
            {"type": "text", "text": f"Objects:\n{objects}"},
            {"type": "image_url", "image_url": {"url": url}},
        ]),
    ]

    def review(payload: dict) -> tuple[Hotspots | None, str | None]:
        try:
            spots = Hotspots.model_validate(payload)
        except ValidationError as exc:
            return None, "\n".join(
                f"{'.'.join(map(str, e['loc'])) or 'output'}: {e['msg']}" for e in exc.errors()
            )
        problems, _ = box_problems(spots, ids)
        return (None, problems) if problems else (spots, None)

    with calling("OPENROUTER_VISION_MODEL", model):
        payload = models.vision_structured_call(Hotspots, messages, model)
        spots, problems = review(payload)
        if spots:
            return spots
        logger.warning("Hotspots failed validation; repairing once: %s", problems)
        messages += [
            AIMessage(f"Previous output: {payload}"),
            HumanMessage(f"That output is invalid. Fix these problems:\n{problems}"),
        ]
        spots, problems = review(models.vision_structured_call(Hotspots, messages, model))
    if spots:
        return spots
    logger.error("Hotspots repair failed: %s", problems)
    raise generation.GenerationError(
        "The parts couldn't be found in the painting, even after one repair. Ask again "
        "for a new one, or set OPENROUTER_VISION_MODEL in backend/.env."
    )


def generate_picture(session_id: str, paper: Paper, background: str, request: str) -> Picture:
    concept = generation.generate(
        ArtConcept,
        PROMPT_FILE,
        f"Which big idea, and what this learner needs from it: {request}\n\n",
        paper,
        background,
        extra_check=cites_each_part,
        model_name=models.visual_model_name(),  # Same setting as visuals: no new one.
    )
    ids = [part.id for part in concept.parts]
    image, width, height = paint(concept)
    spots = locate(concept, image)
    _, missing = box_problems(spots, ids)
    if missing or spots.visible_text.strip():
        # One repaint, asking for what went wrong. Text left after it is tolerated.
        wanted = "; ".join(p.depicted_as for p in concept.parts if p.id in missing)
        emphasis = f" Make sure these are large and clearly visible: {wanted}." if wanted else ""
        logger.warning("Repainting: missing %s, text %r", missing, spots.visible_text)
        image, width, height = paint(concept, emphasis + " Leave out all writing.")
        spots = locate(concept, image)
        _, missing = box_problems(spots, ids)
        if missing:
            names = ", ".join(p.name for p in concept.parts if p.id in missing)
            raise generation.GenerationError(
                f"The painting left out {names}, even after a repaint. Ask again for a new one."
            )
    boxes = {spot.id: as_box(spot.box_2d) for spot in spots.hotspots}
    picture = Picture(
        id=f"bp{uuid4().hex}",
        title=concept.title,
        caption=concept.caption,
        metaphor=concept.metaphor,
        style=concept.style,
        parts=[PicturePart(**part.model_dump(), box=boxes[part.id]) for part in concept.parts],
        width=width,
        height=height,
    )
    storage.save_artifact_file(session_id, picture.id, image, "webp")
    return picture


# runtime.context is a teacher.TeacherContext, typed Any to avoid a circular import.
@tool
def create_big_picture(runtime: ToolRuntime[Any], idea: str) -> str:
    """Have a specialist paint the paper's main idea, one major idea, or a comparison
    of approaches, as one metaphor scene whose objects each stand for a part. The
    learner explores it piece by piece, or plays a find-the-piece game. It opens in
    the learning panel. Use it whenever the learner asks for a big picture.

    Args:
        idea: The paper's overall method, or a section, result or idea the learner names
            (such as "the ablation studies"), or a comparison (such as "masked autoencoders
            beside this paper's method"), and what this learner needs from it.
    """
    context = runtime.context
    try:
        with metrics.record(context.session.id, NAME):
            result = generate_picture(
                context.session.id, context.paper, context.session.background, idea
            )
    except generation.GenerationError as exc:
        return f"The big picture could not be created. {exc}"
    storage.save_artifact(context.session.id, result)
    parts = "; ".join(f"{part.name} (painted as {part.depicted_as})" for part in result.parts)
    return (
        f"Saved big picture {result.id}, titled '{result.title}': {result.metaphor} "
        f"Its parts: {parts}."
    )


def describe(data: dict) -> dict:
    """What the teacher gets when the learner selects a big picture and asks about it."""
    return {
        "caption": data["caption"],
        "metaphor": data["metaphor"],
        "parts": [
            {
                "name": part["name"],
                "painted_as": part["depicted_as"],
                "what_it_is": part["what_it_is"],
                "contribution": part["contribution"],
            }
            for part in data["parts"]
        ],
    }


# ---- Mock -----------------------------------------------------------------------------


def mock_painting() -> bytes:
    """Three plain shapes on a sky, for development. Nothing is painted by a model."""
    image = Image.new("RGB", (1600, 900), "#dbe9f4")
    draw = ImageDraw.Draw(image)
    draw.rectangle([0, 620, 1600, 900], fill="#c9e3b5")
    draw.ellipse([160, 260, 520, 620], fill="#5b8fc9")  # Input: x .10-.325, y .29-.69
    draw.rectangle([640, 300, 960, 620], fill="#5aa469")  # Method: x .40-.60, y .33-.69
    draw.polygon([(1100, 620), (1280, 260), (1460, 620)], fill="#e08e3c")  # Result
    out = BytesIO()
    image.save(out, "WEBP", quality=80)
    return out.getvalue()


def mock_picture(session_id: str = "") -> Picture:
    """Fake big picture for development. It still loads and can be explored and played."""
    placeholder = "[MOCK] Placeholder; no model read this paper."

    def part(part_id: str, name: str, shape: str, box: Box) -> PicturePart:
        return PicturePart(
            id=part_id, name=f"[MOCK] {name}", what_it_is=placeholder,
            contribution=f"[MOCK] Without the {name.lower()}, the picture is incomplete.",
            clue=f"[MOCK] Find the {shape}.", depicted_as=f"the {shape}", box=box,
        )

    picture = Picture(
        id=f"bp{uuid4().hex}",
        title="[MOCK] Big picture",
        caption="[MOCK] Placeholder caption; no model read this paper.",
        metaphor="[MOCK] Three shapes on a lawn.",
        style="storybook watercolor",
        parts=[
            part("input", "Input", "blue circle", Box(left=0.1, top=0.289, width=0.225, height=0.4)),
            part("method", "Method", "green square", Box(left=0.4, top=0.333, width=0.2, height=0.356)),
            part("result", "Result", "orange triangle", Box(left=0.6875, top=0.289, width=0.225, height=0.4)),
        ],
        width=1600,
        height=900,
    )
    if session_id:
        storage.save_artifact_file(session_id, picture.id, mock_painting(), "webp")
    return picture


KIND = ToolKind(
    name=NAME,
    model=Picture,
    tool=create_big_picture,
    teacher_rule=TEACHER_RULE,
    mock=mock_picture,
    mock_word="picture",
    describe=describe,
)
