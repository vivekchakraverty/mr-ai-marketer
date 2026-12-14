"""Prompt a Hugging Face model to implement the design, and parse the files it returns.

The request goes through the Hugging Face Inference router on the user's own token, as
every other generator in the app does.
  * With a screenshot of the design: a vision-language model sees the design and reads
    the markup or Figma spec alongside it.
  * Markup alone: a coding model.

Each list falls through to the next model when the router has no enabled provider for
one. Any other error stops there and is reported.

The output contract is a set of files in plain delimiters, not JSON. Models write long
HTML reliably that way, and escaping a whole site inside a JSON string is where they go
wrong.
"""
from __future__ import annotations

import base64
import io
import logging
import re
from dataclasses import dataclass, field

from .sources import DesignSource

log = logging.getLogger(__name__)

VISION_MODELS = (
    "Qwen/Qwen3-VL-235B-A22B-Instruct",
    "Qwen/Qwen2.5-VL-72B-Instruct",
    "google/gemma-3-27b-it",
)
CODE_MODELS = (
    "Qwen/Qwen3-Coder-480B-A35B-Instruct",
    "Qwen/Qwen2.5-Coder-32B-Instruct",
    "deepseek-ai/DeepSeek-V3-0324",
)
MAX_TOKENS = 16_000
MAX_CONTINUATIONS = 2
TILE_WIDTH = 1280
TILE_HEIGHT = 1400
MAX_TILES = 4

STACKS = {
    "html": "plain HTML5 with one stylesheet (styles.css) and, only if the design needs interactivity, script.js. No frameworks, no CDNs except Google Fonts.",
    "tailwind": "HTML5 styled with Tailwind CSS utility classes, loaded from the Tailwind Play CDN script (<script src=\"https://cdn.tailwindcss.com\"></script>) with a tailwind.config block for the design's colors and fonts. Put any custom CSS in a <style> tag and interactivity in script.js.",
}
ALLOWED_FILES = {"index.html", "styles.css", "script.js"}
FILE_RE = re.compile(r"<<<FILE\s+([\w./-]+)\s*>>>\s*\n(.*?)(?:\n<<<END>>>|\Z)", re.S)


class GenerationError(RuntimeError):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


@dataclass
class Generated:
    files: dict[str, str]
    model: str
    notes: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- images


def tiles(png: bytes) -> list[bytes]:
    """Scale a design to ≤1280 px wide and cut tall pages into ≤4 slices, so each image
    stays inside what vision models read in detail."""
    from PIL import Image

    img = Image.open(io.BytesIO(png)).convert("RGB")
    if img.width > TILE_WIDTH:
        img = img.resize((TILE_WIDTH, round(img.height * TILE_WIDTH / img.width)))
    if img.height > TILE_HEIGHT * MAX_TILES:
        scale = TILE_HEIGHT * MAX_TILES / img.height
        img = img.resize((max(1, round(img.width * scale)), TILE_HEIGHT * MAX_TILES))
    out = []
    for top in range(0, img.height, TILE_HEIGHT):
        buf = io.BytesIO()
        img.crop((0, top, img.width, min(img.height, top + TILE_HEIGHT))).save(buf, "JPEG", quality=85)
        out.append(buf.getvalue())
    return out[:MAX_TILES]


def _data_uri(jpeg: bytes) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()


# --------------------------------------------------------------------------- prompt


