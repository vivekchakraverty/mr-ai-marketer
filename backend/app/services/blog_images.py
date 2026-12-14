"""Illustrations for a Blog Writer article: drawn in a chosen style, captioned, with alt text.

Runs on the user's own Hugging Face token, against open text-to-image models served through
HF Inference Providers. Nothing here needs a GPU of the user's or a paid account beyond the
monthly credits every Hugging Face account gets.

The shape of it:

  plan()     one call to a small instruct model reads the article's sections and writes, per
             picture, what to draw, a caption a reader sees, and alt text for screen readers
             and search. If the model is unreachable a template does the same from the
             headings, so pictures never depend on it.
  draw()     renders one prompt in one style, trying the models in order.
  place()    puts each picture into the markdown under the section it illustrates, as
             `![alt](url "caption")` plus a visible caption line. The Blog Publisher already
             keeps both when it publishes, so they reach the live page.

ALT TEXT AND THE KEYWORD. Alt text is for people who can't see the picture first; a keyword
that doesn't describe it is keyword stuffing, which search engines discount and screen-reader
users have to sit through. So the model is asked to work the keyword in only where it fits
the description, and `alt_with_keyword` adds it plainly when the model left it out, rather
than repeating it or rewriting the description around it.
"""

from __future__ import annotations

import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)

# Open text-to-image models, tried in order. FLUX.1-schnell first: it is the fastest and
# cheapest per picture by a wide margin (four steps), which matters when an article asks for
# five. FLUX.1-dev draws finer detail at several times the cost; SDXL is the long-standing
# fallback that more providers serve than either.
IMAGE_MODELS = (
    "black-forest-labs/FLUX.1-schnell",
    "black-forest-labs/FLUX.1-dev",
    "stabilityai/stable-diffusion-xl-base-1.0",
)

#: Small instruct models that write the picture plan. The same list the post composers'
#: image prompts use, for the same reason: whichever one the user's providers serve.
PLAN_MODELS = (
    "Qwen/Qwen3-4B-Instruct-2507",
    "Qwen/Qwen3-Next-80B-A3B-Instruct",
    "Qwen/Qwen2.5-7B-Instruct",
)

#: 16:9, the shape blog themes crop hero and inline images to. Both sides are multiples of
#: 64, which every one of the models above needs.
WIDTH, HEIGHT = 1344, 768
MAX_IMAGES = 5
ALT_LIMIT = 125  # the length screen readers commonly read before cutting off
CAPTION_LIMIT = 160
TIMEOUT = 180

# Diffusion models write gibberish when asked for words, and a picture with fake text in it
# looks broken on a real blog. Every style says so; FLUX has no negative prompt to put it in.
_NO_TEXT = "no text, no letters, no words, no watermark, no logos"


@dataclass(frozen=True)
class Style:
    id: str
    label: str
    hint: str  # one line for the picker
    prompt: str  # appended to what to draw


STYLES: tuple[Style, ...] = (
    Style("photo", "Photo", "Natural, editorial photography",
          "professional editorial photograph, natural light, shallow depth of field, sharp focus, realistic detail"),
    Style("cinematic", "Cinematic", "Dramatic light, film still",
          "cinematic film still, dramatic lighting, anamorphic look, rich colour grading, atmospheric"),
    Style("flat", "Flat vector", "Clean shapes, few colours",
          "flat vector illustration, clean geometric shapes, limited colour palette, minimal shading, modern"),
    Style("editorial", "Editorial", "Magazine-style illustration",
          "conceptual editorial illustration in the style of a magazine feature, bold composition, textured shading"),
    Style("isometric", "Isometric", "3D diagram look",
          "isometric 3D illustration, soft shadows, clean pastel colours, detailed miniature scene"),
    Style("3d", "3D render", "Soft clay-like 3D",
          "soft 3D render, clay material, rounded forms, studio lighting, gentle shadows, octane render"),
    Style("watercolor", "Watercolour", "Loose paint on paper",
          "watercolour painting, loose brush strokes, soft washes of colour, visible paper texture"),
    Style("line", "Line art", "Ink drawing, hand-drawn",
          "black ink line drawing, hand-drawn, fine linework, white background, sketchbook style"),
    Style("minimal", "Minimal", "Lots of space, one subject",
          "minimalist composition, single subject, generous negative space, muted colours, calm"),
    Style("retro", "Retro poster", "Mid-century print",
          "retro mid-century poster art, screen-print texture, bold flat colours, vintage feel"),
    Style("papercut", "Paper cut", "Layered paper craft",
          "layered paper-cut craft illustration, depth from stacked paper, soft shadows, handmade"),
    Style("anime", "Anime", "Japanese animation style",
          "anime illustration, studio-quality cel shading, vibrant colours, detailed background"),
)
STYLE_IDS = {s.id for s in STYLES}


