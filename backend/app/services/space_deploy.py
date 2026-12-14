"""One-click deploy of the app's own Hugging Face Spaces into the user's account.

The poster Space (services/hf_spaces.py) established the approach and the reasons for it: the
Space is built from source shipped inside this app (resources/<name>), with the user's own
token, so the code that runs in their account is the code they already have, and no
publisher-owned template has to stay alive. This module does the same for Spaces that need
no secrets and no companion repos: create, set hardware, upload, then watch it come up.

Adding another Space is one SpaceSpec entry plus shipping its folder in the installer
(electron/package.json → extraResources).

ZEROGPU. A Space can only be put on ZeroGPU hardware by a PRO (or Team/Enterprise) account.
That is checked up front from whoami, so a free account gets a sentence about what to do
rather than a Space that was created and then refused its hardware. Hardware is requested
on every run, not only at creation: create_repo ignores `space_hardware` when the repo
already exists, so a re-run after an upgrade to PRO would otherwise leave the Space on CPU.

Who pays: nobody but the caller. ZeroGPU time is drawn from whoever calls the Space with
their token, which for these Spaces is the same user who owns them.
"""
from __future__ import annotations

import logging
import os
import re
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import hf_spaces

log = logging.getLogger(__name__)


class SpaceDeployError(RuntimeError):
    """Written to be shown to a user."""


@dataclass(frozen=True)
class SpaceSpec:
    key: str
    title: str
    #: Folder under resources/ that holds the Space's source.
    source: str
    #: The file that must exist for the folder to count as the real source.
    entry: str
    #: Repo name created in the user's account.
    name: str
    sdk: str
    hardware: str = ""
    needs_pro: bool = False
    #: Name of the config attribute the backend reads this Space's id from.
    config_attr: str = ""
    variables: dict = field(default_factory=dict)


SPECS: dict[str, SpaceSpec] = {
    "website-builder": SpaceSpec(
        key="website-builder",
        title="Website Builder",
        source="website-builder-space",
        entry="app.py",
        name="mr-ai-marketer-website-builder",
        sdk="gradio",
        hardware="zero-a10g",  # huggingface_hub's name for ZeroGPU
        needs_pro=True,
        config_attr="WEBSITE_BUILDER_SPACE",
    ),
}

#: Runtime stages that mean the Space will not come up without someone fixing it.
FAILED_STAGES = frozenset({"BUILD_ERROR", "CONFIG_ERROR", "NO_APP_FILE", "RUNTIME_ERROR"})

_lock = threading.Lock()
_state: dict[str, dict] = {}


def spec(key: str) -> SpaceSpec:
    try:
        return SPECS[key]
    except KeyError:
        raise SpaceDeployError(f"There is no Space called '{key}' to set up.") from None


def source_dir(s: SpaceSpec) -> Path:
    """Where the Space's source lives, in a checkout and once packaged.

    Same candidates as hf_spaces.poster_source_dir, for the same reason: PyInstaller moves
    __file__ under _MEIPASS, so one walk up from here is right in a checkout and wrong in the
    shipped app.
    """
    override = os.environ.get(f"{s.config_attr}_SOURCE_DIR", "").strip()
    if override:
        return Path(override)
    here = Path(__file__).resolve()
    candidates = [here.parent.parent.parent.parent / "resources" / s.source]
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", here.parent))
        candidates += [base.parent.parent / s.source, base / "resources" / s.source]
    for candidate in candidates:
        if (candidate / s.entry).is_file():
            return candidate
    log.error("[space-deploy] %s source not found; looked in: %s", s.key, ", ".join(map(str, candidates)))
    return candidates[0]


def space_page(space_id: str) -> str:
    return f"https://huggingface.co/spaces/{space_id}"


def _set(key: str, **fields) -> None:
    with _lock:
        _state.setdefault(key, {}).update(fields)


def _api(token: str):
    from huggingface_hub import HfApi

    return HfApi(token=token)


