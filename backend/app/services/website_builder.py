"""Website Builder: turn a brief into a landing page, one ZeroGPU-sized unit at a time.

The model runs on a ZeroGPU Space (resources/website-builder-space), where every call has a
hard time cap. A whole page is far over it, so this module breaks the job into units that
each fit inside ONE call, and the Space only ever runs one completion per call:

  1. plan     — one call: site name, colour, and an ordered list of sections.
  2. section  — one call per section. A section's list is capped (four features, five FAQs…)
                and anything longer is split into continuation sections HERE, before any call,
                so no single section asks for more text than one call can write.
  3. revise   — one call: rewrite one section from an instruction.

If a section comes back cut off anyway (the Space reports finish_reason "length"/"time"), it
is retried once as a smaller unit — fewer items, shorter copy — rather than shipped broken.

Everything that isn't the model lives here and is testable without a GPU: prompts, plan
parsing, the splitting, HTML cleanup and assembling the final document.
"""
from __future__ import annotations

import html
import json
import logging
import re
import uuid
from dataclasses import dataclass

from . import website_layouts as layouts

log = logging.getLogger(__name__)


class WebsiteBuilderError(RuntimeError):
    """Written to be shown to a user."""


# --- Section kinds -------------------------------------------------------------------------
#
# `tokens` is the output budget for one call of that kind; `max_items` is how many list items
# one call is allowed to write. Both are sized so the call finishes well inside a 60 s slot at
# a conservative decode rate (the Space clamps to its own cap regardless).

@dataclass(frozen=True)
class Kind:
    tokens: int
    max_items: int  # 0: the kind has no list
    describe: str


KINDS: dict[str, Kind] = {
    "navbar": Kind(450, 0, "a top navigation bar: brand name on the left, 3-5 anchor links, one CTA button"),
    # 850 rather than 700: the form, product and event variants carry more markup than a plain hero.
    "hero": Kind(850, 0, "a hero: bold headline, one-sentence subheadline, primary and secondary CTA buttons"),
    "features": Kind(900, 4, "a features grid: short intro, then one card per item with an inline SVG icon, title and one sentence"),
    "services": Kind(900, 4, "a services list: one card per service with a title, 1-2 sentences and a small 'Learn more' link"),
    "about": Kind(650, 0, "an about section: two short paragraphs and 3 key figures"),
    "stats": Kind(500, 4, "a row of big numbers with short labels"),
    "testimonials": Kind(850, 3, "testimonials: one card per quote with name, role and initials avatar"),
    "pricing": Kind(1100, 3, "pricing: one card per plan with name, price, 4 bullet features and a button; highlight the middle plan"),
    "faq": Kind(900, 5, "an FAQ: question and answer pairs using <details>/<summary>"),
    "cta": Kind(450, 0, "a call-to-action band: one line of copy and one large button"),
    "contact": Kind(750, 0, "a contact section: short copy and a form with name, email, message and submit button (no action URL)"),
    "footer": Kind(500, 0, "a footer: brand name, 3 short link columns, copyright line"),
    "logos": Kind(450, 6, "a 'trusted by' strip: a short label and one muted text wordmark per company name"),
    "steps": Kind(750, 4, "a how-it-works section: numbered steps in a row, each with a number badge, title and one sentence"),
    "gallery": Kind(700, 6, "a gallery grid: one tinted image placeholder per item with a short caption"),
    "team": Kind(800, 4, "a team grid: one card per person with initials avatar, name, role and one line"),
    "comparison": Kind(1000, 6, "a comparison table: one row per item, columns for this business and two "
                                "alternatives, check/cross icons and short notes"),
    "menu": Kind(900, 6, "a menu: one row per dish or drink with name, one-line description and price, "
                         "grouped under small headings"),
}

# What one call of the Space can promise at its default settings:
# (MAX_CALL_SECONDS 60 - OVERHEAD 12 - SAFETY 4) * TOKENS_PER_SECOND 25. No unit asks for more.
ONE_CALL_TOKENS = 1100

