"""App-side half of Video Brief: the examples, the prompt, and picking the best candidate.

Everything that decides what the model writes lives here, not in the container (modal_backend.py), so a prompt or
example change ships with an app update and never needs the user to redeploy their GPU.

THE EXAMPLES are 2,064 briefs of real top-15% Instagram/Facebook videos across 11 niches, described by a vision
model from the reels themselves. They live in a Hugging Face dataset (EXAMPLES_REPO) and are read with the user's
own HF token from Settings, so access is controlled on the Hub rather than shipped inside the installer. For each
request the three from the same niche whose topics overlap most are shown to the model as references.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time

EXAMPLES_REPO = os.environ.get("VIDEO_BRIEF_EXAMPLES_REPO", "").strip() or "vivekchakraverty/fbig-video-brief-examples"
EXAMPLES_FILE = "brief_examples.jsonl"
EXAMPLES_PAGE = f"https://huggingface.co/datasets/{EXAMPLES_REPO}"
N_EXAMPLES = 3
#: Re-check the Hub for a newer example set at most this often; in between, the in-memory copy is used.
REFRESH_SECONDS = 24 * 3600

SYSTEM = "You are a creative director who plans short-form social videos that perform."
FIELDS = ("prompt", "short_prompt", "hook", "subject", "setting", "people", "style", "lighting", "palette", "pacing",
          "on_screen_text", "shots", "negative_prompt")
KINDS = {"ig_reel": "Instagram Reel", "ig_post": "Instagram video post", "fb_post": "Facebook video",
         "fb_ad": "Facebook/Instagram video ad"}
#: The niches the examples cover. Any other niche still works, with examples drawn from all of them.
NICHES = ("Beauty & cosmetics", "Education", "Electronics", "Entertainment & events", "Fashion & apparel",
          "Fitness & wellness", "Gaming", "Grocery & retail", "Restaurants & cafes", "Small-business promotions",
          "Travel & hospitality")
SCHEMA = """
Use exactly these keys, in this order: prompt (one 60-120 word paragraph a text-to-video model can render: subject,
action, setting, camera, lighting, style, palette, vertical 9:16), short_prompt (under 25 words), hook (what happens in
the first 2 seconds), subject, setting, people, style, lighting, palette, pacing, on_screen_text (list, at most 8),
shots (list of at most 8 objects with "time" like "0-3s" and "shot"), negative_prompt (under 40 words, comma-separated; never list
anything the prompt or shots show, such as hands, people or on-screen text when the video uses them)."""
EXAMPLES_HEAD = ("Here are briefs of real top-performing videos from this niche, for reference. Learn what makes them "
                 "concrete and filmable, but do not copy them: write a new brief for the requested topic.")
STOP = {"the", "and", "for", "with", "you", "your", "this", "that", "are", "from", "how", "what", "our", "all"}


class VideoBriefError(RuntimeError):
    """Something went wrong. The message is written for a person."""


# ---------------------------------------------------------------- examples

_pool: list[dict] | None = None
_pool_at = 0.0
_pool_lock = threading.Lock()


def _words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z][a-z]+", (s or "").lower()) if len(w) > 2 and w not in STOP}


def _norm(s: str) -> str:  # "restaurants_cafes" and "Restaurants & cafes" both -> "restaurantscafes"
    return re.sub(r"[^a-z]", "", (s or "").lower())


def parse_pool(text: str) -> list[dict]:
    pool = []
    for line in text.split("\n"):
        if not line.strip():
            continue
        r = json.loads(line)
        try:
            b = json.loads(r["brief"])
        except (ValueError, TypeError):
            continue
        pool.append({**r, "words": _words(f"{r.get('topic', '')} {b.get('subject', '')} {b.get('short_prompt', '')}")})
    return pool


def load_examples(hf_token: str) -> list[dict]:
    """The example set, downloaded once with the user's HF token and refreshed daily."""
    global _pool, _pool_at
    with _pool_lock:
        if _pool is not None and time.time() - _pool_at < REFRESH_SECONDS:
            return _pool
        from huggingface_hub import hf_hub_download
        try:
            path = hf_hub_download(EXAMPLES_REPO, EXAMPLES_FILE, repo_type="dataset", token=hf_token or None)
        except Exception as exc:  # noqa: BLE001
            if _pool is not None:  # offline or the Hub hiccuped: keep using what we have
                return _pool
            text = str(exc)
            if any(k in text for k in ("401", "403", "gated", "Unauthorized", "Repository Not Found", "404")):
                raise VideoBriefError(
                    f"Couldn't read the example briefs. Open {EXAMPLES_PAGE} while signed in to Hugging Face, "
                    "request access, and make sure the token in Settings belongs to that account.") from exc
            raise VideoBriefError(f"Couldn't download the example briefs: {text}") from exc
        with open(path, encoding="utf-8") as f:
            _pool = parse_pool(f.read())
        _pool_at = time.time()
        return _pool


def pick_examples(pool: list[dict], niche: str, kind: str, topic: str, k: int = N_EXAMPLES) -> list[dict]:
    q = _words(topic)
    same = [p for p in pool if _norm(p["niche"]) == _norm(niche)] or pool
    return sorted(same, key=lambda p: len(q & p["words"]) / (len(q | p["words"]) or 1) + 0.05 * (p["kind"] == kind),
                  reverse=True)[:k]


