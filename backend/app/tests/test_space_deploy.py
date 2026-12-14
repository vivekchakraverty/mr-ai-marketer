"""One-click Space deploy: account checks, ZeroGPU hardware, upload, and following the build. No network."""
from __future__ import annotations

import pytest

from app import config
from app.services import space_deploy as sd


class FakeApi:
    def __init__(self, pro=True, refuse_hardware=None):
        self.pro = pro
        self.refuse_hardware = refuse_hardware
        self.calls = []

    def whoami(self):
        return {"name": "alice", "isPro": self.pro}

    def create_repo(self, **kw):
        self.calls.append(("create_repo", kw))

    def request_space_hardware(self, **kw):
        self.calls.append(("request_space_hardware", kw))
        if self.refuse_hardware:
            raise self.refuse_hardware

    def upload_folder(self, **kw):
        self.calls.append(("upload_folder", kw))


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    sd._state.clear()
    monkeypatch.setattr(config, "WEBSITE_BUILDER_SPACE", "")
    yield
    sd._state.clear()


def _run(monkeypatch, api):
    monkeypatch.setattr(sd, "_api", lambda token: api)
    sd._state["website-builder"] = {"status": "running"}
    sd._worker(sd.spec("website-builder"), "hf_write")
    return sd._state["website-builder"]


def test_the_shipped_source_is_found():
    assert (sd.source_dir(sd.spec("website-builder")) / "app.py").is_file()


def test_pro_account_gets_a_zerogpu_space_with_the_shipped_code(monkeypatch):
    api = FakeApi(pro=True)
    state = _run(monkeypatch, api)
    assert state["status"] == "building", state
    names = [c[0] for c in api.calls]
    assert names == ["create_repo", "request_space_hardware", "upload_folder"]
    create = api.calls[0][1]
    assert create["repo_id"] == "alice/mr-ai-marketer-website-builder"
    assert create["space_sdk"] == "gradio" and create["space_hardware"] == "zero-a10g"
    # Requested again explicitly: create_repo ignores hardware when the Space already exists.
    assert api.calls[1][1] == {"repo_id": "alice/mr-ai-marketer-website-builder", "hardware": "zero-a10g"}
    assert api.calls[2][1]["folder_path"].endswith("website-builder-space")
    # Usable at once, without restarting the backend.
    assert config.WEBSITE_BUILDER_SPACE == "alice/mr-ai-marketer-website-builder"


def test_free_account_is_told_about_pro_before_anything_is_created(monkeypatch):
    api = FakeApi(pro=False)
    state = _run(monkeypatch, api)
    assert state["status"] == "error" and "PRO" in state["message"]
    assert api.calls == []


def test_refused_hardware_becomes_a_sentence(monkeypatch):
    import httpx
    from huggingface_hub.utils import HfHubHTTPError

    response = httpx.Response(403, request=httpx.Request("POST", "https://huggingface.co/api/spaces/x/hardware"))
    err = HfHubHTTPError("403 Forbidden: token is read-only", response=response)
    state = _run(monkeypatch, FakeApi(refuse_hardware=err))
    assert state["status"] == "error" and "WRITE access" in state["message"]


@pytest.mark.parametrize("stage,status", [
    ("BUILDING", "building"), ("APP_STARTING", "building"), ("RUNNING", "ready"),
    ("SLEEPING", "ready"), ("BUILD_ERROR", "error"), ("PAUSED", "error"),
])
def test_status_follows_the_space_until_it_runs(monkeypatch, stage, status):
    monkeypatch.setattr(sd.hf_spaces, "stage", lambda space_id, token="": stage)
    sd._state["website-builder"] = {"status": "building", "spaceId": "alice/x", "message": ""}
    got = sd.status("website-builder")
    assert got["status"] == status and got["stage"] == stage and got["message"]
    assert got["spaceUrl"] == "https://huggingface.co/spaces/alice/x"


def test_status_can_check_a_space_from_an_earlier_session(monkeypatch):
    monkeypatch.setattr(sd.hf_spaces, "stage", lambda space_id, token="": "RUNNING")
    got = sd.status("website-builder", space_id="alice/x")
    assert got["status"] == "ready" and got["spaceId"] == "alice/x"


def test_deploy_needs_a_token_and_a_known_space():
    with pytest.raises(sd.SpaceDeployError):
        sd.start("website-builder", "")
    with pytest.raises(sd.SpaceDeployError):
        sd.start("nope", "hf_x")


def test_pressing_the_button_twice_reports_the_running_deploy(monkeypatch):
    """Used to deadlock: start() asked for the status while still holding the lock status() takes."""
    import threading

    monkeypatch.setitem(sd._state, "website-builder", {"status": "running", "message": "Uploading the code…"})
    got = []
    t = threading.Thread(target=lambda: got.append(sd.start("website-builder", "tok")), daemon=True)
    t.start()
    t.join(5)
    assert got and got[0]["message"] == "Uploading the code…"