COLORS = ["indigo", "emerald", "rose", "sky", "amber", "violet", "teal", "orange", "slate", "cyan", "fuchsia", "lime"]
DEFAULT_SECTIONS = ["navbar", "hero", "features", "testimonials", "faq", "cta", "footer"]
MAX_SECTIONS = 12
# Retry budget for a section that came back cut off.
COMPACT_FACTOR = 0.6


# --- Plan ----------------------------------------------------------------------------------

PLAN_SYSTEM = (
    "You plan single-page marketing websites. Reply with ONE JSON object and nothing else. "
    "No markdown fences, no commentary."
)


def plan_prompt(brief: dict, voice: str = "", skeleton: list[dict] | None = None) -> tuple[str, str, int]:
    """The plan call. With a layout's skeleton the sections are fixed and the model only writes
    their content; without one (the custom layout) it proposes the sections too."""
    kinds = ", ".join(KINDS)
    lines = [
        f"Business: {brief.get('businessName') or 'unnamed'}",
        f"What it does: {brief.get('description', '')}",
        f"Audience: {brief.get('audience') or 'not specified'}",
        f"Page goal / main call to action: {brief.get('goal') or 'get in touch'}",
        f"Style: {brief.get('style') or 'clean, modern'}",
    ]
    if voice.strip():
        lines.append("Brand voice to write in:\n" + voice.strip()[:2000])
    user = (
        "\n".join(lines)
        + "\n\nReturn JSON with this shape:\n"
        '{"siteName": str, "tagline": str, "color": one of ' + json.dumps(COLORS) + ', '
        '"tone": str (3-6 words), "sections": [{"kind": one of [' + kinds + '], '
        '"heading": str, "notes": str (what this section must say, 1-2 sentences), '
        '"items": [str] (only for list sections: the item titles)}]}\n'
        + (
            "Use EXACTLY these sections, in this order, one entry each: "
            + ", ".join(s["kind"] for s in skeleton) + ". "
            if skeleton else
            "Use 5 to 9 sections. Start with navbar and hero, end with footer. "
            "Put testimonials, logos or stats just before pricing, contact or the final call to action. "
        )
        + "Give list sections their real item titles."
    )
    return PLAN_SYSTEM, user, 700


def _extract_json(text: str) -> dict | None:
    text = re.sub(r"```(?:json)?", "", text or "")
    start = text.find("{")
    if start < 0:
        return None
    depth = 0
    in_str = False
    esc = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                try:
                    obj = json.loads(text[start:i + 1])
                except json.JSONDecodeError:
                    return None
                return obj if isinstance(obj, dict) else None
    return None


