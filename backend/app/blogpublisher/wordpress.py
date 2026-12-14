"""Talking to the Mr. AI Marketer Publisher plugin on a WordPress site.

Every request is signed with the connection key and the key itself never travels, so it
cannot be read off the wire on a site without HTTPS, and a captured request is no use a few
minutes later. The other half is resources/wordpress-plugin; the string signed in _sign and
the one checked in class-mraim-auth.php have to match byte for byte.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import secrets
import time
import zipfile
from pathlib import Path
from urllib.parse import quote, urljoin, urlsplit

import requests

from . import render
from .errors import PublishError

NAMESPACE = "/mr-ai-marketer/v1"
PLUGIN_SLUG = "mr-ai-marketer-publisher"
MAX_IMAGE_BYTES = 10 * 1024 * 1024
_USER_AGENT = "MrAIMarketer/1.0"


def clean_key(key: str) -> str:
    return "".join(key.split())


def _hmac(key: str, text: str) -> str:
    return hmac.new(clean_key(key).encode(), text.encode(), hashlib.sha256).hexdigest()


def _sign(key: str, route: str, body: bytes) -> dict[str, str]:
    stamp, nonce = str(int(time.time())), secrets.token_hex(16)
    signed = "\n".join(["POST", route, stamp, nonce, hashlib.sha256(body).hexdigest()])
    return {
        "X-Mraim-Timestamp": stamp,
        "X-Mraim-Nonce": nonce,
        "X-Mraim-Signature": _hmac(key, signed),
    }


def call(site: dict, key: str, route: str, payload: dict, *, timeout: int = 60) -> dict:
    """POST to one plugin route.

    Always POST, even to read: page caches answer repeated GETs from memory, and a stale
    "still scheduled" is a wrong answer. `?rest_route=` rather than /wp-json/ because it works
    whatever permalink setting the site uses.
    """
    route = NAMESPACE + route
    body = json.dumps(payload).encode()
    try:
        response = requests.post(
            f"{site['url']}/?rest_route={quote(route)}",
            data=body,
            headers={"Content-Type": "application/json", "User-Agent": _USER_AGENT, **_sign(key, route, body)},
            timeout=timeout,
            # A redirect turns a POST into a GET and drops the body; better to say where it went.
            allow_redirects=False,
        )
    except requests.exceptions.SSLError as err:
        raise PublishError(f"The security certificate of {site['url']} could not be verified: {err}") from err
    except requests.RequestException as err:
        raise PublishError(f"Could not reach {site['url']}: {err}", transient=True) from err

    if 300 <= response.status_code < 400:
        target = urlsplit(urljoin(response.url, response.headers.get("Location", "")))
        raise PublishError(
            f"{site['url']} redirects to {target.scheme}://{target.netloc}{target.path}. "
            "Edit the site and enter that address instead."
        )
    try:
        data = json.loads(response.content.decode("utf-8-sig"))
    except ValueError:
        data = None
    if response.ok and isinstance(data, dict):
        return data

    code = data.get("code", "") if isinstance(data, dict) else ""
    message = data.get("message", "") if isinstance(data, dict) else ""
    if code == "rest_no_route":
        raise PublishError("The site is WordPress, but the Mr. AI Marketer Publisher plugin is not active on it.")
    if code.startswith("mraim_"):
        raise PublishError(message, transient=response.status_code == 503)
    if response.status_code >= 500 or response.status_code == 429:
        raise PublishError(f"{site['url']} answered {response.status_code}. {message}".strip(), transient=True)
    if response.status_code in (401, 403):
        raise PublishError(
            f"{site['url']} blocked the request before it reached the plugin ({response.status_code}). "
            f"A security plugin or firewall may be closing the REST API. {message}".strip()
        )
    raise PublishError(
        f"{site['url']} did not answer like a WordPress site with the plugin active ({response.status_code}). "
        "Check the address and that the plugin is switched on."
    )


def verify(site: dict, key: str) -> dict:
    """Prove both halves: that we hold the key an administrator created on this site, and that
    what answered holds it too, rather than something that says yes to anybody."""
    challenge = secrets.token_hex(16)
    info = call(site, key, "/verify", {"challenge": challenge})
    home = str(info.get("home_url", ""))
    expected = _hmac(key, f"verify\n{challenge}\n{home}")
    if not hmac.compare_digest(expected, str(info.get("proof", ""))):
        raise PublishError("The site answered but could not prove it holds this connection key.")
    if _bare_host(home) != _bare_host(site["url"]):
        raise PublishError(f"That key belongs to {home}, not {site['url']}. Enter the address WordPress uses.")
    return info


def _bare_host(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower()
    return host.removeprefix("www.")


def publish(site: dict, key: str, post: dict, *, when: str | None) -> dict:
    """Send the images, then the post. `when` set means WordPress keeps it until then.

    Everything carries the post's id. If an answer is lost on the way back the retry gets the
    post that was already made instead of a second one.
    """
    uploaded: dict[Path, dict] = {}

    def upload(path: Path, alt: str) -> dict:
        if path not in uploaded:
            data = path.read_bytes()
            if len(data) > MAX_IMAGE_BYTES:
                raise PublishError(f"{path.name} is over 10 MB. Use a smaller image.")
            uploaded[path] = call(
                site,
                key,
                "/media",
                {
                    "ref": f"{post['id']}:{hashlib.sha256(data).hexdigest()[:16]}",
                    "filename": path.name,
                    "alt": alt,
                    "data": base64.b64encode(data).decode(),
                },
                timeout=180,
            )
        return uploaded[path]

    # The cover first: a picture used in both places is uploaded once, and only the cover's
    # description is read from the Media Library. Pictures in the text carry their own.
    cover = render.local_image(post["cover_url"]) if post["cover_url"] else None
    cover_id = upload(cover, post["cover_alt"])["id"] if cover else 0
    html = render.body_html(post["markdown"], post["title"], lambda path, alt: upload(path, alt)["url"])
    return call(
        site,
        key,
        "/posts",
        {
            "ref": post["id"],
            "title": post["title"],
            "slug": post["slug"],
            "content": html,
            "excerpt": post["excerpt"],
            "categories": post["categories"],
            "tags": post["tags"],
            "featured_media": cover_id,
            "publish_at": when or "",
        },
    )


def status(site: dict, key: str, post: dict) -> dict:
    return call(site, key, "/posts/status", {"ref": post["id"]})


def cancel(site: dict, key: str, post: dict) -> dict:
    return call(site, key, "/posts/cancel", {"ref": post["id"]})


# --- The bundled plugin -----------------------------------------------------


def plugin_dir() -> Path:
    """The plugin's source, in a checkout and once packaged.

    Same trap as activepieces_client._resolve_flows_dir: PyInstaller moves __file__ under
    _MEIPASS, so a walk up from here finds nothing in the shipped app.
    """
    import sys

    here = Path(__file__).resolve()
    candidates = [here.parents[3] / "resources" / "wordpress-plugin" / PLUGIN_SLUG]
    if getattr(sys, "frozen", False):
        # <app>/resources/backend/_internal -> <app>/resources/wordpress-plugin
        base = Path(getattr(sys, "_MEIPASS", here.parent))
        candidates.append(base.parent.parent / "wordpress-plugin" / PLUGIN_SLUG)
    for candidate in candidates:
        if (candidate / f"{PLUGIN_SLUG}.php").is_file():
            return candidate
    raise PublishError("The WordPress plugin is missing from this installation. Reinstall the app to restore it.")


def plugin_zip() -> bytes:
    """The zip WordPress's Plugins > Add New > Upload screen takes.

    Built when asked for, so there is one copy of the plugin to maintain, not a source folder
    and a binary that can drift from it.
    """
    root, buffer = plugin_dir(), io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(p for p in root.rglob("*") if p.is_file()):
            # Forward slashes: a Windows-made zip with backslashes unpacks as one flat folder of
            # oddly named files on a Linux host.
            archive.writestr(f"{PLUGIN_SLUG}/{path.relative_to(root).as_posix()}", path.read_bytes())
    return buffer.getvalue()
