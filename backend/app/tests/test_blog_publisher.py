"""Blog Publisher: rendering, ownership, and who gets to overwrite what.

HTML sites are exercised through a folder-backed transport with the same interface the real
ones have, plus a real FTP-shaped failure or two. The WordPress half is checked here for the
signature and for how each answer is understood; the plugin itself is PHP and is tested against
a running WordPress, not here.
"""
from __future__ import annotations

import hashlib
import hmac
import io
import json
import zipfile
from datetime import datetime, timedelta, timezone

import pytest

from app import config
from app.blogpublisher import html_site, publisher, render, store, wordpress
from app.blogpublisher.errors import PublishError
from app.blogpublisher.transports import Entry, Transport

KEY = "mraim_" + "ab" * 32


class FolderTransport(Transport):
    """A web root in a dict. `fail_on` makes one write fail the way a dropped connection does."""

    files: dict[str, bytes] = {}
    fail_on: str | None = None

    def read(self, path):
        return self.files.get(path)

    def write(self, path, data):
        if self.fail_on and path.endswith(self.fail_on):
            raise PublishError("connection lost", transient=True)
        self.files[path] = data

    def list(self, path):
        prefix, found = f"{path}/" if path else "", {}
        for name, data in self.files.items():
            if name.startswith(prefix):
                first, _, rest = name[len(prefix):].partition("/")
                found[first] = Entry(first, bool(rest), None if rest else len(data))
        return list(found.values()) or None

    def delete(self, path):
        if self.fail_on and path.endswith(self.fail_on):
            raise PublishError("connection lost", transient=True)
        del self.files[path]


@pytest.fixture()
def web(app_db, monkeypatch, tmp_path):
    store.initialize()
    publisher._secrets.clear()
    publisher._last_checked.clear()
    FolderTransport.files, FolderTransport.fail_on = {}, None
    monkeypatch.setattr(html_site, "open_transport", lambda config, secret: FolderTransport())
    monkeypatch.setattr(html_site.time, "sleep", lambda _s: None)

    def fetch(url):
        data = FolderTransport.files.get(url.removeprefix("https://example.com/"))
        return data.decode() if data is not None else None

    monkeypatch.setattr(html_site, "_fetch", fetch)
    outputs = tmp_path / "outputs"
    (outputs / "blog" / "run").mkdir(parents=True)
    (outputs / "blog" / "run" / "image_1.png").write_bytes(b"png-bytes")
    monkeypatch.setattr(config, "OUTPUTS_DIR", outputs)
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    return FolderTransport


def make_site(kind="html", verified=True, **extra):
    site = store.add_site(kind, "Example", "https://example.com", {"protocol": "ftps", "blogPath": "blog", **extra})
    publisher.set_secrets({site["id"]: KEY})
    return store.update_site(site["id"], verified_at=store.now()) if verified else site


def fields(site, **extra):
    return {
        "site_id": site["id"], "title": "Hello", "slug": "hello", "markdown": "First words.",
        "scheduled_at": None, **extra,
    }


def soon(**delta):
    return (datetime.now(timezone.utc) + timedelta(**delta)).isoformat()


# --- Rendering --------------------------------------------------------------


def test_raw_html_and_script_links_do_not_survive():
    html = render.body_html("<script>alert(1)</script>\n\n[x](javascript:alert(1))", "T", None)
    assert "<script" not in html and 'href="javascript' not in html


def test_the_title_is_not_shown_twice():
    assert "<h1>" not in render.body_html("# Hello\n\nBody", "hello", None)
    assert "<h1>" in render.body_html("# Different\n\nBody", "hello", None)


def test_placeholders_in_the_post_are_left_as_written():
    page = render.page_html("{{title}}|{{content}}", {"title": "A & B", "content": "<p>{{title}}</p>"}, "id")
    assert page.startswith("A &amp; B|<p>{{title}}</p>")


# --- Ownership --------------------------------------------------------------


def test_verifying_needs_the_file_to_come_back_from_the_public_address(web, monkeypatch):
    site = make_site(verified=False)
    monkeypatch.setattr(html_site, "_fetch", lambda url: None)
    result = publisher.verify_site(site)
    assert not result["verified"] and "public_html" in result["detail"]
    assert store.get_site(site["id"])["verified_at"] is None