class ImageError(Exception):
    """A picture could not be made. The message is written for the user."""


@dataclass
class PlannedImage:
    heading: str  # the section it illustrates; "" for the opening picture
    prompt: str
    caption: str
    alt: str


@dataclass
class ArticleImage:
    url: str
    path: str
    heading: str
    prompt: str
    caption: str
    alt: str
    style: str
    model: str


@dataclass
class ImageResult:
    markdown: str
    images: list[ArticleImage] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def style(style_id: str) -> Style:
    for s in STYLES:
        if s.id == style_id:
            return s
    raise ImageError(f"Unknown image style “{style_id}”.")


# --- Reading the article ---------------------------------------------------------------------


def sections(markdown: str) -> list[tuple[str, str]]:
    """(heading, first paragraph) for the opening and each ## section, in order."""
    found: list[tuple[str, str]] = []
    heading, body = "", []
    in_code = False
    for line in markdown.splitlines():
        if line.strip().startswith("```"):
            in_code = not in_code
        if not in_code and re.match(r"#{1,3}\s", line):
            found.append((heading, " ".join(body)))
            level = len(line) - len(line.lstrip("#"))
            heading = "" if level == 1 else line.lstrip("#").strip()
            body = []
            continue
        text = line.strip()
        if text and not in_code and not text.startswith(("![", "|", ">")) and len(" ".join(body)) < 600:
            body.append(re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text))
    found.append((heading, " ".join(body)))
    # Sections with nothing under them (a title line, an empty heading) can't be illustrated.
    return [(h, b) for h, b in found if b.strip()]


def pick_sections(found: list[tuple[str, str]], count: int) -> list[tuple[str, str]]:
    """The opening plus sections spread evenly through the article."""
    if count <= 0 or not found:
        return []
    if count >= len(found):
        return found
    picked = [found[0]]
    rest = found[1:]
    want = count - 1
    for i in range(want):
        picked.append(rest[round((i + 0.5) * len(rest) / want - 0.5)])
    return picked


# --- Alt text ------------------------------------------------------------------------------


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.casefold()).strip()


def mentions(text: str, keyword: str) -> bool:
    k = _norm(keyword)
    return bool(k) and f" {k} " in f" {_norm(text)} "


def _trim(text: str, limit: int) -> str:
    text = " ".join(text.split()).strip()
    if len(text) <= limit:
        return text
    # One character is kept for the ellipsis.
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(",;:–— ")
    return cut + "…" if cut else text[: limit - 1] + "…"


def alt_with_keyword(alt: str, keyword: str) -> str:
    """Alt text that describes the picture and names the keyword once, within ALT_LIMIT."""
    alt = " ".join((alt or "").split()).strip().rstrip(".")
    keyword = " ".join((keyword or "").split()).strip()
    if not keyword:
        return _trim(alt, ALT_LIMIT)
    if mentions(alt, keyword):
        if len(alt) <= ALT_LIMIT:
            return alt
        # Trimming must not cut the keyword off the end.
        start = _norm(alt).find(_norm(keyword))
        if start + len(keyword) <= ALT_LIMIT - 1:
            return _trim(alt, ALT_LIMIT)
    # Leading with it keeps it inside the part a screen reader reads, however long the rest is.
    lead = keyword[0].upper() + keyword[1:]
    if not alt:
        return _trim(lead, ALT_LIMIT)
    # Keep acronyms ("SEO tools…") as they are; lower an ordinary capital ("A desk" → "a desk").
    acronym = len(alt) > 1 and alt[0].isupper() and alt[1].isupper()
    rest = alt if acronym else alt[0].lower() + alt[1:]
    return _trim(f"{lead}: {rest}", ALT_LIMIT)


# --- Planning ------------------------------------------------------------------------------

_PLAN_SYSTEM = """You art-direct the illustrations for a blog article.
For each numbered section you get, write one picture that fits it, as JSON:
{"images": [{"n": 1, "prompt": "...", "caption": "...", "alt": "..."}]}

prompt: what to draw, 20 to 45 words. A concrete scene or object with a clear subject,
setting and mood. Never ask for text, words, labels, signs, anything "labeled" or
"written", charts with numbers, logos or brand names, or real people's faces. Do not name
an art style; that is added separately.
caption: one sentence shown under the picture, at most 20 words, that ties it to the
section. Not a description of the picture. Do not repeat the keyword in captions; the alt
text carries it.
alt: what the picture shows, for someone who cannot see it, at most 90 characters. Use the
keyword once if it fits what is shown naturally; never stuff it in. No "image of".
Reply with the JSON only."""


