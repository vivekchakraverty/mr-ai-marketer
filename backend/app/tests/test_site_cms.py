"""The website editor: edits that change only what was asked, and nothing lost for good."""
from __future__ import annotations

import base64
import io
import json
import sqlite3

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from app import config
from app.blogpublisher import backups, cms, page_edit, publisher, render, store, transports
from app.blogpublisher.errors import PublishError
from app.routers import blog_publisher, site_cms

from .test_blog_publisher import FolderTransport, fields, make_site, soon, web  # noqa: F401 — web is a fixture

PAGE = """<!DOCTYPE html>
<html>
<head>
  <title>About  us</title>
  <meta content='Old words' name=description>
  <meta property="og:title" content="About us">
  <script>var p = "<p>not text</p>";</script>
</head>
<body>
  <div class=hero data-src="x"><img class="a" src="old.jpg" srcset="old-2x.jpg 2x" alt=Old></div>
  <h1>Fish &amp; chips</h1>
  <p>Call <a href="/contact">us</a> today</p>
  <ul><li>One<li>Two</ul>
  <div><p>Inner</p> loose</div>
</body>
</html>
"""


def png(width=4) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (width, 4), "red").save(out, "PNG")
    return out.getvalue()


@pytest.fixture()
def api(web):  # noqa: F811
    app = FastAPI()
    app.include_router(blog_publisher.router)
    app.include_router(site_cms.router)
    return TestClient(app)


def body(site, **extra):
    return {"siteId": site["id"], "title": "Hello", "slug": "hello", "markdown": "First words.", **extra}


# --- Editing the words on a page ---------------------------------------------


def test_opening_and_saving_without_a_change_is_the_same_page():
    assert page_edit.apply(PAGE, title="About us", description="Old words", texts={0: "Fish & chips"}) == PAGE


def test_the_outline_lists_text_people_can_read_and_nothing_else():
    found = page_edit.outline(PAGE)
    assert found["title"] == "About us" and found["description"] == "Old words"
    assert [(t["tag"], t["rich"], t["text"]) for t in found["texts"]] == [
        ("h1", False, "Fish & chips"),
        ("p", True, 'Call <a href="/contact">us</a> today'),
        ("p", False, "Inner"),
    ]
    assert found["images"] == [{"src": "old.jpg", "alt": "Old"}]


def test_an_edit_changes_its_own_characters_only():
    changed = page_edit.apply(
        PAGE, title="Who <we> are", description='Say "hi"', texts={0: "Pie & mash"},
        images={0: {"src": "new.jpg", "alt": "A pie"}},
    )
    expected = (
        PAGE.replace("<title>About  us</title>", "<title>Who &lt;we&gt; are</title>")
        .replace("content='Old words'", 'content="Say &quot;hi&quot;"')
        .replace('content="About us"', 'content="Who &lt;we&gt; are"')  # the shared title follows
        .replace("Fish &amp; chips", "Pie &amp; mash")
        .replace('src="old.jpg" srcset="old-2x.jpg 2x" alt=Old', 'src="new.jpg" alt="A pie"')
    )
    assert changed == expected


def test_missing_details_are_added_to_the_head():
    page = "<html><head><title>T</title></head><body><p>x</p></body></html>"
    assert '<meta name="description" content="D">\n</head>' in page_edit.apply(page, description="D")
    with pytest.raises(PublishError, match="no <head>"):
        page_edit.apply("<p>x</p>", title="T")


def test_the_generated_list_of_posts_is_not_offered_for_editing():
    page = f"<body><h1>Blog</h1><main>{render.LIST_START}<article><h2>Post</h2></article>{render.LIST_END}</main></body>"
    assert [t["text"] for t in page_edit.outline(page)["texts"]] == ["Blog"]


# --- Pages on the site ---------------------------------------------------------


def test_browsing_shows_pages_pictures_and_folders_only(web):  # noqa: F811
    web.files.update({"about.html": b"x", "config.php": b"x", ".htaccess": b"x", "img/a.png": b"x", "logo.png": b"x"})
    found = cms.browse(make_site(), "")
    assert [f["path"] for f in found["folders"]] == ["img"]
    assert [p["url"] for p in found["pages"]] == ["https://example.com/about.html"]
    assert [i["path"] for i in found["images"]] == ["logo.png"]


