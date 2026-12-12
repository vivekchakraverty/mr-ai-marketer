"""FB + IG Topic Ideas: which post angles and topics lift engagement in a niche, from the scraped FB/IG corpus.

The numbers are precomputed (marketer-fb-ig: topics/rank.py) and shipped as one aggregate file in the same gated
dataset as Video Brief's examples, so a user who has agreed once reads both. Nothing here needs a GPU or an LLM.

Every lift is in percentile points of a WITHIN-ACCOUNT engagement percentile: +5 means accounts that post this do
5 points better than their own usual. That keeps big accounts' different habits from posing as a topic effect.
"""
from __future__ import annotations

import json
import os
import threading
import time

from ..videobrief.briefs import EXAMPLES_PAGE, EXAMPLES_REPO

STATS_FILE = "topic_stats.json"
REFRESH_SECONDS = 24 * 3600
#: Under this split-half agreement, a niche's ranking is shown but flagged as weak evidence.
MIN_RELIABILITY = 0.30
FORMATS = {"ig_post", "ig_reel", "fb_post", "fb_ad"}


class TopicIdeasError(RuntimeError):
    """Something went wrong. The message is written for a person."""


_stats: dict | None = None
_stats_at = 0.0
_lock = threading.Lock()


def load_stats(hf_token: str) -> dict:
    global _stats, _stats_at
    with _lock:
        if _stats is not None and time.time() - _stats_at < REFRESH_SECONDS:
            return _stats
        from huggingface_hub import hf_hub_download
        try:
            # Development only: read a freshly built file before it's uploaded.
            path = os.environ.get("FBIG_TOPICS_FILE") or hf_hub_download(EXAMPLES_REPO, STATS_FILE, repo_type="dataset", token=hf_token or None)
        except Exception as exc:  # noqa: BLE001
            if _stats is not None:
                return _stats
            text = str(exc)
            if any(k in text for k in ("401", "403", "gated", "Unauthorized", "Repository Not Found", "404")):
                raise TopicIdeasError(
                    f"Couldn't read the topic data. Open {EXAMPLES_PAGE} while signed in to Hugging Face, click "
                    "Agree, and make sure the token in Settings belongs to that account.") from exc
            raise TopicIdeasError(f"Couldn't download the topic data: {text}") from exc
        with open(path, encoding="utf-8") as f:
            _stats = json.load(f)
        _stats_at = time.time()
        return _stats


def niches(stats: dict) -> list[str]:
    return sorted(n["label"] for n in stats["niches"].values())


def _find(stats: dict, niche: str) -> dict:
    key = niche.strip().lower()
    for slug, n in stats["niches"].items():
        if key in (slug, n["label"].lower()):
            return n
    raise TopicIdeasError(f"There's no data for the niche \"{niche}\". Pick one from the list.")


def _rank(rows: list[dict], fmt: str) -> list[dict]:
    """Overall: shrunken lift (score). For a format: that format's own lift first, then the rest by score."""
    out = []
    for r in rows:
        r = dict(r)
        r["formatLift"] = r.get("formats", {}).get(fmt) if fmt else None
        out.append(r)
    if not fmt:
        return sorted(out, key=lambda r: -r["score"])
    return sorted(out, key=lambda r: (r["formatLift"] is None, -(r["formatLift"] if r["formatLift"] is not None
                                                                 else r["score"])))


def suggest(stats: dict, niche: str, content_type: str = "") -> dict:
    n = _find(stats, niche)
    fmt = content_type if content_type in FORMATS else ""
    gloss = stats.get("angleGloss", {})
    rel = n.get("reliability", {})
    angles = [{**a, "label": gloss.get(a["angle"], a["angle"])} for a in _rank(n["angles"], fmt)]
    topics = [{**t, "angleLabels": [gloss.get(a, a) for a in t.get("angles", [])]} for t in _rank(n["topics"], fmt)]
    weak = {k: (v is None or v < MIN_RELIABILITY) for k, v in (("angles", rel.get("angles")),
                                                                ("topics", rel.get("topics")))}
    return {"niche": n["label"], "posts": n["posts"], "accounts": n["accounts"], "window": n["window"],
            "builtAt": stats.get("builtAt", ""), "reliability": rel, "weak": weak,
            "angles": angles, "topics": topics}
