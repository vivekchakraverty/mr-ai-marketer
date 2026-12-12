"""FB + IG Caption Writer: a model fine-tuned on high-performing Facebook/Instagram captions, on the user's own GPU."""
from __future__ import annotations

import os

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .. import db
from ..services.genqueue import queue_slot

router = APIRouter(prefix="/caption-writer", tags=["caption-writer"])


def _runtime():
    try:
        from ..captionwriter import modal_runtime
    except Exception as err:  # noqa: BLE001
        raise HTTPException(status_code=501, detail=f"The Modal SDK is not available in this build: {err}") from err
    return modal_runtime


class GenerateRequest(BaseModel):
    contentType: str = "ig_post"
    niche: str
    media: str = "Image"
    topic: str = ""
    words: int = 40
    hashtags: int = 5
    emojis: int = 3
    cta: str = ""
    question: bool = False
    button: str = ""
    headline: str = ""
    modalTokenId: str = ""
    modalTokenSecret: str = ""


class GenerateResponse(BaseModel):
    caption: str
    allRulesMet: bool
    checks: dict
    candidatesPassing: int
    candidates: int
    alternatives: list[str]
    instruction: str
    seconds: float
    libraryId: str


@router.post("/generate", response_model=GenerateResponse, dependencies=[Depends(queue_slot("model"))])
def generate(body: GenerateRequest) -> GenerateResponse:
    if not body.niche.strip():
        raise HTTPException(status_code=400, detail="Pick the brand's niche.")
    from ..captionwriter.captions import build_instruction
    rt = _runtime()
    # No brand-voice option: the model was fine-tuned on a fixed one-line-per-rule instruction, and a multi-line
    # voice card in it is input it has never seen.
    topic = " ".join(body.topic.split())
    instr = build_instruction(body.contentType, body.niche, body.media, topic, max(5, min(body.words, 300)),
                              max(0, min(body.hashtags, 30)), max(0, min(body.emojis, 20)), body.cta, body.question,
                              body.button, body.headline)
    try:
        res = rt.write_caption(rt.ModalConfig(body.modalTokenId, body.modalTokenSecret), instr)
    except rt.CaptionWriterError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    title = (body.topic.strip() or "Caption")[:60]
    item = db.add_item(tool="Caption", title=title, subtitle=f"Caption · {body.niche.strip()}", content=res["caption"])
    return GenerateResponse(**res, libraryId=item["id"])


class ModalProvisionRequest(BaseModel):
    modalTokenId: str = ""
    modalTokenSecret: str = ""
    #: The model repo is gated: the image build downloads it with this token.
    hfToken: str = ""


class ModalStatusOut(BaseModel):
    status: str
    message: str = ""
    elapsedSeconds: int = 0
    appPageUrl: str = ""
    logsUrl: str = ""
    hint: str = ""


@router.post("/modal/provision", response_model=ModalStatusOut)
def modal_provision(body: ModalProvisionRequest) -> ModalStatusOut:
    rt = _runtime()
    cfg = rt.ModalConfig(body.modalTokenId, body.modalTokenSecret,
                         body.hfToken.strip() or (os.environ.get("HF_TOKEN") or "").strip())
    try:
        state = rt.provision(cfg)
    except rt.CaptionWriterError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    return ModalStatusOut(**{k: v for k, v in state.items() if k in ModalStatusOut.model_fields})


@router.get("/modal/status", response_model=ModalStatusOut)
def modal_status() -> ModalStatusOut:
    state = _runtime().provision_status()
    return ModalStatusOut(**{k: v for k, v in state.items() if k in ModalStatusOut.model_fields})
