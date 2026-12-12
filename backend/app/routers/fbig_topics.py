"""FB + IG Topic Ideas: post angles and topics ranked by within-account engagement lift, per niche."""
from __future__ import annotations

import os

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..fbigtopics import stats as ts

router = APIRouter(prefix="/fbig-topics", tags=["fbig-topics"])


class Req(BaseModel):
    hfToken: str = ""


class SuggestReq(Req):
    niche: str
    contentType: str = ""


def _load(token: str) -> dict:
    try:
        return ts.load_stats(token.strip() or (os.environ.get("HF_TOKEN") or "").strip())
    except ts.TopicIdeasError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@router.post("/niches")
def niches(body: Req) -> dict:
    return {"niches": ts.niches(_load(body.hfToken))}


@router.post("/suggest")
def suggest(body: SuggestReq) -> dict:
    s = _load(body.hfToken)
    try:
        return ts.suggest(s, body.niche, body.contentType)
    except ts.TopicIdeasError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