def _template(heading: str, body: str, topic: str) -> tuple[str, str, str]:
    subject = heading or topic
    first = re.split(r"(?<=[.!?])\s", body.strip(), maxsplit=1)[0]
    prompt = f"A scene that conveys “{subject}”: {first[:200]}"
    caption = _trim(first, CAPTION_LIMIT) if first else subject
    alt = f"Illustration for {subject}"
    return prompt, caption, alt


def _parse_plan(text: str, count: int) -> dict[int, dict]:
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        return {}
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return {}
    out: dict[int, dict] = {}
    for item in data.get("images", []) if isinstance(data, dict) else []:
        try:
            n = int(item.get("n"))
        except (TypeError, ValueError, AttributeError):
            continue
        if 1 <= n <= count and all(isinstance(item.get(k), str) and item[k].strip() for k in ("prompt", "caption", "alt")):
            out[n] = item
    return out


def plan(markdown: str, *, topic: str, keyword: str, count: int, hf_token: str, client=None) -> tuple[list[PlannedImage], str]:
    """What to draw for each picked section. Returns (plans, note); never raises."""
    picked = pick_sections(sections(markdown), min(count, MAX_IMAGES))
    if not picked:
        return [], ""
    listing = "\n\n".join(
        f"{i}. {h or 'Opening'}\n{b[:500]}" for i, (h, b) in enumerate(picked, 1)
    )
    user = f"Article: {topic}\nKeyword: {keyword or '(none)'}\n\nSections:\n\n{listing}"
    written: dict[int, dict] = {}
    note = ""
    if client is None and hf_token.strip():
        from huggingface_hub import InferenceClient

        client = InferenceClient(api_key=hf_token.strip(), timeout=60)
    if client is not None:
        for model in PLAN_MODELS:
            try:
                reply = client.chat_completion(
                    model=model,
                    messages=[{"role": "system", "content": _PLAN_SYSTEM}, {"role": "user", "content": user}],
                    max_tokens=220 * len(picked) + 100,
                    temperature=0.7,
                )
                written = _parse_plan(reply.choices[0].message.content or "", len(picked))
                if written:
                    break
            except Exception as err:  # noqa: BLE001 — next model, then the template
                log.info("[blog-images] %s unavailable for planning: %s", model, str(err)[:200])
    if len(written) < len(picked):
        note = (
            "Some picture descriptions came from the section headings, because no writing model answered."
            if not written
            else ""
        )
    plans = []
    for i, (heading, body) in enumerate(picked, 1):
        item = written.get(i)
        if item:
            prompt, caption, alt = item["prompt"], item["caption"], item["alt"]
        else:
            prompt, caption, alt = _template(heading, body, topic)
        plans.append(
            PlannedImage(
                heading=heading,
                prompt=" ".join(prompt.split())[:600],
                caption=_trim(caption, CAPTION_LIMIT),
                alt=alt_with_keyword(alt, keyword),
            )
        )
    return plans, note


# --- Drawing ---------------------------------------------------------------------------------


# Image models draw any words a prompt names as lettering, whatever "no text" says, so a
# clause that asks for writing, or names ideas as things ("markers like time saved"), goes.
_TEXTY = re.compile(
    r"\b(label(?:l?ed|s)?|written|writing|inscri\w*|reading|saying|says|words?|text|letter(?:ing|s)?|"
    r"signs?|captions?|titled|headline|slogan|numbers?|percent\w*)\b|[\"“”‘’]",
    re.IGNORECASE,
)


def scrub(prompt: str) -> str:
    """The prompt without the clauses that would put lettering in the picture."""
    # "markers like time saved", "such as revenue": keep the thing, drop the list of ideas.
    prompt = re.sub(r"\s*,?\s*(?:\b(?:like|representing|symboli[sz]ing)\b|\bsuch as\b)[^,;.]*", "", prompt, flags=re.IGNORECASE)
    parts = re.split(r"(?<=[,;.])\s+|\s+(?=with\b|each\b|showing\b|that\b)", " ".join(prompt.split()))
    kept = [part for part in parts if not _TEXTY.search(part)]
    out = " ".join(kept).strip(" ,;")
    return out or prompt


def full_prompt(prompt: str, style_id: str) -> str:
    return f"{scrub(prompt).rstrip('.')}. {style(style_id).prompt}, {_NO_TEXT}"


def _friendly(err: Exception) -> str:
    status = getattr(getattr(err, "response", None), "status_code", None)
    text = str(err)
    if status in (401, 403):
        return "Hugging Face rejected the token. Reconnect it in Settings."
    if status == 402 or "exceeded your monthly included credits" in text:
        return "Your Hugging Face inference credits are used up for this month."
    if "not supported by any provider" in text:
        return "no provider enabled on your Hugging Face account serves this model"
    return text.split("\n")[0][:200]