SYSTEM = """You are a senior front-end engineer who turns designs into production websites.
Implement the design you are given as a real, deployable web page.

Rules:
- Match the design closely: layout, spacing, colors, typography, radii, shadows, imagery and every piece of copy (keep the text verbatim).
- Build it responsive and mobile-first. If you're given both a desktop and a mobile frame, those are the breakpoints. Otherwise design a sensible mobile layout yourself (stacked columns, a menu toggle for the nav).
- Use semantic HTML5 landmarks (header, nav, main, section, footer), one h1, logical heading order, alt text for every image, labels for every form control, visible focus styles and sufficient contrast.
- Put design tokens (colors, fonts, spacing, radii) in CSS custom properties (or in the Tailwind config).
- Load the design's fonts from Google Fonts when they're available there; otherwise use a close system stack.
- Use the asset files you're given by their exact paths. For any other picture use an inline SVG or a neutral placeholder <div>, never invented URLs. Icons you don't have as files become small inline SVGs.
- Include <meta charset>, the viewport meta, a <title> and a meta description written from the page's own content.
- Forms are front-end only (action="#"). Links that go nowhere get href="#".
- No lorem ipsum, no comments explaining what you did, no build step.
- Leave out anything that is part of the mockup tool rather than the website: design-canvas frames, artboard labels, annotation notes, tweak or variant panels, prototype navigation, device bezels.

Output format, exactly. No other text before, between or after the blocks:
<<<FILE index.html>>>
...complete file...
<<<END>>>
<<<FILE styles.css>>>
...complete file...
<<<END>>>
(script.js only if needed, in the same format)"""


def _kind_hint(src: DesignSource) -> str:
    return {
        "figma": "The design is a Figma file. The layer spec gives exact sizes (WxH), positions (@x,y relative to the frame), auto-layout (flex direction, gap, padding top/right/bottom/left), fills, borders, radii, shadows and text styles (family weight size/line-height color alignment). Auto-layout frames are flexbox; fixed-position layers inside plain frames are best rebuilt with flex/grid, not absolute positioning.",
        "claude": "The design is a Claude Design mockup. It may sit on a design canvas with several screens, breakpoints or variations side by side: build the primary page, and use any mobile screen as the mobile breakpoint. Drop canvas chrome, labels and tweak controls.",
        "html": "The design is an HTML mockup. Keep its content and look, but rewrite the code cleanly: no inline styles, no absolute-positioned layouts where flex or grid fits, no prototype-only scripts.",
        "url": "The design is a mockup page rendered from a link. Keep its content and look, rewritten as clean, responsive code.",
    }.get(src.kind, "")


def build_messages(src: DesignSource, stack: str, instructions: str, with_images: bool) -> list[dict]:
    parts = [
        f"Stack: {STACKS.get(stack, STACKS['html'])}",
        _kind_hint(src),
        f"Page title from the design: {src.title}",
    ]
    if src.assets:
        listing = "\n".join(f"- {p}" for p in sorted(src.assets)[:120])
        parts.append(f"Asset files available, referenced relative to index.html:\n{listing}")
    if src.origin_url:
        parts.append(f"Images with absolute URLs in the markup may be kept as they are (source: {src.origin_url}).")
    if instructions.strip():
        parts.append(f"Extra instructions from the user (follow them unless they conflict with the output format):\n{instructions.strip()[:2000]}")
    if src.spec:
        parts.append("Figma layer spec:\n" + src.spec[:80_000])
    if src.markup:
        parts.append("Mockup markup:\n```html\n" + src.markup + "\n```")
    if with_images and src.screenshots:
        parts.append("The attached images show the design top to bottom. They are the source of truth for the look.")
    text = "\n\n".join(p for p in parts if p)

    content: list[dict] = [{"type": "text", "text": text}]
    if with_images:
        for label, png in src.screenshots[:3]:
            for i, jpeg in enumerate(tiles(png)):
                content.append({"type": "text", "text": f"{label} — part {i + 1}"})
                content.append({"type": "image_url", "image_url": {"url": _data_uri(jpeg)}})
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": content if with_images else text}]


# --------------------------------------------------------------------------- parsing