def test_verifying_succeeds_when_it_does(web):
    site = make_site(verified=False)
    assert publisher.verify_site(site)["verified"]
    assert store.get_site(site["id"])["verified_at"]


def test_nothing_is_published_to_an_unverified_site(web):
    post = publisher.submit(fields(make_site(verified=False)))
    assert post["status"] == "failed" and "Verify" in post["error"]
    assert web.files == {}


def test_pointing_a_site_somewhere_else_drops_its_proof(web):
    from app.routers import blog_publisher as router

    site = make_site(host="ftp.example.com", port=None, username="me", root="public_html")
    html = router.HtmlConnection(protocol="ftps", host="ftp.example.com", username="me", root="public_html")
    renamed = router.SiteRequest(kind="html", name="New name", url="https://example.com", html=html)
    assert router.edit_site(site["id"], renamed)["site"]["verifiedAt"]
    moved = router.SiteRequest(kind="html", name="New name", url="https://other.example", html=html)
    assert router.edit_site(site["id"], moved)["site"]["verifiedAt"] is None


# --- HTML sites -------------------------------------------------------------


def test_a_post_its_picture_and_the_front_page_all_arrive(web):
    post = publisher.submit(
        fields(
            make_site(), markdown="Look: ![a cat](/outputs/blog/run/image_1.png)",
            cover_url="/outputs/blog/run/image_1.png",
        )
    )
    assert post["status"] == "published", post["error"]
    assert post["remote_url"] == "https://example.com/blog/hello.html"
    page = web.files["blog/hello.html"].decode()
    assert 'src="images/hello/image_1.png"' in page and "/outputs/" not in page
    assert web.files["blog/images/hello/image_1.png"] == b"png-bytes"
    assert 'href="hello.html"' in web.files["blog/index.html"].decode()


def test_somebody_elses_page_is_never_overwritten(web):
    web.files["blog/hello.html"] = b"<h1>mine</h1>"
    post = publisher.submit(fields(make_site()))
    assert post["status"] == "failed" and "already exists" in post["error"]
    assert web.files == {"blog/hello.html": b"<h1>mine</h1>"}


def test_an_own_front_page_is_left_alone_without_markers_and_filled_with_them(web):
    site = make_site()
    web.files["blog/index.html"] = b"<body>mine</body>"
    post = publisher.submit(fields(site))
    assert post["status"] == "published" and render.LIST_START in post["notice"]
    assert web.files["blog/index.html"] == b"<body>mine</body>"

    web.files["blog/index.html"] = f"<body>top{render.LIST_START}{render.LIST_END}bottom</body>".encode()
    publisher.submit(fields(site, title="Second", slug="second"))
    index = web.files["blog/index.html"].decode()
    assert index.startswith("<body>top") and index.endswith("bottom</body>")
    assert "hello.html" in index and "second.html" in index


def test_a_retry_after_a_dropped_connection_does_not_list_the_post_twice(web):
    site = make_site()
    web.fail_on = "index.html"
    FolderTransport.fail_on = "index.html"
    post = publisher.submit(fields(site))
    assert post["status"] == "failed"
    FolderTransport.fail_on = None
    assert publisher.retry(post)["status"] == "published"
    assert len(json.loads(web.files["blog/mraim-posts.json"])) == 1


def test_an_unreadable_list_stops_before_anything_is_written(web):
    web.files["blog/mraim-posts.json"] = b"{broken"
    post = publisher.submit(fields(make_site()))
    assert post["status"] == "failed"
    assert set(web.files) == {"blog/mraim-posts.json"}


# --- Scheduling -------------------------------------------------------------


def test_an_html_post_waits_for_its_time_and_its_password(web):
    site = make_site()
    post = publisher.submit(fields(site, scheduled_at=soon(hours=1)))
    publisher.tick()
    assert store.get_post(post["id"])["status"] == "scheduled"

    store.update_post(post["id"], scheduled_at=soon(seconds=-5))
    publisher.forget_secret(site["id"])
    publisher.tick()
    assert store.get_post(post["id"])["status"] == "scheduled"

    publisher.set_secrets({site["id"]: "pw"})
    publisher.tick()
    assert store.get_post(post["id"])["status"] == "published"