@pytest.mark.parametrize("path", ["../secret.html", "a/../../b.html", ".git/x.html", "config.php", "a//b.html", ""])
def test_paths_outside_the_editor_s_reach_are_refused(web, path):  # noqa: F811
    web.files[path] = b"x"
    with pytest.raises(PublishError):
        cms.read_page(make_site(), path)


def test_a_saved_page_keeps_its_line_endings_and_can_be_put_back(web):  # noqa: F811
    site = make_site()
    web.files["about.html"] = b"<p>One</p>\r\n<p>Two</p>\r\n"
    page = cms.read_page(site, "about.html")
    cms.save_page(site, "about.html", page["html"].replace("One", "Uno"), page["version"])
    assert web.files["about.html"] == b"<p>Uno</p>\r\n<p>Two</p>\r\n"

    change = cms.history(site)[0]
    assert change["label"] == "Edited about.html"
    cms.restore(site, change["id"])
    assert web.files["about.html"] == b"<p>One</p>\r\n<p>Two</p>\r\n"
    cms.restore(site, cms.history(site)[0]["id"])  # undoing the undo
    assert b"Uno" in web.files["about.html"]


def test_a_page_changed_by_somebody_else_meanwhile_is_not_overwritten(web):  # noqa: F811
    site = make_site()
    web.files["about.html"] = b"<p>One</p>"
    page = cms.read_page(site, "about.html")
    web.files["about.html"] = b"<p>Theirs</p>"
    with pytest.raises(PublishError, match="changed on the site"):
        cms.save_page(site, "about.html", "<p>Mine</p>", page["version"])
    with pytest.raises(PublishError, match="changed on the site"):
        cms.delete_page(site, "about.html", page["version"])
    with pytest.raises(PublishError, match="already exists"):
        cms.save_page(site, "about.html", "<p>Mine</p>", None)
    assert web.files["about.html"] == b"<p>Theirs</p>"


def test_a_file_is_not_touched_when_its_copy_cannot_be_kept(web, monkeypatch, tmp_path):  # noqa: F811
    site = make_site()
    web.files["about.html"] = b"<p>One</p>"
    (tmp_path / "site-backups").write_text("in the way")
    with pytest.raises(PublishError, match="could not be kept"):
        cms.save_page(site, "about.html", "<p>Two</p>", cms.read_page(site, "about.html")["version"])
    assert web.files["about.html"] == b"<p>One</p>"


def test_deleting_a_page_can_be_undone_and_the_home_page_stays(web):  # noqa: F811
    site = make_site()
    web.files.update({"old.html": b"<p>x</p>", "index.html": b"<p>home</p>"})
    cms.delete_page(site, "old.html", cms.read_page(site, "old.html")["version"])
    assert "old.html" not in web.files
    cms.restore(site, cms.history(site)[0]["id"])
    assert web.files["old.html"] == b"<p>x</p>"
    with pytest.raises(PublishError, match="home page"):
        cms.delete_page(site, "index.html", cms.read_page(site, "index.html")["version"])


