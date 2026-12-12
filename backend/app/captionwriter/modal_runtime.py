"""App-side Modal plumbing for the Caption Writer. Same shape as app/videobrief/modal_runtime.py."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Optional

import modal
import modal.exception
from modal.runner import deploy_app

from . import captions
from .modal_backend import APP_NAME, FUNCTION_NAME, MAX_NEW_TOKENS, MODEL_PAGE, build_app

FIRST_DEPLOY_HINT = ("The first setup builds a GPU container and bakes in about 16 GB of model weights, usually "
                     "5-10 minutes. Later runs reuse it.")


class CaptionWriterError(RuntimeError):
    """Something went wrong. The message is written for a person."""


@dataclass(frozen=True)
class ModalConfig:
    token_id: str
    token_secret: str
    hf_token: str = ""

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
        raise CaptionWriterError("Add your Modal API token in Settings > Caption Writer GPU.")
    key = (cfg.token_id.strip(), cfg.token_secret.strip())
    with _clients_lock:
        client = _clients.get(key)
        if client is None:
            try:
                client = modal.Client.from_credentials(*key)
            except modal.exception.AuthError as exc:
                raise CaptionWriterError(f"Modal rejected those credentials. Check them in Settings. ({exc})") from exc
            except Exception as exc:  # noqa: BLE001
                raise CaptionWriterError(f"Couldn't connect to Modal: {exc}") from exc
            _clients[key] = client
        return client


def _explain(exc: Exception) -> str:
    """The failure users will actually hit: the model is gated, and the build 401s until they've clicked Agree."""
    text = str(exc)
    low = text.lower()
    if "401" in text or "403" in text or "gated" in low or "restricted" in low or "awaiting" in low:
        return (f"Couldn't download the caption model. Open {MODEL_PAGE} while signed in to Hugging Face, click "
                f"Agree, make sure the token in Settings belongs to that account, then run setup again. ({text})")
    return f"Modal setup failed: {text}"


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
        result = deploy_app(build_app(cfg.hf_token), name=APP_NAME, client=_get_client(cfg))
        _set_provision(status="ready", message="Your Caption Writer GPU is deployed and ready.", finishedAt=time.time(),
                       appPageUrl=getattr(result, "app_page_url", "") or "")
    except Exception as exc:  # noqa: BLE001
        _set_provision(status="error", message=_explain(exc), finishedAt=time.time())


def provision(cfg: ModalConfig) -> dict:
    global _provision_thread
    if not cfg.configured:
        raise CaptionWriterError("Add your Modal API token in Settings > Caption Writer GPU.")
    if _provision_thread is not None and _provision_thread.is_alive():
        return provision_status()
    _set_provision(status="running", message="Deploying to your Modal workspace...", startedAt=time.time(),
                   finishedAt=None, appPageUrl="")
    _provision_thread = threading.Thread(target=_provision_worker, args=(cfg,), daemon=True)
    _provision_thread.start()
    return provision_status()


def write_caption(cfg: ModalConfig, instruction: str, n: int = 8) -> dict:
    """Best of n captions on the user's own GPU, picked by the brief's rules."""
    t0 = time.time()
    client = _get_client(cfg)
    try:
        fn = modal.Function.from_name(APP_NAME, FUNCTION_NAME, client=client)
        texts = fn.remote(captions.build_messages(instruction), n, 0.8, MAX_NEW_TOKENS)
    except modal.exception.NotFoundError as exc:
        raise CaptionWriterError("Your Modal workspace has no Caption Writer backend yet. Open Settings > Caption "
                                 "Writer GPU and click \"Set up the Caption Writer GPU\".") from exc
    except modal.exception.AuthError as exc:
        raise CaptionWriterError(f"Modal rejected your API token. Check it in Settings. ({exc})") from exc
    except Exception as exc:  # noqa: BLE001
        raise CaptionWriterError(f"Modal generation failed: {exc}") from exc
    texts = [t for t in (texts or []) if t.strip()]
    if not texts:
        raise CaptionWriterError("The model returned nothing. Try again.")
    return {**captions.pick_best(instruction, texts), "instruction": instruction, "seconds": round(time.time() - t0, 1)}
