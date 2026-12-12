"""Video Brief: topic in, a shot-by-shot brief and a text-to-video prompt out.

Runs only on the user's own Modal GPU (app/videobrief). There is no hosted fallback: an 8B model sampling several
1,500-token briefs needs a real GPU, and a shared free Space would queue every user behind every other.
"""
from __future__ import annotations

import json
import os

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .. import db
from ..services.genqueue import queue_slot

router = APIRouter(prefix="/video-brief", tags=["video-brief"])


def _runtime():
    """Imported lazily so this router still loads when the modal SDK is missing."""
    try:
        from ..videobrief import modal_runtime
    except Exception as err:  # noqa: BLE001
        raise HTTPException(status_code=501, detail=f"The Modal SDK is not available in this build: {err}") from err
    return modal_runtime


class GenerateRequest(BaseModel):
    topic: str
    niche: str
    contentType: str = "ig_reel"
    seconds: float | None = None
    #: Candidates sampled per request; the best by the format checks is returned. 4 measured well.
    n: int = 4
    modalTokenId: str = ""
    modalTokenSecret: str = ""
    #: Reads the example briefs from Hugging Face.
    hfToken: str = ""


class GenerateResponse(BaseModel):
    brief: dict
    allChecksMet: bool
    checks: dict
    candidatesPassing: int
    candidates: int
    examples: list[str]
    instruction: str
    seconds: float
    libraryId: str


@router.get("/niches")
def niches() -> dict:
    from ..videobrief import briefs
    return {"niches": list(briefs.NICHES), "kinds": briefs.KINDS}


@router.post("/generate", response_model=GenerateResponse, dependencies=[Depends(queue_slot("model"))])
def generate(body: GenerateRequest) -> GenerateResponse:
    topic, niche = body.topic.strip(), body.niche.strip()
    if not topic:
        raise HTTPException(status_code=400, detail="Tell me what the video is about.")
    if not niche:
        raise HTTPException(status_code=400, detail="Pick the brand's niche.")
    rt = _runtime()
    from ..videobrief.briefs import VideoBriefError
    cfg = rt.ModalConfig(body.modalTokenId, body.modalTokenSecret)
    hf = body.hfToken.strip() or (os.environ.get("HF_TOKEN") or "").strip()
    try:
        res = rt.write_brief(cfg, hf, body.contentType, niche, topic, body.seconds, body.n)
    except VideoBriefError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    title = topic if len(topic) <= 60 else topic[:57].rstrip() + "…"
    item = db.add_item(tool="Video", title=title, subtitle=f"Video brief · {niche}",
                       content=json.dumps(res["brief"], ensure_ascii=False, indent=2))
    return GenerateResponse(**res, libraryId=item["id"])


class ModalProvisionRequest(BaseModel):
    modalTokenId: str = ""
    modalTokenSecret: str = ""


class ModalStatusOut(BaseModel):
    status: str
    message: str = ""
    elapsedSeconds: int = 0
    appPageUrl: str = ""
    logsUrl: str = ""
    hint: str = ""


@router.post("/modal/provision", response_model=ModalStatusOut)
def modal_provision(body: ModalProvisionRequest) -> ModalStatusOut:
    """Deploy the GPU backend into the user's own Modal workspace. Returns at once; poll /modal/status."""
    rt = _runtime()
    from ..videobrief.briefs import VideoBriefError
    try:
        state = rt.provision(rt.ModalConfig(body.modalTokenId, body.modalTokenSecret))
    except VideoBriefError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    return ModalStatusOut(**{k: v for k, v in state.items() if k in ModalStatusOut.model_fields})


@router.get("/modal/status", response_model=ModalStatusOut)
def modal_status() -> ModalStatusOut:
    state = _runtime().provision_status()
    return ModalStatusOut(**{k: v for k, v in state.items() if k in ModalStatusOut.model_fields})