def test_old_copies_are_dropped_after_a_while(web, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(backups, "KEEP_PER_FILE", 2)
    site = make_site()
    web.files["a.html"] = b"0"
    for n in range(1, 5):
        cms.save_page(site, "a.html", str(n), cms.read_page(site, "a.html")["version"])
    assert len(cms.history(site)) == 2
    assert {p.read_bytes() for p in (tmp_path / "site-backups").iterdir()} == {b"2", b"3"}


def test_an_unverified_or_wordpress_site_cannot_be_edited(web):  # noqa: F811
    with pytest.raises(PublishError, match="Verify"):
        cms.browse(make_site(verified=False), "")
    with pytest.raises(PublishError, match="WordPress"):
        cms.browse(make_site("wordpress"), "")


# --- Posts and the schedule ------------------------------------------------------


def test_editing_a_live_post_replaces_its_page_once_and_keeps_its_address_and_date(web, api):  # noqa: F811
    site = make_site()
    first = publisher.submit(fields(site))
    listed = json.loads(web.files["blog/mraim-posts.json"])[0]
    answer = api.put(f"/blog-publisher/posts/{first['id']}", json=body(site, title="Better", slug="moved", markdown="New."))
    second = answer.json()["post"]
    assert second["status"] == "published", second["error"]
    assert b"New." in web.files["blog/hello.html"] and "blog/moved.html" not in web.files
    entries = json.loads(web.files["blog/mraim-posts.json"])
    assert len(entries) == 1 and entries[0]["title"] == "Better"
    assert (entries[0]["id"], entries[0]["date"]) == (listed["id"], listed["date"])
    assert [p["id"] for p in store.list_posts()] == [second["id"]]
    assert cms.posts(site)[0]["post_id"] == second["id"]


def test_a_scheduled_edit_leaves_the_live_post_alone_until_it_is_due(web, api):  # noqa: F811
    site = make_site()
    first = publisher.submit(fields(site))
    url = f"/blog-publisher/posts/{first['id']}"
    edit = api.put(url, json=body(site, markdown="Later.", scheduledAt=soon(hours=2))).json()["post"]
    publisher.tick()
    assert edit["status"] == "scheduled" and b"First words." in web.files["blog/hello.html"]
    # One waiting change at a time, and no pulling the page out from under it.
    assert "already scheduled" in api.put(url, json=body(site)).json()["detail"]
    assert "Cancel that first" in api.delete(f"/site-cms/sites/{site['id']}/posts/{first['id']}").json()["detail"]

    # The waiting change itself can still be edited, and goes out through the ordinary scheduler.
    again = api.put(f"/blog-publisher/posts/{edit['id']}", json=body(site, slug="moved", markdown="Final.", scheduledAt=soon(hours=3)))
    assert again.json()["post"]["id"] == edit["id"]
    store.update_post(edit["id"], scheduled_at=soon(seconds=-5))
    publisher.tick()
    assert b"Final." in web.files["blog/hello.html"]
    assert store.get_post(first["id"])["status"] == "replaced"


def test_a_failed_edit_is_corrected_in_place(web, api):  # noqa: F811
    site = make_site()
    web.files["blog/hello.html"] = b"<h1>mine</h1>"
    failed = api.post("/blog-publisher/posts", json=body(site)).json()["post"]
    assert failed["status"] == "failed"
    fixed = api.put(f"/blog-publisher/posts/{failed['id']}", json=body(site, slug="hello-2")).json()["post"]
    assert fixed["id"] == failed["id"] and fixed["status"] == "published" and fixed["error"] is None


def test_editing_loses_to_a_scheduler_that_got_there_first(web):  # noqa: F811
    post = publisher.submit(fields(make_site(), scheduled_at=soon(hours=1)))
    store.move_post(post["id"], "scheduled", "publishing")
    with pytest.raises(PublishError, match="while you were editing"):
        publisher.revise(post, {"title": "New", "scheduled_at": None})


def test_deleting_a_post_takes_its_pictures_and_listing_and_undo_brings_them_back(web, api):  # noqa: F811
    site = make_site()
    post = publisher.submit(fields(site, markdown="![cat](/outputs/blog/run/image_1.png)"))
    other = publisher.submit(fields(site, title="Other", slug="other"))
    before = dict(web.files)
    assert api.delete(f"/site-cms/sites/{site['id']}/posts/{post['page_id']}").status_code == 200
    assert "blog/hello.html" not in web.files and "blog/images/hello/image_1.png" not in web.files
    assert b"hello.html" not in web.files["blog/index.html"] and b"other.html" in web.files["blog/index.html"]
    assert [p["id"] for p in store.list_posts()] == [other["id"]]

    cms.restore(site, cms.history(site)[0]["id"])
    assert web.files.keys() == before.keys()
    for name in ("blog/hello.html", "blog/images/hello/image_1.png"):
        assert web.files[name] == before[name]
    assert {p["slug"] for p in cms.posts(site)} == {"hello", "other"}
    assert b"hello.html" in web.files["blog/index.html"]
    assert store.get_post(post["id"])["status"] == "published"


def test_undoing_an_edit_brings_back_the_earlier_text_to_edit(web):  # noqa: F811
    site = make_site()
    first = publisher.submit(fields(site))
    original = web.files["blog/hello.html"]
    publisher.revise(first, {**fields(site, title="Worse", markdown="Oops.")})
    cms.restore(site, cms.history(site)[0]["id"])
    assert web.files["blog/hello.html"] == original
    assert json.loads(web.files["blog/mraim-posts.json"])[0]["title"] == "Hello"
    assert cms.posts(site)[0]["post_id"] == first["id"]


def test_a_dropped_connection_while_deleting_can_be_tried_again(web, monkeypatch):  # noqa: F811
    site = make_site()
    post = publisher.submit(fields(site))
    monkeypatch.setattr(FolderTransport, "fail_on", "mraim-posts.json")
    with pytest.raises(PublishError):
        cms.delete_post(site, post["page_id"])
    monkeypatch.setattr(FolderTransport, "fail_on", None)
    cms.delete_post(site, post["page_id"])
    assert cms.posts(site) == []


def test_a_post_page_is_deleted_as_a_post_and_keeps_its_mark_when_edited_as_html(web):  # noqa: F811
    site = make_site()
    post = publisher.submit(fields(site))
    page = cms.read_page(site, "blog/hello.html")
    assert page["page_id"] == post["page_id"]
    with pytest.raises(PublishError, match="blog post"):
        cms.delete_page(site, "blog/hello.html", page["version"])
    cms.save_page(site, "blog/hello.html", "<p>By hand</p>", page["version"])
    assert render.post_marker(post["page_id"]).encode() in web.files["blog/hello.html"]


def test_the_list_on_the_site_cannot_point_a_delete_somewhere_else(web):  # noqa: F811
    site = make_site()
    entry = {"id": "x", "slug": "../about", "title": "T", "date": "2026", "date_text": "2026"}
    web.files.update({"blog/mraim-posts.json": json.dumps([entry]).encode(), "about.html": b"mine"})
    with pytest.raises(PublishError, match="did not write"):
        cms.delete_post(site, "x")
    assert web.files["about.html"] == b"mine"


def test_posts_saved_before_the_editor_existed_still_open(app_db):
    with sqlite3.connect(config.DB_PATH) as conn:
        store.initialize()
        conn.execute("ALTER TABLE blog_posts DROP COLUMN page_id")
        conn.execute(
            "INSERT INTO blog_posts (id, site_id, title, slug, markdown, status, created_at, updated_at) "
            "VALUES ('old', 's', 'T', 't', 'm', 'published', '', '')"
        )
    store.initialize()
    assert store.get_post("old")["page_id"] == "old"


# --- Pictures and previews -------------------------------------------------------


def test_a_picture_is_judged_by_its_contents_and_never_replaces_another(web, api):  # noqa: F811
    site = make_site()
    url = f"/site-cms/sites/{site['id']}/images"
    for n, name in ((4, "../My Photo.JPG"), (5, "my photo.png")):
        assert api.post(url, files={"file": (name, png(n))}).status_code == 200
    assert web.files["images/my-photo.png"] == png(4) and web.files["images/my-photo-2.png"] == png(5)
    assert api.post(url, files={"file": ("a.png", b"<script>")}).status_code == 400
    assert api.delete(url, params={"path": "images/my-photo.png"}).status_code == 200
    assert "images/my-photo.png" not in web.files


def test_a_picture_added_to_a_post_shows_in_the_preview_and_is_published(web, api):  # noqa: F811
    site = make_site()
    url = api.post("/site-cms/images", files={"file": ("Cat.png", png())}).json()["url"]
    post = body(site, markdown=f"![cat]({url})", coverUrl=url)
    page = api.post(f"/site-cms/sites/{site['id']}/preview", json=post).json()["html"]
    assert "data:image/png;base64," + base64.b64encode(png()).decode() in page
    assert web.files == {}
    assert api.post("/blog-publisher/posts", json=post).json()["post"]["status"] == "published"
    assert web.files["blog/images/hello/cat.png"] == png()


# --- GitHub ------------------------------------------------------------------------


def test_github_deletes_and_writes_in_one_commit(monkeypatch):
    sent = []

    class Reply:
        def __init__(self, value):
            self.json = lambda: value

    def call(self, method, path, **kwargs):
        sent.append((method, path, kwargs.get("json")))
        return Reply({"sha": "new", "object": {"sha": "head"}, "tree": {"sha": "base"}})

    monkeypatch.setattr(transports.GithubTransport, "_call", call)
    remote = transports.GithubTransport({"repo": "a/b", "root": "docs"}, "token")
    remote.delete("old.html")
    assert remote.read("old.html") is None
    remote.write("new.html", b"x")
    remote.commit("Move")
    tree = next(j for m, p, j in sent if p == "/git/trees")["tree"]
    assert [(t["path"], t["sha"]) for t in tree] == [("docs/old.html", None), ("docs/new.html", "new")]