def _clean_text(value, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def normalize_plan(raw: dict | None, brief: dict, skeleton: list[dict] | None = None, layout_id: str = "") -> dict:
    """Make whatever the model returned into a plan every later step can trust.

    A missing or unparseable plan is not an error: the brief alone is enough to build the
    default page, which is better than refusing after a GPU call has already been spent.

    With a layout skeleton, the skeleton decides which sections exist and in what order; the
    model's sections only supply their content, matched by kind. A model that drops or adds
    sections therefore can't change the layout the user picked.
    """
    raw = raw if isinstance(raw, dict) else {}
    name = _clean_text(raw.get("siteName") or brief.get("businessName") or "Your business", 60)
    color = str(raw.get("color") or "").strip().lower()
    if color not in COLORS:
        color = "indigo"
    sections: list[dict] = []
    for s in raw.get("sections") or []:
        if not isinstance(s, dict):
            continue
        kind = str(s.get("kind") or "").strip().lower()
        if kind not in KINDS:
            continue
        items = [_clean_text(i, 80) for i in (s.get("items") or []) if _clean_text(i, 80)] if KINDS[kind].max_items else []
        if s.get("continued") and sections and sections[-1]["kind"] == kind:
            # A part of a list this module split earlier, coming back after the user edited the
            # outline: fold it into its head so the split below starts from the whole list.
            sections[-1]["items"].extend(items)
            continue
        variant = str(s.get("variant") or "").strip().lower()
        sections.append({
            "kind": kind,
            "variant": variant if variant in layouts.VARIANTS.get(kind, {}) else "",
            "heading": _clean_text(s.get("heading"), 100),
            "notes": _clean_text(s.get("notes"), 400),
            "items": items[:16],
            "id": _clean_text(s.get("id"), 40),
        })
    if skeleton:
        pool = list(sections)
        fitted = []
        for slot in skeleton:
            match = next((x for x in pool if x["kind"] == slot["kind"]), None)
            if match:
                pool.remove(match)
            base = match or {"kind": slot["kind"], "heading": "", "notes": "", "items": [], "id": ""}
            fitted.append({**base, "variant": slot.get("variant") or base.get("variant", "")})
        sections = fitted
    if len(sections) < 3:
        sections = [{"kind": k, "variant": "", "heading": "", "notes": "", "items": [], "id": ""}
                    for k in DEFAULT_SECTIONS]
    plan = {
        "siteName": name,
        "tagline": _clean_text(raw.get("tagline"), 140),
        "color": color,
        "tone": _clean_text(raw.get("tone") or brief.get("style") or "friendly, clear", 60),
        "brief": {k: _clean_text(brief.get(k), 600) for k in ("businessName", "description", "audience", "goal", "style")},
        "sections": sections,
        "layoutId": _clean_text(layout_id or raw.get("layoutId") or layouts.CUSTOM_ID, 40),
    }
    plan = split_sections(plan)
    # Checked on the whole sections, before the split: parts of one list are one section to a reader.
    plan["warnings"] = layouts.check_layout([s for s in plan["sections"] if not s.get("continued")])
    return plan


def split_sections(plan: dict) -> dict:
    """Give every section an id, and split any list too long for one call into parts.

    This is the step that makes "one section = one ZeroGPU call" true: a features section
    with nine items becomes three of three-or-four, each written in its own call. The parts
    after the first are marked `continued` so their prompt drops the intro copy and reads as
    one block on the page.
    """
    out: list[dict] = []
    for s in plan["sections"]:
        kind = KINDS[s["kind"]]
        items = s.get("items") or []
        if kind.max_items and len(items) > kind.max_items:
            chunks = [items[i:i + kind.max_items] for i in range(0, len(items), kind.max_items)]
            for n, chunk in enumerate(chunks):
                # Each part is its own call, so each needs its own id.
                part_id = f"{s['id']}-{n + 1}" if s.get("id") else ""
                out.append({**s, "id": part_id, "items": chunk, "part": n + 1, "parts": len(chunks),
                            "continued": n > 0})
        else:
            out.append({**s, "part": 1, "parts": 1, "continued": False})
    out = out[:MAX_SECTIONS]
    for s in out:
        s["id"] = s.get("id") or f"s-{uuid.uuid4().hex[:8]}"
    return {**plan, "sections": out}


# --- Sections ------------------------------------------------------------------------------

SECTION_SYSTEM = (
    "You are a senior front-end developer writing production landing-page sections with Tailwind CSS v4 "
    "utility classes. Output ONLY the HTML for the one element asked for: no <html>, <head>, <body>, "
    "<script> or <style> tags, no markdown fences, no explanation. Use semantic HTML, responsive classes "
    "(sm:, md:, lg:), accessible contrast, and real, specific copy — never lorem ipsum. Images: use inline "
    "SVG or a tinted <div> placeholder, never external image URLs."
)


def _root_tag(kind: str) -> str:
    return {"navbar": "header", "footer": "footer"}.get(kind, "section")


def section_prompt(plan: dict, section: dict, compact: bool = False) -> tuple[str, str, int]:
    kind = KINDS[section["kind"]]
    tag = _root_tag(section["kind"])
    color = plan["color"]
    others = [s["kind"] for s in plan["sections"]]
    b = plan.get("brief", {})
    lines = [
        f"Site: {plan['siteName']} — {plan.get('tagline', '')}",
        f"About the business: {b.get('description', '')}",
        f"Audience: {b.get('audience') or 'general'}. Main call to action: {b.get('goal') or 'get in touch'}.",
        f"Tone: {plan.get('tone', '')}. Visual style: {b.get('style') or 'clean, modern'}.",
        f"Brand colour: Tailwind '{color}' (use {color}-600 for primary buttons, {color}-50/100 for tints); "
        "neutrals from 'slate'.",
        f"The page's sections, in order: {', '.join(others)}.",
        "",
        f"Write {layouts.variant_description(section['kind'], section.get('variant', '')) or kind.describe}.",
    ]
    # What the UX research says about this kind of section (website_layouts.RULES).
    lines += [f"- {g}" for g in layouts.guidance_for(section["kind"])]
    if section.get("heading"):
        lines.append(f"Heading: {section['heading']}")
    if section.get("notes"):
        lines.append(f"It must say: {section['notes']}")
    items = section.get("items") or []
    if items:
        lines.append("Items, exactly these and in this order: " + "; ".join(items))
    if section.get("continued"):
        lines.append("This continues the previous section's list: no heading or intro, only the items, "
                     "with the same card style and spacing.")
    if section["kind"] == "navbar":
        anchors = [s["kind"] for s in plan["sections"] if s["kind"] not in ("navbar", "hero", "footer")][:5]
        lines.append("Link to these anchors: " + ", ".join(f"#{a}" for a in anchors))
    if compact:
        lines.append("Keep it SHORT: minimal markup, at most 2 sentences of copy in total per item, "
                     "no decorative extras.")
    lines.append(f'Return exactly one <{tag} id="{section["kind"]}"> element, with all its tags closed.')
    budget = kind.tokens if not compact else int(kind.tokens * COMPACT_FACTOR)
    return SECTION_SYSTEM, "\n".join(lines), budget


def revise_prompt(plan: dict, section: dict, current_html: str, instruction: str) -> tuple[str, str, int]:
    kind = KINDS.get(section.get("kind", ""), KINDS["features"])
    tag = _root_tag(section.get("kind", ""))
    user = (
        f"Site: {plan['siteName']}. Brand colour: Tailwind '{plan['color']}'. Tone: {plan.get('tone', '')}.\n\n"
        f"Here is one section of the page:\n{current_html[:9000]}\n\n"
        f"Change it as follows: {instruction.strip()[:600]}\n\n"
        f"Return the complete updated <{tag}> element only, keeping everything the instruction does not mention."
    )
    # A rewrite reproduces the whole section, so it gets the section's own budget plus room for
    # the change — but never more than one call's worth.
    return SECTION_SYSTEM, user, min(ONE_CALL_TOKENS, int(kind.tokens * 1.2))


_FENCE = re.compile(r"```(?:html)?\s*(.*?)(?:```|$)", re.S | re.I)
_SCRIPTISH = re.compile(r"<(script|style|iframe|object|embed|link|meta|base)\b[^>]*>.*?</\1\s*>|<(script|iframe|object|embed|link|meta|base)\b[^>]*/?>",
                        re.S | re.I)
_ON_ATTR = re.compile(r"""\s+on[a-z]+\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)""", re.I)
_JS_URL = re.compile(r"""(href|src|action|formaction)\s*=\s*(["'])\s*javascript:[^"']*\2""", re.I)
_DOC_TAGS = re.compile(r"</?(html|head|body)\b[^>]*>|<!doctype[^>]*>", re.I)
_OPEN_ROOT = re.compile(r"<(section|header|footer|nav|div)\b", re.I)


def clean_section_html(text: str, kind: str) -> tuple[str, bool]:
    """The model's reply, reduced to one safe element. Returns (html, looks_complete).

    The page is rendered in the editor's canvas and exported as a file people will host, so
    anything executable is stripped rather than trusted: scripts, event-handler attributes
    and javascript: URLs. Completeness is judged by whether the root element is closed — the
    signal that the call ran out of slot before finishing.
    """
    text = text or ""
    fenced = _FENCE.search(text)
    if fenced and "<" in fenced.group(1):
        text = fenced.group(1)
    text = _DOC_TAGS.sub("", text)
    m = _OPEN_ROOT.search(text)
    if not m:
        return "", False
    text = text[m.start():]
    root = m.group(1).lower()
    close = text.lower().rfind(f"</{root}>")
    complete = close >= 0
    if complete:
        text = text[:close + len(root) + 3]
    text = _SCRIPTISH.sub("", text)
    text = _ON_ATTR.sub("", text)
    text = _JS_URL.sub(r'\1="#"', text)
    # A rewrite hands back the section it was given, marker included; tag_section adds it again.
    text = re.sub(r'\s+data-section-id\s*=\s*("[^"]*"|\'[^\']*\')', "", text)
    return text.strip(), complete


def tag_section(html_text: str, section_id: str) -> str:
    """Mark the section's root so the editor can find which section a selection belongs to."""
    return re.sub(r"^<([a-zA-Z]+)", lambda m: f'<{m.group(1)} data-section-id="{section_id}"', html_text, count=1)


def placeholder_section(section: dict, reason: str) -> str:
    """What goes on the page when a section could not be written, so the rest still builds."""
    heading = html.escape(section.get("heading") or section["kind"].title())
    return (
        f'<section id="{section["kind"]}" class="py-16 px-6 bg-slate-50 text-center">'
        f'<h2 class="text-2xl font-bold text-slate-800">{heading}</h2>'
        f'<p class="mt-2 text-slate-500">This section is waiting to be written ({html.escape(reason)}). '
        f"Select it and use “Rewrite with AI”, or edit it by hand.</p></section>"
    )


# --- Assembly ------------------------------------------------------------------------------

# Tailwind's in-browser build: fine for a page someone opens or hosts as-is. A production
# build would compile the CSS once instead; the editor bundles the same build locally.
TAILWIND_CDN = "https://cdn.jsdelivr.net/npm/@tailwindcss/browser@4"


def assemble_document(title: str, body_html: str, css: str = "", description: str = "") -> str:
    """A complete, standalone index.html from the editor's body and any CSS it added."""
    body_html = _DOC_TAGS.sub("", body_html or "")
    body_html = _SCRIPTISH.sub("", body_html)
    body_html = _ON_ATTR.sub("", body_html)
    body_html = _JS_URL.sub(r'\1="#"', body_html)
    # The editor's bookkeeping, not part of the page.
    body_html = re.sub(r'\s+data-section-id\s*=\s*("[^"]*"|\'[^\']*\')', "", body_html)
    css = (css or "").replace("</style", "<\\/style")
    return (
        "<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n"
        "<meta charset=\"utf-8\">\n"
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
        f"<title>{html.escape(title or 'Website')}</title>\n"
        f"<meta name=\"description\" content=\"{html.escape(description or '')}\">\n"
        f"<script src=\"{TAILWIND_CDN}\"></script>\n"
        "<style>html{scroll-behavior:smooth}" + css + "</style>\n"
        "</head>\n<body class=\"antialiased text-slate-800 bg-white\">\n"
        + body_html.strip()
        + "\n</body>\n</html>\n"
    )


# --- Calling the Space ---------------------------------------------------------------------

_clients: dict[tuple[str, str], object] = {}


def _client(space_id: str, hf_token: str):
    from gradio_client import Client

    key = (space_id, hf_token or "")
    client = _clients.get(key)
    if client is None:
        try:
            client = Client(space_id, token=hf_token or None, verbose=False)
        except Exception as exc:  # noqa: BLE001 - bad id, private Space, Space asleep/building
            raise WebsiteBuilderError(
                f"Couldn't reach the Website Builder Space '{space_id}'. Check the id in Settings → Writer "
                f"Spaces and that the Space is running. ({exc})"
            ) from exc
        _clients[key] = client
    return client


def complete(space_id: str, hf_token: str, system: str, user: str, max_new_tokens: int) -> dict:
    """One ZeroGPU call. Returns the Space's {text, finish_reason, new_tokens, seconds}."""
    client = _client(space_id, hf_token)
    try:
        raw = client.predict(system, user, max_new_tokens, api_name="/complete")
    except Exception as exc:  # noqa: BLE001 - queue/network failure
        _clients.pop((space_id, hf_token or ""), None)
        raise WebsiteBuilderError(f"The Website Builder Space call failed: {exc}") from exc
    try:
        result = json.loads(raw) if isinstance(raw, str) else dict(raw)
    except (ValueError, TypeError) as exc:
        raise WebsiteBuilderError("The Website Builder Space returned something unreadable.") from exc
    if result.get("error"):
        msg = str(result["error"])
        if "quota" in msg.lower():
            msg = ("Your Hugging Face ZeroGPU quota is used up for now. It refills over 24 hours; "
                   f"a PRO account gets more. ({msg})")
        raise WebsiteBuilderError(msg)
    return result


def make_plan(space_id: str, hf_token: str, brief: dict, voice: str = "", layout_id: str = "") -> dict:
    skel = layouts.skeleton(layout_id)
    system, user, tokens = plan_prompt(brief, voice, skel)
    res = complete(space_id, hf_token, system, user, tokens)
    raw = _extract_json(res.get("text", ""))
    if raw is None:
        log.warning("[website-builder] plan was not JSON (%s); using the default outline", res.get("finish_reason"))
    return normalize_plan(raw, brief, skel, layout_id if skel else layouts.CUSTOM_ID)


def find_section(plan: dict, section_id: str) -> dict:
    for s in plan.get("sections") or []:
        if s.get("id") == section_id:
            if s.get("kind") not in KINDS:
                raise WebsiteBuilderError(f"Unknown section kind '{s.get('kind')}'.")
            return s
    raise WebsiteBuilderError("That section isn't in the plan any more.")


def write_section(space_id: str, hf_token: str, plan: dict, section_id: str) -> dict:
    """One section, in one call — or two, if the first ran out of slot.

    The retry is the smaller unit: a compact prompt with a lower budget. If even that comes
    back unfinished, a placeholder goes on the page instead of a half-closed element, so the
    page still assembles and the user can rewrite that one section.
    """
    section = find_section(plan, section_id)
    calls = 0
    seconds = 0.0
    for compact in (False, True):
        system, user, tokens = section_prompt(plan, section, compact=compact)
        res = complete(space_id, hf_token, system, user, tokens)
        calls += 1
        seconds += float(res.get("seconds") or 0)
        body, complete_ = clean_section_html(res.get("text", ""), section["kind"])
        if body and complete_:
            return {"id": section_id, "html": tag_section(body, section_id), "complete": True,
                    "calls": calls, "seconds": round(seconds, 1)}
        log.info("[website-builder] %s came back unfinished (%s); retrying compact=%s",
                 section["kind"], res.get("finish_reason"), not compact)
    return {"id": section_id, "html": tag_section(placeholder_section(section, "it ran past one GPU call"), section_id),
            "complete": False, "calls": calls, "seconds": round(seconds, 1)}


def revise_section(space_id: str, hf_token: str, plan: dict, section_id: str, current_html: str,
                   instruction: str) -> dict:
    section = find_section(plan, section_id)
    if not instruction.strip():
        raise WebsiteBuilderError("Say what to change.")
    system, user, tokens = revise_prompt(plan, section, current_html, instruction)
    res = complete(space_id, hf_token, system, user, tokens)
    body, complete_ = clean_section_html(res.get("text", ""), section["kind"])
    if not body or not complete_:
        raise WebsiteBuilderError("The rewrite didn't finish inside one GPU call. Try a smaller change, "
                                  "or split the section.")
    return {"id": section_id, "html": tag_section(body, section_id), "complete": True, "calls": 1,
            "seconds": float(res.get("seconds") or 0)}
