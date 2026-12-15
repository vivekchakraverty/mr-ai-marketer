"""Website Builder, "From a layout": brief -> plan -> sections -> edited page -> saved index.html.

Each generate endpoint is one unit of work that fits inside one ZeroGPU call (see
services/website_pages.py). The screen drives them one at a time — plan, then each section
in turn — so progress shows as the page fills in, every HTTP request stays short, and a
failure costs one section rather than the whole page.
"""
from __future__ import annotations

import re
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import config, db
from ..services import brand_voice
from ..services import website_pages as wb
from ..services import website_layouts
from ..services.genqueue import queue_slot

router = APIRouter(prefix="/website-pages", tags=["website-pages"])


def _space(requested: str = "") -> str:
    """The Space to call: the one the screen names, else the one the backend started with.

    The screen sends the id from Settings with every request, so a Space set up a moment ago
    with the one-click button works without restarting the app.
    """
    try:
        return config.require_space(requested.strip() or config.WEBSITE_BUILDER_SPACE, "WEBSITE_BUILDER_SPACE",
                                    "Website Builder")
    except config.NotConfiguredError as err:
        raise HTTPException(
            status_code=400,
            detail="Website Builder needs its ZeroGPU Space. Press “Set it up for me” on the Website Builder "
                   "screen, or paste a Space id in Settings → Writer Spaces.",
        ) from err


def _token(token: str) -> str:
    if not token.strip():
        raise HTTPException(status_code=400, detail="Please connect your Hugging Face account.")
    return token.strip()


class Brief(BaseModel):
    businessName: str = ""
    description: str
    audience: str = ""
    goal: str = ""
    style: str = ""


class PlanRequest(Brief):
    #: A preset from /layouts, or "custom" to let the model propose the sections.
    layoutId: str = "custom"
    brandVoiceId: str = ""
    hfToken: str = ""
    spaceId: str = ""


class SectionPlan(BaseModel):
    id: str
    kind: str
    variant: str = ""
    heading: str = ""
    notes: str = ""
    items: list[str] = Field(default_factory=list)
    part: int = 1
    parts: int = 1
    continued: bool = False


class Plan(BaseModel):
    siteName: str
    tagline: str = ""
    color: str = "indigo"
    tone: str = ""
    brief: dict = Field(default_factory=dict)
    sections: list[SectionPlan]
    layoutId: str = "custom"
    #: What the section list would cost against the UX research rules; see website_layouts.
    warnings: list[dict] = Field(default_factory=list)


@router.get("/layouts")
def layouts() -> dict:
    """The 24 layouts, the section variants, and the research rules behind them."""
    return website_layouts.catalog()


@router.post("/plan", response_model=Plan, dependencies=[Depends(queue_slot("space"))])
def plan(body: PlanRequest) -> Plan:
    if not body.description.strip():
        raise HTTPException(status_code=400, detail="Describe the business first.")
    space, token = _space(body.spaceId), _token(body.hfToken)
    voice = brand_voice.load_voice(body.brandVoiceId, compact=True) if body.brandVoiceId else ""
    try:
        brief = body.model_dump(exclude={"hfToken", "spaceId", "brandVoiceId", "layoutId"})
        return Plan(**wb.make_plan(space, token, brief, voice, body.layoutId))
    except wb.WebsiteBuilderError as err:
        raise HTTPException(status_code=502, detail=str(err)) from err


class ReplanRequest(BaseModel):
    plan: Plan


@router.post("/normalize", response_model=Plan)
def normalize(body: ReplanRequest) -> Plan:
    """Re-check a plan the user edited (added, removed, reordered sections). No GPU.

    Re-runs the split, so a list the user lengthened past one call's worth is broken up
    again before anything is generated from it, and re-checks the order against the UX
    research rules — this is what checks a custom layout as the user builds it.
    """
    p = body.plan.model_dump()
    return Plan(**wb.normalize_plan(p, p.get("brief") or {}))


class SectionRequest(BaseModel):
    plan: Plan
    sectionId: str
    hfToken: str = ""
    spaceId: str = ""


class SectionResult(BaseModel):
    id: str
    html: str
    complete: bool
    calls: int
    seconds: float


@router.post("/section", response_model=SectionResult, dependencies=[Depends(queue_slot("space"))])
def section(body: SectionRequest) -> SectionResult:
    space, token = _space(body.spaceId), _token(body.hfToken)
    try:
        return SectionResult(**wb.write_section(space, token, body.plan.model_dump(), body.sectionId))
    except wb.WebsiteBuilderError as err:
        raise HTTPException(status_code=502, detail=str(err)) from err


class ReviseRequest(SectionRequest):
    html: str
    instruction: str


@router.post("/revise", response_model=SectionResult, dependencies=[Depends(queue_slot("space"))])
def revise(body: ReviseRequest) -> SectionResult:
    space, token = _space(body.spaceId), _token(body.hfToken)
    try:
        return SectionResult(**wb.revise_section(space, token, body.plan.model_dump(), body.sectionId, body.html,
                                                 body.instruction))
    except wb.WebsiteBuilderError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


class SaveRequest(BaseModel):
    title: str
    html: str
    css: str = ""
    description: str = ""
    libraryId: str = ""


class SaveResult(BaseModel):
    libraryId: str
    path: str
    url: str
    document: str


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "website"


def _summary(title: str, description: str, document: str) -> str:
    """What the Library shows for the page. The page itself is the file at output_path."""
    lines = [f"# {title}", ""]
    if description.strip():
        lines += [description.strip(), ""]
    lines += ["Landing page built from a layout, as standalone **Tailwind HTML**.", "",
              f"- `index.html` ({len(document.splitlines())} lines)"]
    return "\n".join(lines)


@router.post("/save", response_model=SaveResult)
def save(body: SaveRequest) -> SaveResult:
    """Write the edited page as a standalone index.html and file it in the Library."""
    if not body.html.strip():
        raise HTTPException(status_code=400, detail="The page is empty.")
    document = wb.assemble_document(body.title, body.html, body.css, body.description)
    folder = config.OUTPUTS_DIR / "websites" / f"{_slug(body.title)}-{uuid.uuid4().hex[:6]}"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "index.html"
    path.write_text(document, encoding="utf-8")
    url = "/outputs/" + path.resolve().relative_to(config.OUTPUTS_DIR.resolve()).as_posix()
    title = (body.title or "Website")[:80]
    item = db.add_item(tool="Website", title=title, subtitle="Website · landing page",
                       content=_summary(title, body.description, document), output_path=str(path))
    return SaveResult(libraryId=item["id"], path=str(path), url=url, document=document)