def test_a_scheduled_post_waits_out_an_outage_and_then_gives_up(web):
    site = make_site()
    FolderTransport.fail_on = "hello.html"
    post = publisher.submit(fields(site, scheduled_at=soon(seconds=-5)))
    publisher.tick()
    waiting = store.get_post(post["id"])
    assert waiting["status"] == "scheduled" and waiting["next_attempt_at"] > store.now()

    store.update_post(post["id"], scheduled_at=soon(hours=-25), next_attempt_at=None)
    publisher.tick()
    assert store.get_post(post["id"])["status"] == "failed"


def test_a_cancelled_post_does_not_go_out(web):
    post = publisher.submit(fields(make_site(), scheduled_at=soon(seconds=-5)))
    assert publisher.cancel(post)["status"] == "cancelled"
    publisher.tick()
    assert web.files == {}


# --- WordPress --------------------------------------------------------------


class Answer:
    def __init__(self, status, body, headers=None):
        self.status_code, self.ok = status, status < 400
        self.content = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.headers = headers or {}
        self.url = "https://example.com/?rest_route=x"


@pytest.fixture()
def wp(web, monkeypatch):
    """Records every request and answers with whatever `reply(route, payload)` returns."""
    calls = []

    class Server:
        reply = staticmethod(lambda route, payload: {})

    def post(url, data, headers, **_kwargs):
        from urllib.parse import parse_qs, urlsplit

        route = parse_qs(urlsplit(url).query)["rest_route"][0]
        signed = "\n".join(
            ["POST", route, headers["X-Mraim-Timestamp"], headers["X-Mraim-Nonce"], hashlib.sha256(data).hexdigest()]
        )
        assert headers["X-Mraim-Signature"] == hmac.new(KEY.encode(), signed.encode(), hashlib.sha256).hexdigest()
        assert KEY not in url + json.dumps(headers) + data.decode()
        payload = json.loads(data)
        calls.append((route.rsplit("/v1", 1)[1], payload))
        answer = Server.reply(calls[-1][0], payload)
        return answer if isinstance(answer, Answer) else Answer(200, answer)

    monkeypatch.setattr(wordpress.requests, "post", post)
    Server.calls = calls
    return Server


def test_a_site_that_cannot_prove_it_holds_the_key_is_refused(wp):
    site = make_site("wordpress", verified=False)
    wp.reply = staticmethod(lambda route, p: {"home_url": "https://example.com", "proof": "yes"})
    with pytest.raises(PublishError, match="could not prove"):
        publisher.verify_site(site)
    assert store.get_site(site["id"])["verified_at"] is None


def test_wordpress_verifies_and_must_be_the_same_website(wp):
    site = make_site("wordpress", verified=False)

    def proving(home):
        return staticmethod(
            lambda route, p: {"home_url": home, "proof": wordpress._hmac(KEY, f"verify\n{p['challenge']}\n{home}")}
        )

    wp.reply = proving("https://elsewhere.example")
    with pytest.raises(PublishError, match="belongs to"):
        publisher.verify_site(site)
    wp.reply = proving("https://www.example.com")
    assert publisher.verify_site(site)["verified"]


def test_wordpress_gets_a_scheduled_post_straight_away_and_reports_back(wp):
    site, when = make_site("wordpress"), soon(hours=3)
    wp.reply = staticmethod(lambda route, p: {"id": 7, "status": "future", "url": "", "date": p["publish_at"]})
    post = publisher.submit(fields(site, scheduled_at=when))
    assert post["status"] == "scheduled_remote" and wp.calls[0][1]["publish_at"] == when

    store.update_post(post["id"], scheduled_at=soon(seconds=-5))
    wp.reply = staticmethod(
        lambda route, p: {"id": 7, "status": "publish", "url": "https://example.com/hello/", "date": when}
    )
    publisher.tick()
    done = store.get_post(post["id"])
    assert done["status"] == "published" and done["remote_url"] == "https://example.com/hello/"


