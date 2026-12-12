"""App-side Modal plumbing for Video Brief: deploy into the user's workspace, report progress, generate.

Same shape as app/emailwriter/modal_runtime.py and for the same reason: calls go over the Modal SDK by name with
the user's own API token, so there is no public endpoint, shared secret or URL to keep in sync.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Optional

import modal
import modal.exception
from modal.runner import deploy_app

from . import briefs
from .briefs import VideoBriefError
from .modal_backend import APP_NAME, FUNCTION_NAME, MAX_NEW_TOKENS, build_app

FIRST_DEPLOY_HINT = ("The first setup builds a GPU container and bakes in about 16 GB of model weights, usually "
                     "5-10 minutes. Later runs reuse it.")


@dataclass(frozen=True)
class ModalConfig:
    token_id: str
    token_secret: str

    @property
    def configured(self) -> bool:
        return bool(self.token_id.strip() and self.token_secret.strip())


_clients: dict[tuple[str, str], object] = {}
_clients_lock = threading.Lock()
_provision_lock = threading.Lock()
_provision: dict = {"status": "idle", "message": "", "startedAt": None, "finishedAt": None, "appPageUrl": ""}
_provision_thread: Optional[threading.Thread] = None


def _get_client(cfg: ModalConfig):
    if not cfg.configured:
        raise VideoBriefError("Add your Modal API token in Settings > Video Brief GPU.")
    key = (cfg.token_id.strip(), cfg.token_secret.strip())
    with _clients_lock:
        client = _clients.get(key)
        if client is None:
            try:
                client = modal.Client.from_credentials(*key)
            except modal.exception.AuthError as exc:
                raise VideoBriefError(f"Modal rejected those credentials. Check them in Settings. ({exc})") from exc
            except Exception as exc:  # noqa: BLE001 - network, version mismatch, ...
                raise VideoBriefError(f"Couldn't connect to Modal: {exc}") from exc
            _clients[key] = client
        return client


def _set_provision(**fields) -> None:
    with _provision_lock:
        _provision.update(fields)


def provision_status() -> dict:
    with _provision_lock:
        state = dict(_provision)
    started, finished = state.get("startedAt"), state.get("finishedAt")
    state["elapsedSeconds"] = int((finished or time.time()) - started) if started else 0
    state["hint"] = FIRST_DEPLOY_HINT
    return state


def _provision_worker(cfg: ModalConfig) -> None:
    try:
        result = deploy_app(build_app(), name=APP_NAME, client=_get_client(cfg))
        _set_provision(status="ready", message="Your Video Brief GPU is deployed and ready.", finishedAt=time.time(),
                       appPageUrl=getattr(result, "app_page_url", "") or "")
    except Exception as exc:  # noqa: BLE001 - surfaced to the user as a status message
        _set_provision(status="error", message=f"Modal setup failed: {exc}", finishedAt=time.time())


def provision(cfg: ModalConfig) -> dict:
    """Start a deploy into the user's workspace. Returns immediately; poll provision_status."""
    global _provision_thread
    if not cfg.configured:
        raise VideoBriefError("Add your Modal API token in Settings > Video Brief GPU.")
    if _provision_thread is not None and _provision_thread.is_alive():
        return provision_status()
    _set_provision(status="running", message="Deploying to your Modal workspace...", startedAt=time.time(),
                   finishedAt=None, appPageUrl="")
    _provision_thread = threading.Thread(target=_provision_worker, args=(cfg,), daemon=True)
    _provision_thread.start()
    return provision_status()


def write_brief(cfg: ModalConfig, hf_token: str, content_type: str, niche: str, topic: str,
                seconds: float | None, n: int = 4) -> dict:
    """One brief on the user's own GPU: examples and prompt built here, n candidates sampled there, best kept."""
    t0 = time.time()
    instruction = briefs.build_instruction(content_type, niche, topic, seconds)
    examples = briefs.pick_examples(briefs.load_examples(hf_token), niche, briefs.KINDS.get(content_type, ""), topic)
    messages = briefs.build_messages(instruction, examples)
    client = _get_client(cfg)
    try:
        fn = modal.Function.from_name(APP_NAME, FUNCTION_NAME, client=client)
        texts = fn.remote(messages, n, 0.7, MAX_NEW_TOKENS)
    except modal.exception.NotFoundError as exc:
        raise VideoBriefError("Your Modal workspace has no Video Brief backend yet. Open Settings > Video Brief GPU "
                              "and click \"Set up the Video Brief GPU\".") from exc
    except modal.exception.AuthError as exc:
        raise VideoBriefError(f"Modal rejected your API token. Check it in Settings. ({exc})") from exc
    except Exception as exc:  # noqa: BLE001 - out of credit, GPU unavailable, timeout, ...
        raise VideoBriefError(f"Modal generation failed: {exc}") from exc
    best = briefs.pick_best(instruction, list(texts or []))
    return {**best, "instruction": instruction, "examples": [e["topic"] for e in examples],
            "seconds": round(time.time() - t0, 1)}
