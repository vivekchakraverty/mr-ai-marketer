"""Publishing now, publishing later, and the thread that does the later.

Who keeps the schedule depends on the site. WordPress can hold a post itself, so it is handed
over straight away and goes out whether or not this app is running. A folder of HTML files
cannot do anything on its own, so this app publishes those when they are due, or the next time
it is opened if it was closed.
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timedelta, timezone

from . import html_site, store, wordpress
from .errors import PublishError

log = logging.getLogger(__name__)

_TICK_SECONDS = 20
#: How long after its time a post keeps being retried while the site cannot be reached.
_GIVE_UP_AFTER = timedelta(hours=24)

#: site id -> password, token or connection key. Memory only; Electron holds the encrypted copy.
_secrets: dict[str, str] = {}

#: One publish at a time per site: two at once would each rewrite the list of posts from the
#: version they read, and one post would vanish from it.
_site_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def set_secrets(values: dict[str, str]) -> None:
    _secrets.update({k: v for k, v in values.items() if v})


def forget_secret(site_id: str) -> None:
    _secrets.pop(site_id, None)


def has_secret(site_id: str) -> bool:
    return bool(_secrets.get(site_id))


def secret_for(site: dict) -> str:
    value = _secrets.get(site["id"])
    if not value:
        raise PublishError(f"The password or key for {site['name']} is not on this computer. Edit the site and enter it again.")
    return value


def site_lock(site_id: str) -> threading.Lock:
    with _locks_guard:
        return _site_locks.setdefault(site_id, threading.Lock())


def verify_site(site: dict) -> dict:
    """Returns {verified, detail, site}."""
    secret = secret_for(site)
    with site_lock(site["id"]):
        if site["kind"] == "wordpress":
            info = wordpress.verify(site, secret)
            config = {
                **site["config"],
                "siteTitle": str(info.get("site_name", "")),
                "author": str(info.get("author", "")),
                "pluginVersion": str(info.get("plugin_version", "")),
            }
            result = {"verified": True}
        else:
            result = html_site.verify(site, secret)
            config = {**site["config"], **({"hostKey": result["hostKey"]} if result.get("hostKey") else {})}
        # Only if nobody edited the site while this was running: the proof is about the
        # address and connection it was given, not whatever they have since become.
        current = store.get_site(site["id"])
        if not current or current["updated_at"] != site["updated_at"]:
            raise PublishError("The site was changed while it was being verified. Verify it again.")
        site = store.update_site(
            site["id"], config=config, verified_at=store.now() if result["verified"] else None
        )
    return {"verified": result["verified"], "detail": result.get("detail", ""), "site": site}


def run(post: dict, *, scheduled: bool) -> dict:
    """Carry out one post already moved to 'publishing'. Always leaves it in another state."""
    try:
        site = store.get_site(post["site_id"])
        if not site:
            raise PublishError("This site is no longer connected.")
        if not site["verified_at"]:
            raise PublishError(f"Verify that you own {site['url']} before publishing to it.")
        secret = secret_for(site)
        with site_lock(site["id"]):
            if site["kind"] == "wordpress":
                made = wordpress.publish(site, secret, post, when=post["scheduled_at"] if scheduled else None)
                return _record_wordpress(post, made)
            made = html_site.publish(site, secret, post)
            store.retire(site["id"], post["page_id"], "replaced", keep=post["id"])
        return store.update_post(
            post["id"], status="published", published_at=store.now(), remote_url=made["url"],
            notice=made["notice"] or None, error=None,
        )
    except PublishError as err:
        return _record_failure(post, str(err), retry=scheduled and err.transient)
    except Exception as err:  # noqa: BLE001 — a post must never be left stuck on "publishing"
        log.exception("[blog] publishing %s failed", post["id"])
        return _record_failure(post, f"Something went wrong: {err}", retry=False)


def _record_failure(post: dict, message: str, *, retry: bool) -> dict:
    due = datetime.fromisoformat(post["scheduled_at"]) if post["scheduled_at"] else None
    now = datetime.now(timezone.utc)
    if retry and due and now < due + _GIVE_UP_AFTER:
        attempts = post["attempts"] + 1
        wait = timedelta(minutes=min(2 ** (attempts - 1), 30))
        return store.update_post(
            post["id"], status="scheduled", attempts=attempts, next_attempt_at=(now + wait).isoformat(),
            error=f"{message} It will be tried again automatically.",
        )
    return store.update_post(post["id"], status="failed", error=message)


def _record_wordpress(post: dict, remote: dict) -> dict:
    """Translate WordPress's own post status into ours."""
    state = str(remote.get("status", ""))
    fields: dict = {"error": None, "notice": None, "next_attempt_at": None}
    if remote.get("id"):
        fields["remote_id"] = str(remote["id"])
    if remote.get("url"):
        fields["remote_url"] = str(remote["url"])
    if state == "publish":
        fields.update(status="published", published_at=remote.get("date") or store.now())
    elif state == "future":
        # The date may have been moved in WordPress itself, and theirs is the one that counts.
        fields.update(status="scheduled_remote", scheduled_at=remote.get("date") or post["scheduled_at"])
    elif state in ("trash", "missing"):
        fields.update(status="cancelled", notice="This post was removed in WordPress.")
    else:
        fields.update(status="cancelled", notice=f"This post was changed to “{state}” in WordPress and is managed there now.")
    return store.update_post(post["id"], **fields)