def draw(prompt: str, style_id: str, hf_token: str, client=None):
    """(PIL image, model). Tries each model; raises ImageError with the last reason."""
    if client is None:
        if not hf_token.strip():
            raise ImageError("Connect your Hugging Face account in Settings first.")
        from huggingface_hub import InferenceClient

        client = InferenceClient(api_key=hf_token.strip(), timeout=TIMEOUT)
    text = full_prompt(prompt, style_id)
    last = ""
    for model in IMAGE_MODELS:
        try:
            return client.text_to_image(text, model=model, width=WIDTH, height=HEIGHT), model
        except Exception as err:
            last = _friendly(err)
            if last.startswith(("Hugging Face rejected", "Your Hugging Face inference credits")):
                raise ImageError(last) from err
            log.info("[blog-images] %s failed: %s", model, last)
    raise ImageError(f"No image model could draw this picture ({last}).")


def save(image, folder: Path, name: str) -> Path:
    """A web-sized JPEG: the models return 1–2 MB PNGs that would slow every page they're on."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    image.convert("RGB").save(path, "JPEG", quality=86, optimize=True, progressive=True)
    return path


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-")[:50] or "illustration"


# --- Placing ---------------------------------------------------------------------------------


def _escape_title(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"')


def _escape_alt(text: str) -> str:
    return text.replace("[", "(").replace("]", ")")


def figure_markdown(url: str, alt: str, caption: str) -> str:
    return f'![{_escape_alt(alt)}]({url} "{_escape_title(caption)}")\n*{caption}*'


def place(markdown: str, images: list[ArticleImage]) -> str:
    """Each picture goes after the first paragraph of its section; the opening one after the
    article's first paragraph. A section that can't be found gets its picture at the end."""
    lines = markdown.split("\n")
    by_heading: dict[str, list[ArticleImage]] = {}
    for img in images:
        by_heading.setdefault(_norm(img.heading), []).append(img)
    out: list[str] = []
    current = ""
    waiting: list[ArticleImage] = by_heading.pop("", [])
    in_para = False
    in_code = False

    def flush() -> None:
        nonlocal waiting
        # Blank lines on both sides, or the caption line runs into the next paragraph.
        if out and out[-1].strip():
            out.append("")
        for img in waiting:
            out.extend([figure_markdown(img.url, img.alt, img.caption), ""])
        waiting = []

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code = not in_code
        heading = not in_code and re.match(r"#{1,6}\s", line)
        if heading:
            if in_para:
                flush()
                in_para = False
            out.append(line)
            level = len(line) - len(line.lstrip("#"))
            if level > 1:
                current = _norm(line.lstrip("#"))
                waiting.extend(by_heading.pop(current, []))
            continue
        if not stripped:
            if in_para and waiting:
                flush()
                in_para = False
                continue
            in_para = False
        elif not in_code:
            in_para = True
        out.append(line)
    if waiting:
        flush()
    for rest in by_heading.values():
        for img in rest:
            out.extend(["", figure_markdown(img.url, img.alt, img.caption)])
    return "\n".join(out).rstrip() + "\n"


def illustrate(
    markdown: str,
    *,
    topic: str,
    keyword: str,
    style_id: str,
    count: int,
    hf_token: str,
    folder: Path,
    url_for,
    client=None,
) -> ImageResult:
    """Plan, draw and place the pictures. A picture that fails is left out with a note."""
    style(style_id)  # an unknown style fails here, before any credits are spent
    plans, note = plan(markdown, topic=topic, keyword=keyword, count=count, hf_token=hf_token, client=client)
    notes = [note] if note else []
    if not plans:
        return ImageResult(markdown=markdown, notes=notes + ["The article has no sections to illustrate."])

    def one(item: tuple[int, PlannedImage]):
        n, p = item
        try:
            image, model = draw(p.prompt, style_id, hf_token, client=client)
        except ImageError as err:
            return n, p, None, str(err)
        path = save(image, folder, f"image_{slug(keyword or topic)}-{n}.jpg")
        return n, p, (path, model), ""

    # Three at a time: fast enough for five pictures, gentle on a free account's rate limit.
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(one, enumerate(plans, 1)))

    images: list[ArticleImage] = []
    failures = []
    for n, p, made, error in results:
        if not made:
            failures.append(error)
            continue
        path, model = made
        images.append(
            ArticleImage(
                url=url_for(path), path=str(path), heading=p.heading, prompt=p.prompt,
                caption=p.caption, alt=p.alt, style=style_id, model=model,
            )
        )
    if failures:
        reason = failures[0]
        if len(failures) == len(plans):
            notes.append(f"No pictures were made: {reason}")
        else:
            notes.append(f"{len(failures)} of {len(plans)} pictures couldn't be made: {reason}")
    return ImageResult(markdown=place(markdown, images) if images else markdown, images=images, notes=notes)