def parse_files(text: str) -> dict[str, str]:
    files: dict[str, str] = {}
    for name, body in FILE_RE.findall(text):
        name = name.strip().lstrip("./")
        if name in ALLOWED_FILES:
            files[name] = body.strip("\n") + "\n"
    if "index.html" not in files:
        # Some models ignore the delimiters and use fenced blocks instead.
        for lang, name, body in re.findall(r"```(html|css|javascript|js)[^\n]*?(?:\s+([\w.-]+))?\n(.*?)```", text, re.S):
            target = name if name in ALLOWED_FILES else {"html": "index.html", "css": "styles.css"}.get(lang, "script.js")
            files.setdefault(target, body.strip("\n") + "\n")
    if "index.html" not in files:
        m = re.search(r"(<!DOCTYPE html.*?</html>)", text, re.S | re.I)
        if m:
            files["index.html"] = m.group(1) + "\n"
    return files


def finish(files: dict[str, str], title: str) -> list[str]:
    """Make the page self-consistent. Returns notes about what was repaired."""
    notes = []
    html = files["index.html"]
    if not re.search(r"<!doctype html", html, re.I):
        html = "<!DOCTYPE html>\n" + html
    if "<head" not in html.lower():
        html = re.sub(r"(<html[^>]*>)", rf"\1\n<head>\n<title>{title}</title>\n</head>", html, count=1, flags=re.I)
    if not re.search(r'name=["\']viewport', html, re.I):
        html = re.sub(r"(<head[^>]*>)", r'\1\n<meta name="viewport" content="width=device-width, initial-scale=1">', html, count=1, flags=re.I)
        notes.append("Added the missing viewport meta tag.")
    if not re.search(r"<meta[^>]+charset", html, re.I):
        html = re.sub(r"(<head[^>]*>)", r'\1\n<meta charset="utf-8">', html, count=1, flags=re.I)
    if "styles.css" in files and "styles.css" not in html:
        html = re.sub(r"(</head>)", r'<link rel="stylesheet" href="styles.css">\n\1', html, count=1, flags=re.I)
        notes.append("Linked styles.css, which the page forgot to include.")
    if "script.js" in files and "script.js" not in html:
        html = re.sub(r"(</body>)", r'<script src="script.js" defer></script>\n\1', html, count=1, flags=re.I)
    files["index.html"] = html
    return notes


# --------------------------------------------------------------------------- calling


def _model_unavailable(err: Exception) -> bool:
    status = getattr(getattr(err, "response", None), "status_code", None)
    if status in {404, 405, 501}:
        return True
    text = str(err).lower()
    return any(m in text for m in (
        "not supported by any provider", "no inference provider", "not supported by provider",
        "model is not supported", "does not support image", "image input", "not a chat model",
    ))


def _describe(err: Exception, token: str) -> str:
    text = str(err).replace(token, "[redacted]") if token else str(err)
    text = re.sub(r"hf_[A-Za-z0-9]+", "[redacted]", text)
    text = re.sub(r"data:image/[^\s\"']+", "[image]", text)
    return " ".join(text.split())[:300]


def _complete(client, model: str, messages: list[dict]) -> str:
    out = ""
    msgs = list(messages)
    for attempt in range(MAX_CONTINUATIONS + 1):
        kwargs = {}
        if model.startswith("Qwen/Qwen3") and "VL" not in model and "Coder" not in model:
            kwargs["extra_body"] = {"chat_template_kwargs": {"enable_thinking": False}}
        resp = client.chat_completion(model=model, messages=msgs, max_tokens=MAX_TOKENS, temperature=0.2, **kwargs)
        choice = resp.choices[0]
        piece = choice.message.content or ""
        out += piece
        if choice.finish_reason != "length":
            break
        # Out of tokens mid-file: ask it to carry on from exactly where it stopped.
        msgs = msgs + [
            {"role": "assistant", "content": piece},
            {"role": "user", "content": "Continue exactly where you stopped, with no repetition and no preamble."},
        ]
        log.info("website builder: continuation %s for %s", attempt + 1, model)
    return out


