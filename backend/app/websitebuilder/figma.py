"""Read a Figma design through the REST API.

Needs a Figma personal access token (Figma → Settings → Security → Personal access
tokens, with read access to file content). A share link alone isn't enough: Figma serves
file data only to an authenticated account that can open the file.

From the link it reads:
  * the frame(s) to build. The node in the link if there is one; otherwise up to three
    top-level frames of the first page, since a desktop frame plus a mobile frame tells
    the model how the layout should respond.
  * a compact layout spec: each layer's size, position, auto-layout, fills, borders,
    radius, shadows, and every text layer with its font and color.
  * a PNG render of each frame, which the model sees.
  * the image fills, and small vector icons as SVG, so the site uses the real artwork.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import parse_qs, unquote, urlparse

import requests

API = "https://api.figma.com/v1"
TIMEOUT = 60
MAX_FRAMES = 3
MAX_SPEC_NODES = 900
MAX_IMAGE_FILLS = 25
MAX_ICONS = 30
MAX_ASSET_BYTES = 8 * 1024 * 1024
ICON_MAX_SIZE = 96
_VECTORISH = {"VECTOR", "BOOLEAN_OPERATION", "STAR", "LINE", "ELLIPSE", "REGULAR_POLYGON"}


class FigmaError(RuntimeError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


@dataclass
class FigmaLink:
    file_key: str
    node_id: str  # "12:34" or ""


@dataclass
class FigmaDesign:
    title: str
    spec: str
    frames: list[tuple[str, bytes]] = field(default_factory=list)  # (frame name, png)
    assets: dict[str, bytes] = field(default_factory=dict)  # "assets/images/img-1.png" -> bytes
    notes: list[str] = field(default_factory=list)


def parse_link(url: str) -> FigmaLink:
    p = urlparse(url.strip())
    host = (p.hostname or "").lower()
    if not (host == "figma.com" or host.endswith(".figma.com")):
        raise FigmaError("That isn't a Figma link. Copy it from Share → Copy link in Figma.")
    parts = [x for x in p.path.split("/") if x]
    if not parts or parts[0] not in ("file", "design", "proto"):
        if parts and parts[0] in ("board", "slides", "make", "deck"):
            raise FigmaError(f"Figma {parts[0]} files can't be read this way. Share a Figma Design file link.")
        raise FigmaError("Couldn't find a file in that Figma link. It should look like figma.com/design/<key>/<name>.")
    if len(parts) < 2:
        raise FigmaError("That Figma link has no file key.")
    key = parts[1]
    if len(parts) >= 4 and parts[2] == "branch":
        key = parts[3]
    node = unquote(parse_qs(p.query).get("node-id", [""])[0]).replace("-", ":")
    if node and not re.fullmatch(r"[\w:;]+", node):
        node = ""
    return FigmaLink(key, node)


def _api(path: str, token: str, params: dict | None = None) -> dict:
    try:
        r = requests.get(f"{API}{path}", headers={"X-Figma-Token": token}, params=params, timeout=TIMEOUT)
    except requests.RequestException as err:
        raise FigmaError(f"Couldn't reach Figma: {err}", 502) from err
    if r.status_code == 403:
        raise FigmaError("Figma refused the token. Check the personal access token in Settings, and that it can read file content.", 400)
    if r.status_code == 404:
        raise FigmaError("Figma couldn't find that file. Make sure the account that owns the token can open it.", 404)
    if r.status_code == 429:
        raise FigmaError("Figma is rate-limiting this token. Wait a minute and try again.", 429)
    if r.status_code >= 400:
        raise FigmaError(f"Figma answered HTTP {r.status_code}: {r.text[:200]}", 502)
    data = r.json()
    if data.get("err"):
        raise FigmaError(f"Figma: {data['err']}", 502)
    return data


def _download(url: str) -> tuple[bytes, str]:
    r = requests.get(url, timeout=TIMEOUT, stream=True)
    r.raise_for_status()
    data = r.raw.read(MAX_ASSET_BYTES + 1, decode_content=True)
    if len(data) > MAX_ASSET_BYTES:
        raise ValueError("asset too large")
    return data, r.headers.get("Content-Type", "")


# --------------------------------------------------------------------------- spec


def _hex(c: dict, opacity: float = 1.0) -> str:
    r, g, b = (round(c.get(k, 0) * 255) for k in "rgb")
    a = c.get("a", 1) * opacity
    base = f"#{r:02X}{g:02X}{b:02X}"
    return base if a >= 0.995 else f"{base} @{a:.2f}"


def _paint(p: dict, image_paths: dict[str, str]) -> str:
    if p.get("visible") is False:
        return ""
    t = p.get("type", "")
    op = p.get("opacity", 1)
    if t == "SOLID":
        return _hex(p.get("color", {}), op)
    if t.startswith("GRADIENT"):
        stops = ", ".join(f"{_hex(s['color'])} {round(s.get('position', 0) * 100)}%" for s in p.get("gradientStops", []))
        return f"{t.replace('GRADIENT_', '').lower()}-gradient({stops})"
    if t == "IMAGE":
        ref = p.get("imageRef", "")
        return f"image {image_paths.get(ref, '(image)')} ({p.get('scaleMode', 'FILL').lower()})"
    return t.lower()


class _SpecWriter:
    def __init__(self, image_paths: dict[str, str], icon_paths: dict[str, str]):
        self.lines: list[str] = []
        self.count = 0
        self.truncated = False
        self.image_paths = image_paths
        self.icon_paths = icon_paths

    def walk(self, node: dict, origin: tuple[float, float], depth: int) -> None:
        if node.get("visible") is False:
            return
        if self.count >= MAX_SPEC_NODES:
            self.truncated = True
            return
        self.count += 1
        box = node.get("absoluteBoundingBox") or {}
        x = round(box.get("x", 0) - origin[0])
        y = round(box.get("y", 0) - origin[1])
        w, h = round(box.get("width", 0)), round(box.get("height", 0))
        t = node.get("type", "")
        name = node.get("name", "")
        bits = [f'{t} "{name[:60]}" {w}x{h} @{x},{y}']

        if node.get("id") in self.icon_paths:
            bits.append(f"icon -> {self.icon_paths[node['id']]}")
        if node.get("layoutMode") in ("HORIZONTAL", "VERTICAL"):
            pad = [node.get(k, 0) for k in ("paddingTop", "paddingRight", "paddingBottom", "paddingLeft")]
            al = f"auto-layout {node['layoutMode'].lower()} gap {node.get('itemSpacing', 0)} pad {'/'.join(str(round(v)) for v in pad)}"
            if node.get("primaryAxisAlignItems"):
                al += f" main {node['primaryAxisAlignItems'].lower()}"
            if node.get("counterAxisAlignItems"):
                al += f" cross {node['counterAxisAlignItems'].lower()}"
            if node.get("layoutWrap") == "WRAP":
                al += " wrap"
            bits.append(al)
        if node.get("layoutSizingHorizontal") or node.get("layoutSizingVertical"):
            bits.append(f"sizing {str(node.get('layoutSizingHorizontal', '')).lower()}/{str(node.get('layoutSizingVertical', '')).lower()}")
        fills = [s for s in (_paint(p, self.image_paths) for p in node.get("fills", []) or []) if s]
        if fills and t != "TEXT":
            bits.append("fill " + ", ".join(fills))
        strokes = [s for s in (_paint(p, self.image_paths) for p in node.get("strokes", []) or []) if s]
        if strokes and node.get("strokeWeight"):
            bits.append(f"border {node['strokeWeight']}px {strokes[0]}")
        if node.get("cornerRadius"):
            bits.append(f"radius {round(node['cornerRadius'])}")
        elif node.get("rectangleCornerRadii"):
            bits.append("radius " + "/".join(str(round(r)) for r in node["rectangleCornerRadii"]))
        for e in node.get("effects", []) or []:
            if e.get("visible") is False:
                continue
            if e.get("type") in ("DROP_SHADOW", "INNER_SHADOW"):
                off = e.get("offset", {})
                inset = "inset " if e["type"] == "INNER_SHADOW" else ""
                bits.append(f"shadow {inset}{round(off.get('x', 0))} {round(off.get('y', 0))} {round(e.get('radius', 0))} {_hex(e.get('color', {}))}")
            elif e.get("type") in ("LAYER_BLUR", "BACKGROUND_BLUR"):
                bits.append(f"{e['type'].lower().replace('_', '-')} {round(e.get('radius', 0))}")
        if node.get("opacity", 1) < 0.995:
            bits.append(f"opacity {node['opacity']:.2f}")

        if t == "TEXT":
            st = node.get("style", {})
            color = next((s for s in (_paint(p, self.image_paths) for p in node.get("fills", []) or []) if s), "")
            lh = st.get("lineHeightPx")
            font = f"{st.get('fontFamily', '')} {st.get('fontWeight', '')} {round(st.get('fontSize', 0))}px"
            if lh:
                font += f"/{round(lh)}"
            if st.get("letterSpacing"):
                font += f" ls {round(st['letterSpacing'], 2)}"
            if st.get("textCase") and st["textCase"] != "ORIGINAL":
                font += f" {st['textCase'].lower()}"
            bits.append(f"{font} {color} {str(st.get('textAlignHorizontal', '')).lower()}".strip())
            text = " ".join((node.get("characters") or "").split())
            bits.append(f'text: "{text[:400]}"')

        self.lines.append("  " * depth + "- " + " | ".join(bits))
        # An icon is fully described by its SVG; its paths are noise.
        if node.get("id") in self.icon_paths:
            return
        for child in node.get("children", []) or []:
            self.walk(child, origin, depth + 1)


# --------------------------------------------------------------------------- assets


def _collect(node: dict, image_refs: list[str], icons: list[tuple[str, str]]) -> None:
    if node.get("visible") is False:
        return
    for p in node.get("fills", []) or []:
        if p.get("type") == "IMAGE" and p.get("imageRef") and p["imageRef"] not in image_refs:
            image_refs.append(p["imageRef"])
    box = node.get("absoluteBoundingBox") or {}
    small = 0 < box.get("width", 0) <= ICON_MAX_SIZE and 0 < box.get("height", 0) <= ICON_MAX_SIZE
    kids = node.get("children", []) or []
    all_vector = bool(kids) and all(k.get("type") in _VECTORISH | {"GROUP"} for k in kids)
    is_icon = small and (
        node.get("type") in ("VECTOR", "BOOLEAN_OPERATION")
        or (node.get("type") in ("GROUP", "FRAME", "INSTANCE", "COMPONENT") and all_vector)
        or "icon" in node.get("name", "").lower() and node.get("type") in ("INSTANCE", "COMPONENT", "FRAME", "GROUP")
    )
    if is_icon:
        icons.append((node["id"], node.get("name", "icon")))
        return
    for child in kids:
        _collect(child, image_refs, icons)


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "icon"


def _ext(content_type: str, data: bytes) -> str:
    if data[:8] == b"\x89PNG\r\n\x1a\n" or "png" in content_type:
        return ".png"
    if data[:3] == b"\xff\xd8\xff" or "jpeg" in content_type:
        return ".jpg"
    if data[:4] == b"GIF8":
        return ".gif"
    if data[8:12] == b"WEBP":
        return ".webp"
    return ".png"


# --------------------------------------------------------------------------- entry


def _pick_frames(file_key: str, token: str, link: FigmaLink) -> tuple[str, list[str]]:
    if link.node_id:
        meta = _api(f"/files/{file_key}/nodes", token, {"ids": link.node_id, "depth": 1})
        node = (meta.get("nodes") or {}).get(link.node_id) or {}
        doc = node.get("document")
        if not doc:
            raise FigmaError("The node in that link wasn't found. Copy the link again with the frame selected.", 404)
        title = meta.get("name", "")
        # A page or section in the link: build its top-level frames.
        if doc.get("type") in ("CANVAS", "SECTION"):
            frames = [c["id"] for c in doc.get("children", []) if c.get("type") in ("FRAME", "COMPONENT", "INSTANCE")]
            return title, frames[:MAX_FRAMES]
        return title, [link.node_id]
    meta = _api(f"/files/{file_key}", token, {"depth": 2})
    pages = (meta.get("document") or {}).get("children", [])
    frames = []
    for page in pages:
        frames = [c for c in page.get("children", []) if c.get("type") in ("FRAME", "COMPONENT", "SECTION")]
        if frames:
            break
    if not frames:
        raise FigmaError("That Figma file has no frames on its pages.", 404)
    return meta.get("name", ""), [f["id"] for f in frames[:MAX_FRAMES]]


def read_design(url: str, token: str) -> FigmaDesign:
    token = (token or "").strip()
    if not token:
        raise FigmaError("Add a Figma personal access token in Settings to read Figma links.")
    link = parse_link(url)
    title, frame_ids = _pick_frames(link.file_key, token, link)
    if not frame_ids:
        raise FigmaError("Nothing to build: the link points at an empty page.", 404)

    nodes = _api(f"/files/{link.file_key}/nodes", token, {"ids": ",".join(frame_ids), "geometry": "omit"})
    docs = [((nodes.get("nodes") or {}).get(i) or {}).get("document") for i in frame_ids]
    docs = [d for d in docs if d]
    design = FigmaDesign(title=title or nodes.get("name", "") or "Figma design", spec="")

    # Assets first, so the spec can name the files they were saved as.
    image_refs: list[str] = []
    icons: list[tuple[str, str]] = []
    for d in docs:
        for child in d.get("children", []) or []:
            _collect(child, image_refs, icons)

    image_paths: dict[str, str] = {}
    if image_refs:
        try:
            fills = (_api(f"/files/{link.file_key}/images", token).get("meta") or {}).get("images") or {}
        except FigmaError as err:
            fills = {}
            design.notes.append(f"Image fills couldn't be listed: {err}")
        for n, ref in enumerate(image_refs[:MAX_IMAGE_FILLS], 1):
            src = fills.get(ref)
            if not src:
                continue
            try:
                data, ctype = _download(src)
            except Exception:  # noqa: BLE001
                continue
            path = f"assets/images/image-{n}{_ext(ctype, data)}"
            design.assets[path] = data
            image_paths[ref] = path
        if len(image_refs) > MAX_IMAGE_FILLS:
            design.notes.append(f"Only the first {MAX_IMAGE_FILLS} of {len(image_refs)} images were downloaded.")

    icon_paths: dict[str, str] = {}
    if icons:
        icons = icons[:MAX_ICONS]
        try:
            svgs = _api(f"/images/{link.file_key}", token, {"ids": ",".join(i for i, _ in icons), "format": "svg"}).get("images") or {}
        except FigmaError:
            svgs = {}
        used: set[str] = set()
        for node_id, name in icons:
            if not svgs.get(node_id):
                continue
            try:
                data, _ = _download(svgs[node_id])
            except Exception:  # noqa: BLE001
                continue
            slug = _slug(name)
            while slug in used:
                slug += "-x"
            used.add(slug)
            path = f"assets/icons/{slug}.svg"
            design.assets[path] = data
            icon_paths[node_id] = path

    renders = _api(f"/images/{link.file_key}", token, {"ids": ",".join(d["id"] for d in docs), "format": "png", "scale": 1}).get("images") or {}
    for d in docs:
        src = renders.get(d["id"])
        if src:
            try:
                design.frames.append((d.get("name", "Frame"), _download(src)[0]))
            except Exception:  # noqa: BLE001
                design.notes.append(f"The render of “{d.get('name')}” couldn't be downloaded.")

    out = []
    for d in docs:
        box = d.get("absoluteBoundingBox") or {}
        writer = _SpecWriter(image_paths, icon_paths)
        writer.walk(d, (box.get("x", 0), box.get("y", 0)), 0)
        out.append(f"## Frame “{d.get('name')}” ({round(box.get('width', 0))}x{round(box.get('height', 0))})")
        out += writer.lines
        if writer.truncated:
            design.notes.append(f"“{d.get('name')}” is large; the layer spec was cut at {MAX_SPEC_NODES} layers (the render still shows everything).")
    design.spec = "\n".join(out)
    return design
