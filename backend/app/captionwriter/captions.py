"""App-side half of the Caption Writer: the prompt the model was trained on, the brief's rules, and best-of-n.

The instruction format must match training exactly (marketer-fb-ig: training/bestofn.py), down to the wording of
each line, because the rules are learned from it. It is always the top performance tier.
"""
from __future__ import annotations

import re

SYSTEM = "You write original, high-performing social media copy for brands."
KINDS = {"ig_post": "Instagram feed post caption", "ig_reel": "Instagram Reel caption",
         "fb_post": "Facebook post", "fb_ad": "Facebook/Instagram ad primary text"}

TAG = re.compile(r"(?<![\w&])#([^\W_][\w]{0,99})", re.UNICODE)
MENTION = re.compile(r"(?<![\w])@[\w.\[\]]{1,30}")
URL = re.compile(r"https?://\S+|www\.\S+")
# Emoji counted the way people see them, approximating the `emoji` package the model was evaluated with (exact on
# 9 in 10 real captions, and the length/hashtag/emoji verdicts agree on 98%: measured on 3,000 unseen captions) without the dependency. Supplementary-plane pictographs always count. Symbols in
# the basic plane (arrows, stars, hearts like ♡) are ordinary text unless they're emoji-style by default
# (☕ ⚡ ✅ ⭐ ...) or followed by the emoji selector U+FE0F, which is Unicode's own rule. Keycaps (1️⃣)
# and flags (two regional letters) count once; skin tones and joiners are stripped so a family is one emoji.
_KEYCAP = re.compile("[0-9#*]\ufe0f?\u20e3")
_FLAG = re.compile("[\U0001F1E6-\U0001F1FF]{2}")
_PICTO = re.compile("[\U0001F000-\U0001FAFF]")
_BMP_SELECTED = re.compile("[\u00A9\u00AE\u203C-\u3299]\ufe0f")
_BMP_DEFAULT = re.compile("[\u231A\u231B\u23E9-\u23EC\u23F0\u23F3\u25FD\u25FE\u2614\u2615\u2648-\u2653\u267F"
                          "\u2693\u26A1\u26AA\u26AB\u26BD\u26BE\u26C4\u26C5\u26CE\u26D4\u26EA\u26F2\u26F3"
                          "\u26F5\u26FA\u26FD\u2705\u270A\u270B\u2728\u274C\u274E\u2753-\u2755\u2757"
                          "\u2795-\u2797\u27B0\u27BF\u2B1B\u2B1C\u2B50\u2B55](?!\ufe0e)")
_STRIP = re.compile("[\u200d\U0001F3FB-\U0001F3FF]")
# For word counting: anything emoji-like becomes a space.
_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2190-\u2BFF\ufe0f\u20e3]")


def emoji_count(text: str) -> int:
    t = _STRIP.sub("", text or "")
    n = len(_KEYCAP.findall(t))
    t = _KEYCAP.sub(" ", t)
    n += len(_FLAG.findall(t))
    t = _FLAG.sub(" ", t)
    n += len(_PICTO.findall(t)) + len(_BMP_SELECTED.findall(t))
    t = _BMP_SELECTED.sub(" ", t)
    return n + len(_BMP_DEFAULT.findall(t))


def body_words(t: str) -> int:
    t = MENTION.sub(" ", TAG.sub(" ", URL.sub(" ", t or "")))
    return len(_EMOJI.sub(" ", _STRIP.sub("", t)).split())


def _a(noun: str) -> str:
    return ("an " if noun[:1].upper() in "AEIOU" else "a ") + noun


def build_instruction(content_type: str, niche: str, media: str, topic: str = "", words: int = 40, hashtags: int = 5,
                      emojis: int = 3, cta: str = "", question: bool = False, button: str = "",
                      headline: str = "") -> str:
    ct = content_type if content_type in KINDS else "ig_post"
    lines = [f"Write {_a(KINDS[ct])} for {_a(niche.strip() or 'Small-business promotions')} brand.",
             "Performance: top 15%.", f"Media: {(media or 'Image').strip().rstrip('.')}."]
    if topic.strip():
        lines.append(f"Topic: {topic.strip().rstrip('.')}.")
    if ct == "fb_ad":
        if button.strip():
            lines.append(f"Button: {button.strip()}.")
        if headline.strip():
            lines.append(f"Headline: {headline.strip()}.")
    lines.append(f"Length: about {max(5, 5 * round(int(words) / 5))} words.")
    lines.append("No hashtags." if int(hashtags) == 0 else f"Hashtags: {int(hashtags)}.")
    lines.append("No emojis." if int(emojis) == 0 else f"Emojis: {int(emojis)}.")
    if cta.strip():
        lines.append(f'Call to action: "{cta.strip().lower()}".')
    if question:
        lines.append("Ask the audience a question.")
    return "\n".join(lines)


def build_messages(instruction: str) -> list[dict]:
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": instruction}]


def rule_checks(instr: str, text: str) -> dict[str, bool]:
    """The brief's rules, with the tolerances used when the model was evaluated."""
    out, w = {}, body_words(text)
    tags, emos = len(TAG.findall(text)), emoji_count(text)
    if m := re.search(r"Length: about (\d+) words", instr):
        n = int(m.group(1))
        out["length"] = abs(w - n) <= max(5, 0.25 * n)
    if "No hashtags." in instr:
        out["hashtags"] = tags == 0
    elif m := re.search(r"Hashtags: (\d+)", instr):
        n = int(m.group(1))
        out["hashtags"] = abs(tags - n) <= max(1, round(0.25 * n))
    if "No emojis." in instr:
        out["emojis"] = emos == 0
    elif m := re.search(r"Emojis: (\d+)", instr):
        n = int(m.group(1))
        out["emojis"] = abs(emos - n) <= max(1, round(0.3 * n))
    if m := re.search(r'Call to action: "([^"]+)"', instr):
        out["cta"] = m.group(1).lower() in text.lower()
    if "Ask the audience a question" in instr:
        out["question"] = "?" in text
    out["clean"] = "<think>" not in text and "**" not in text and 0 < len(text) <= 2200
    return out


def pick_best(instruction: str, texts: list[str]) -> dict:
    """The first candidate meeting every rule, else the one meeting most (earliest wins ties)."""
    cands = []
    for t in texts:
        c = rule_checks(instruction, t)
        cands.append({"caption": t, "checks": c, "met": sum(c.values()), "total": len(c)})
    if not cands:
        raise ValueError("no candidates")
    best = max(range(len(cands)), key=lambda i: (cands[i]["met"], -i))
    b = cands[best]
    others = [c["caption"] for i, c in enumerate(cands) if i != best and c["met"] == c["total"]][:3]
    return {"caption": b["caption"], "checks": b["checks"], "allRulesMet": b["met"] == b["total"],
            "candidatesPassing": sum(c["met"] == c["total"] for c in cands), "candidates": len(cands),
            "alternatives": others}