def generate(src: DesignSource, *, stack: str, instructions: str, hf_token: str, client=None) -> Generated:
    token = (hf_token or "").strip()
    if not token and client is None:
        raise GenerationError("Connect your Hugging Face account in Settings first.", 400)
    if client is None:
        from huggingface_hub import InferenceClient

        client = InferenceClient(api_key=token, timeout=600)

    plans = []
    if src.screenshots:
        plans += [(m, True) for m in VISION_MODELS]
    plans += [(m, False) for m in CODE_MODELS]
    if not src.markup and not src.spec:
        plans = [p for p in plans if p[1]]  # nothing but pictures: only vision models can help

    notes: list[str] = []
    last_err: Exception | None = None
    for model, with_images in plans:
        try:
            text = _complete(client, model, build_messages(src, stack, instructions, with_images))
        except Exception as err:  # noqa: BLE001 — classified below
            status = getattr(getattr(err, "response", None), "status_code", None)
            if status in (401, 403):
                raise GenerationError("Hugging Face rejected the token. Reconnect it in Settings.", 400) from err
            if status == 402:
                raise GenerationError("Your Hugging Face inference credits are used up for this month.", 402) from err
            last_err = err
            if not _model_unavailable(err):
                # Too much input for this model, a provider timeout, a 5xx: another model
                # may still manage, so note it and move on rather than give up.
                notes.append(f"{model} failed ({_describe(err, token)[:120]}); tried the next model.")
            continue
        files = parse_files(text)
        if "index.html" not in files:
            last_err = GenerationError(f"{model} didn't return a page.")
            notes.append(f"{model} returned no usable page; tried the next model.")
            continue
        if not with_images and src.screenshots:
            notes.append("No vision model was available, so the page was built from the markup without seeing the design.")
        notes += finish(files, src.title)
        return Generated(files=files, model=model, notes=notes)

    if last_err and _model_unavailable(last_err):
        raise GenerationError(
            "None of the website models is served by a provider enabled on your Hugging Face account. "
            "Enable more providers in Hugging Face → Settings → Inference Providers.", 503,
        ) from last_err
    detail = _describe(last_err, token) if last_err else "no model produced a page"
    raise GenerationError(f"Every website model failed. Last error: {detail}") from last_err


REVISE_SYSTEM = SYSTEM + "\n\nYou are revising an existing implementation. Apply the requested change, keep everything else as it is, and return every file in full."


def revise(files: dict[str, str], instruction: str, *, hf_token: str, client=None) -> Generated:
    token = (hf_token or "").strip()
    if client is None:
        if not token:
            raise GenerationError("Connect your Hugging Face account in Settings first.", 400)
        from huggingface_hub import InferenceClient

        client = InferenceClient(api_key=token, timeout=600)
    current = "\n".join(f"<<<FILE {name}>>>\n{body}<<<END>>>" for name, body in files.items())
    messages = [
        {"role": "system", "content": REVISE_SYSTEM},
        {"role": "user", "content": f"Current files:\n{current}\n\nChange requested:\n{instruction.strip()[:3000]}"},
    ]
    last_err: Exception | None = None
    for model in CODE_MODELS:
        try:
            text = _complete(client, model, messages)
        except Exception as err:  # noqa: BLE001
            if _model_unavailable(err):
                last_err = err
                continue
            raise GenerationError(f"{model} failed: {_describe(err, token)}") from err
        new = parse_files(text)
        if "index.html" not in new:
            last_err = GenerationError(f"{model} didn't return the page.")
            continue
        for name, body in files.items():  # a file the model left out is unchanged, not deleted
            new.setdefault(name, body)
        title = re.search(r"<title>(.*?)</title>", new["index.html"], re.I | re.S)
        notes = finish(new, title.group(1).strip() if title else "Website")
        return Generated(files=new, model=model, notes=notes)
    raise GenerationError(str(last_err) if last_err else "No model produced a revision.", 503) from last_err