def _worker(s: SpaceSpec, hf_token: str) -> None:
    try:
        from huggingface_hub.utils import HfHubHTTPError

        source = source_dir(s)
        if not (source / s.entry).is_file():
            raise SpaceDeployError(f"The {s.title} Space source is missing from this installation.")

        api = _api(hf_token)
        try:
            me = api.whoami()
        except Exception as err:  # noqa: BLE001 - the hub's own wording is the useful part
            raise SpaceDeployError(f"That Hugging Face token could not be used: {err}") from None
        owner = str(me.get("name") or "")
        if not owner:
            raise SpaceDeployError("Could not tell which Hugging Face account that token belongs to.")
        if s.needs_pro and not me.get("isPro"):
            raise SpaceDeployError(
                f"{s.title} runs on ZeroGPU, and Hugging Face only lets PRO accounts host ZeroGPU "
                "Spaces. Upgrade at huggingface.co/subscribe/pro (it also raises your daily GPU "
                "quota), then press this button again."
            )

        space_id = f"{owner}/{s.name}"
        _set(s.key, message="Creating the Space in your account…", spaceId=space_id, spaceUrl=space_page(space_id))
        try:
            api.create_repo(repo_id=space_id, repo_type="space", space_sdk=s.sdk, private=False, exist_ok=True,
                            **({"space_hardware": s.hardware} if s.hardware else {}))
        except HfHubHTTPError as err:
            raise SpaceDeployError(_explain(err, "create the Space in your account")) from None

        if s.hardware:
            _set(s.key, message="Switching it to ZeroGPU…")
            try:
                api.request_space_hardware(repo_id=space_id, hardware=s.hardware)
            except HfHubHTTPError as err:
                raise SpaceDeployError(_explain(err, "put the Space on ZeroGPU")) from None

        for k, v in s.variables.items():
            hf_spaces.push_variable(hf_token, space_id, k, v)

        _set(s.key, message="Uploading the code…")
        try:
            api.upload_folder(repo_id=space_id, repo_type="space", folder_path=str(source),
                              commit_message=f"Mr AI Marketer {s.title}",
                              ignore_patterns=["__pycache__/*", "*.pyc", "tests/*"])
        except HfHubHTTPError as err:
            raise SpaceDeployError(_explain(err, "upload the code")) from None

        if s.config_attr:
            # Usable straight away, without a restart; the screen also saves it to Settings so
            # the next launch picks it up.
            from .. import config

            setattr(config, s.config_attr, space_id)

        _set(s.key, status="building", message="Uploaded. Hugging Face is building it now.", uploadedAt=time.time())
    except SpaceDeployError as err:
        _set(s.key, status="error", message=str(err), finishedAt=time.time())
    except Exception as err:  # noqa: BLE001
        log.exception("[space-deploy] %s failed", s.key)
        _set(s.key, status="error", message=f"Setup failed: {err}", finishedAt=time.time())


def _explain(err: Exception, doing: str) -> str:
    text = str(err)
    code = getattr(getattr(err, "response", None), "status_code", 0)
    if code in (401, 403) or "403" in text or "401" in text:
        return (f"Hugging Face refused to {doing}. Your token needs WRITE access: create one at "
                "huggingface.co/settings/tokens and paste it in Settings.")
    if code == 402 or "402" in text or re.search(r"\bpro\b", text, re.I):
        return f"Hugging Face refused to {doing}: ZeroGPU Spaces need a PRO account. ({text})"
    return f"Could not {doing}: {text}"


def start(key: str, hf_token: str) -> dict:
    """Deploy in the background; a second press while one is running just reports it."""
    s = spec(key)
    if not hf_token.strip():
        raise SpaceDeployError("Connect your Hugging Face account first.")
    with _lock:
        already_running = _state.get(key, {}).get("status") == "running"
        if not already_running:
            _state[key] = {"status": "running", "message": "Starting…", "startedAt": time.time(), "finishedAt": None,
                           "spaceId": "", "spaceUrl": "", "stage": ""}
    # status() takes the same lock, so it must only be called once this one is released.
    if not already_running:
        threading.Thread(target=_worker, args=(s, hf_token.strip()), daemon=True).start()
    return status(key)


def status(key: str, space_id: str = "") -> dict:
    """Where the deploy is, including — once uploaded — whether the Space itself is up.

    The upload finishes long before the Space is usable: Hugging Face installs torch, then the
    app downloads the model on first start. So "building" is followed through the Space's own
    runtime stage until it reports RUNNING (ready) or a failure stage (error, with a link to
    the logs). `space_id` lets the screen ask about a Space deployed in an earlier session.
    """
    s = spec(key)
    with _lock:
        state = dict(_state.get(key) or {})
    space_id = state.get("spaceId") or space_id.strip()
    if not state:
        state = {"status": "idle", "message": "", "spaceId": space_id, "spaceUrl": space_page(space_id) if space_id else ""}
    if space_id and state.get("status") in ("building", "ready", "idle"):
        stage = hf_spaces.stage(space_id)
        state["stage"] = stage
        if stage == "RUNNING":
            state.update(status="ready", message=f"{s.title} is running.")
        elif stage in FAILED_STAGES:
            state.update(status="error", message=f"The Space stopped with {stage}. Open its logs on Hugging Face "
                                                 "to see why, then press the button again to re-upload.")
        elif stage == "PAUSED":
            state.update(status="error", message="The Space is paused. Restart it on its Hugging Face page.")
        elif stage and state.get("status") != "idle":
            state["message"] = {
                "BUILDING": "Installing the Space's packages — a few minutes.",
                "APP_STARTING": "Starting up and downloading the model — the first start takes 5–10 minutes.",
                "RUNNING_APP_STARTING": "Starting up and downloading the model — the first start takes 5–10 minutes.",
                "SLEEPING": "Built. It's asleep and wakes on the first request.",
            }.get(stage, f"Hugging Face reports: {stage}.")
            if stage == "SLEEPING":
                state["status"] = "ready"
    started, finished = state.get("startedAt"), state.get("finishedAt")
    state["elapsedSeconds"] = int((finished or time.time()) - started) if started else 0
    state["spaceUrl"] = space_page(space_id) if space_id else ""
    state["spaceId"] = space_id
    return state