def submit(fields: dict) -> dict:
    """Store a post and start it. `scheduled_at` None means now."""
    if not fields.get("scheduled_at"):
        return run(store.add_post(**fields, status="publishing"), scheduled=False)
    post = store.add_post(**fields, status="scheduled")
    site = store.get_site(post["site_id"])
    if site and site["kind"] == "wordpress" and store.move_post(post["id"], "scheduled", "publishing"):
        return run(post, scheduled=True)
    return post


def revise(post: dict, fields: dict) -> dict:
    """Save an edited post and publish it, now or at `scheduled_at`.

    One that has not gone out yet is changed where it is. A live one keeps its row and gets a
    new one for the same page, so a scheduled edit that fails or is cancelled leaves both the
    page and the record of what is on it alone.
    """
    if post["status"] not in ("published", "scheduled", "failed", "cancelled"):
        raise PublishError("This post cannot be edited right now. Refresh the list and try again.")
    if post["status"] != "scheduled" and store.waiting_change(post["site_id"], post["page_id"]):
        raise PublishError("A change to this post is already scheduled. Edit or cancel that one first.")
    if post["status"] == "published":
        return submit({**fields, "site_id": post["site_id"], "page_id": post["page_id"]})
    status = "scheduled" if fields.get("scheduled_at") else "publishing"
    changes = {**fields, "status": status, "attempts": 0, "next_attempt_at": None, "error": None, "notice": None}
    if not store.edit_post(post["id"], post["status"], **changes):
        raise PublishError("This post was published or cancelled while you were editing it. Refresh the list.")
    post = store.get_post(post["id"])
    return post if status == "scheduled" else run(post, scheduled=False)


def retry(post: dict) -> dict:
    if not store.move_post(post["id"], "failed", "publishing"):
        raise PublishError("Only a post that failed can be tried again.")
    due = post["scheduled_at"] and datetime.fromisoformat(post["scheduled_at"])
    if due and due > datetime.now(timezone.utc):
        # It failed on the way to its schedule, so trying again puts the schedule back and
        # does not publish it early.
        site = store.get_site(post["site_id"])
        if site and site["kind"] == "html":
            return store.update_post(post["id"], status="scheduled", attempts=0, next_attempt_at=None, error=None)
        return run({**post, "attempts": 0}, scheduled=True)
    return run(post, scheduled=False)


def cancel(post: dict) -> dict:
    if store.move_post(post["id"], "scheduled", "cancelled"):
        return store.update_post(post["id"], error=None)
    if post["status"] != "scheduled_remote":
        raise PublishError("This post is no longer waiting, so there is nothing to cancel.")
    site = store.get_site(post["site_id"])
    if not site:
        raise PublishError("This site is no longer connected. Cancel the post in WordPress.")
    with site_lock(site["id"]):
        answer = wordpress.cancel(site, secret_for(site), post)
    updated = _record_wordpress(post, answer)
    if updated["status"] == "published":
        raise PublishError("WordPress had already published this post. Unpublish it there.")
    return store.update_post(post["id"], notice=None) if updated["status"] == "cancelled" else updated


# --- The scheduler ----------------------------------------------------------


def _ready(post: dict, now: str) -> bool:
    if post["next_attempt_at"] and post["next_attempt_at"] > now:
        return False
    site = store.get_site(post["site_id"])
    # Hold, do not fail. Electron sends the passwords a moment after this process starts, and
    # a site being re-verified is a pause rather than a problem with the post.
    if not site or not site["verified_at"] or not has_secret(site["id"]):
        return False
    return site["kind"] == "wordpress" or post["scheduled_at"] <= now


_last_checked: dict[str, float] = {}


def _check_remote(post: dict, now: datetime) -> None:
    """Ask WordPress how a post it was holding turned out. Asking also publishes it if it is
    overdue, since WordPress only looks at its own schedule when somebody visits the site."""
    if datetime.fromisoformat(post["scheduled_at"]) > now or not has_secret(post["site_id"]):
        return
    if time.monotonic() - _last_checked.get(post["id"], -1e9) < 60:
        return
    _last_checked[post["id"]] = time.monotonic()
    site = store.get_site(post["site_id"])
    if not site:
        return
    try:
        answer = wordpress.status(site, secret_for(site), post)
    except PublishError as err:
        store.update_post(post["id"], notice=f"WordPress is holding this post, but checking on it failed: {err}")
        return
    # Cancelling may have won while the question was in flight.
    if store.get_post(post["id"])["status"] == "scheduled_remote":
        _record_wordpress(post, answer)


def tick() -> None:
    now = datetime.now(timezone.utc)
    for post in store.posts_with_status("scheduled"):
        if _ready(post, now.isoformat()) and store.move_post(post["id"], "scheduled", "publishing"):
            run(post, scheduled=True)
    for post in store.posts_with_status("scheduled_remote"):
        _check_remote(post, now)


def _loop() -> None:
    while True:
        try:
            tick()
        except Exception:  # noqa: BLE001 — one bad pass must not end scheduling for the session
            log.exception("[blog] scheduler pass failed")
        time.sleep(_TICK_SECONDS)


def start_scheduler() -> None:
    threading.Thread(target=_loop, name="blog-publisher", daemon=True).start()
