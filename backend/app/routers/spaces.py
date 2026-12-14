"""One-click deploy of the app's own Spaces into the user's Hugging Face account."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..services import space_deploy

router = APIRouter(prefix="/spaces", tags=["spaces"])


class DeployRequest(BaseModel):
    hfToken: str = ""


@router.post("/{key}/deploy")
def deploy(key: str, body: DeployRequest) -> dict:
    try:
        return space_deploy.start(key, body.hfToken)
    except space_deploy.SpaceDeployError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@router.get("/{key}/status")
def status(key: str, spaceId: str = "") -> dict:
    try:
        return space_deploy.status(key, spaceId)
    except space_deploy.SpaceDeployError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