def test_wordpress_unreachable_at_scheduling_time_is_tried_again_before_it_is_due(wp):
    wp.reply = staticmethod(lambda route, p: Answer(503, b"maintenance"))
    post = publisher.submit(fields(make_site("wordpress"), scheduled_at=soon(hours=3)))
    assert post["status"] == "scheduled"
    store.update_post(post["id"], next_attempt_at=None)
    wp.reply = staticmethod(lambda route, p: {"id": 7, "status": "future", "url": "", "date": p["publish_at"]})
    publisher.tick()
    assert store.get_post(post["id"])["status"] == "scheduled_remote"


def test_cancelling_tells_wordpress_and_admits_when_it_is_too_late(wp):
    site = make_site("wordpress")
    wp.reply = staticmethod(lambda route, p: {"id": 7, "status": "future", "url": "", "date": p["publish_at"]})
    first = publisher.submit(fields(site, scheduled_at=soon(hours=3)))
    wp.reply = staticmethod(lambda route, p: {"id": 7, "status": "trash", "url": "", "date": soon()})
    assert publisher.cancel(first)["status"] == "cancelled"
    assert wp.calls[-1] == ("/posts/cancel", {"ref": first["id"]})

    wp.reply = staticmethod(lambda route, p: {"id": 8, "status": "future", "url": "", "date": p["publish_at"]})
    second = publisher.submit(fields(site, scheduled_at=soon(hours=3)))
    wp.reply = staticmethod(lambda route, p: {"id": 8, "status": "publish", "url": "https://example.com/x/", "date": soon()})
    with pytest.raises(PublishError, match="already published"):
        publisher.cancel(second)
    assert store.get_post(second["id"])["status"] == "published"


@pytest.mark.parametrize(
    "answer, expected",
    [
        (Answer(404, {"code": "rest_no_route", "message": "No route"}), "plugin is not active"),
        (Answer(301, b"", {"Location": "https://www.example.com/?rest_route=x"}), "redirects to https://www.example.com/"),
        (Answer(302, b"", {"Location": "/login"}), "redirects to https://example.com/login"),
        (Answer(403, {"code": "mraim_bad_signature", "message": "The connection key does not match"}), "does not match"),
        (Answer(403, b"<html>blocked</html>"), "firewall"),
        (Answer(200, b"<html>hi</html>"), "did not answer like a WordPress site"),
    ],
)
def test_each_way_a_site_can_refuse_is_named(wp, answer, expected):
    wp.reply = staticmethod(lambda route, p: answer)
    with pytest.raises(PublishError, match=expected):
        publisher.verify_site(make_site("wordpress", verified=False))


def test_the_bundled_plugin_zip_is_installable():
    with zipfile.ZipFile(io.BytesIO(wordpress.plugin_zip())) as archive:
        names = archive.namelist()
        main = archive.read("mr-ai-marketer-publisher/mr-ai-marketer-publisher.php").decode()
    assert all(n.startswith("mr-ai-marketer-publisher/") and "\\" not in n for n in names)
    assert "Plugin Name:" in main and "mr-ai-marketer-publisher/uninstall.php" in names


def test_secrets_never_reach_the_database(web):
    make_site()
    assert KEY.encode() not in config.DB_PATH.read_bytes()


def test_ftps_certificate_failures_get_the_advice_that_fits():
    """Found testing against a real FTPS server: every refusal was blamed on the host name."""
    import ssl

    from app.blogpublisher.transports import certificate_problem

    def refused(code, message):
        err = ssl.SSLCertVerificationError(1, message)
        err.verify_code, err.verify_message = code, message
        return certificate_problem(err, "ftp.example.com")

    assert "does not match ftp.example.com" in refused(62, "Hostname mismatch")
    assert "does not match ftp.example.com" in refused(64, "IP address mismatch")
    assert "expired" in refused(10, "certificate has expired")
    assert "self-signed" in refused(18, "self-signed certificate")
    assert "self-signed" in refused(20, "unable to get local issuer certificate")
    other = refused(99, "CA cert does not include key usage extension")
    assert "key usage" in other and "does not match" not in other