# ---------------------------------------------------------------- prompt

def _a(noun: str) -> str:
    return ("an " if noun[:1].upper() in "AEIOU" else "a ") + noun


def build_instruction(content_type: str, niche: str, topic: str, seconds: float | None) -> str:
    """The request in the wording the examples were indexed under, always aiming at the top tier."""
    lines = [f"Write a video brief for {_a(KINDS.get(content_type, 'Instagram Reel'))} for {_a(niche.strip())} brand.",
             "Performance: top 15%.", f"Topic: {topic.strip().rstrip('.')}."]
    if seconds:
        lines.append(f"Length: about {max(5, 5 * round(float(seconds) / 5))} s.")
    lines.append("Answer with the brief as JSON.")
    return "\n".join(lines)


def build_messages(instruction: str, examples: list[dict]) -> list[dict]:
    block = ""
    if examples:
        block = "\n\n".join([EXAMPLES_HEAD] + [f"Example {i} (topic: {e['topic']}):\n{e['brief']}"
                                               for i, e in enumerate(examples, 1)]) + "\n\n"
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": block + instruction + SCHEMA}]


# ---------------------------------------------------------------- checking

def parse(text: str):
    t = re.sub(r"^```(?:json)?|```$", "", (text or "").strip(), flags=re.M).strip()
    try:
        return json.loads(t)
    except ValueError:
        m = re.search(r"\{.*\}", t, re.S)
        try:
            return json.loads(m.group(0)) if m else None
        except ValueError:
            return None


def checks(instruction: str, b) -> dict[str, bool]:
    """Format checks, the same ones the offline evaluation used."""
    if not isinstance(b, dict):
        return {"json": False}
    shots = b.get("shots") if isinstance(b.get("shots"), list) else []
    words = len(str(b.get("prompt") or "").split())
    out = {"json": True, "all_fields": all(b.get(k) not in (None, "", []) for k in FIELDS),
           "shots_2_8": 2 <= len(shots) <= 8, "prompt_len": 40 <= words <= 160,
           "vertical": "9:16" in str(b.get("prompt") or ""),
           "short_negative": len(str(b.get("negative_prompt") or "").split()) <= 60}
    if m := re.search(r"Length: about (\d+) s", instruction):
        ends = [int(x) for s in shots if isinstance(s, dict) for x in re.findall(r"(\d+)\s*s\b", str(s.get("time", "")))[-1:]]
        out["fits_length"] = not ends or max(ends) <= int(m.group(1)) * 1.5 + 3
    return out


_TEXTY = {"text", "texts", "subtitle", "subtitles", "caption", "captions", "overlay", "overlays", "title", "titles"}
_PEOPLE = {"people", "person", "faces", "face", "human", "humans"}


def _stem(w: str) -> str:
    return w[:-1] if len(w) > 3 and w.endswith("s") else w


def clean_negative(b: dict) -> dict:
    """Drop "avoid" terms the brief itself uses. Example briefs carry a boilerplate negative ("people, hands, text,
    ...") that the model copies even when its own prompt has a hand stirring a drink and a text tag, and the
    instruction alone didn't stop it (measured); a text-to-video model given both would fight itself."""
    neg = b.get("negative_prompt")
    if not isinstance(neg, str) or not neg.strip():
        return b
    shown = " ".join(str(b.get(k) or "") for k in ("prompt", "short_prompt", "hook", "subject", "setting", "people",
                                                    "shots")).lower()
    shown_words = {_stem(w) for w in re.findall(r"[a-z]+", shown)}
    has_text = bool(b.get("on_screen_text")) or any(w in shown for w in ("text overlay", "on-screen text", "reading '"))
    has_people = str(b.get("people") or "").strip().lower() not in ("", "none", "no people", "n/a")
    keep = []
    for term in [t.strip() for t in neg.split(",") if t.strip()]:
        words = {_stem(w) for w in re.findall(r"[a-z]+", term.lower())}
        if (words & _TEXTY and has_text) or (words & _PEOPLE and has_people):
            continue
        if len(words) == 1 and words <= shown_words:  # a one-word ban on something the video shows
            continue
        keep.append(term)
    return {**b, "negative_prompt": ", ".join(keep)}


def pick_best(instruction: str, texts: list[str]) -> dict:
    """The first candidate meeting every check, else the one meeting most. Raises if none is even JSON."""
    cands = []
    for t in texts:
        b = parse(t)
        c = checks(instruction, b)
        cands.append({"brief": b if isinstance(b, dict) else None, "checks": c, "met": sum(c.values()), "total": len(c)})
    if not cands or not any(c["brief"] for c in cands):
        raise VideoBriefError("The model didn't return a usable brief. Try again.")
    best = max(cands, key=lambda c: (c["brief"] is not None, c["met"] == c["total"], c["met"]))
    return {"brief": clean_negative(best["brief"]), "checks": best["checks"], "allChecksMet": best["met"] == best["total"],
            "candidatesPassing": sum(c["met"] == c["total"] for c in cands), "candidates": len(cands)}
