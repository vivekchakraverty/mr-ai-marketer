"""Blog sites and their posts, in the app's own database.

Passwords, tokens and connection keys are never written here. Electron keeps them encrypted
and hands them to this process at launch, where they live in memory only (see credentials in
publisher.py), so a database backup carries no way into anybody's website.
"""
from __future__ import annotations

import json
import secrets
import uuid
from datetime import datetime, timezone

from .. import db

#: Posts that still have something left to do.
ACTIVE = ("scheduled", "scheduled_remote", "publishing")


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def initialize() -> None:
    with db._connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS blog_sites (
                id TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                name TEXT NOT NULL,
                url TEXT NOT NULL,
                config_json TEXT NOT NULL,
                verify_token TEXT NOT NULL,
                verified_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS blog_posts (
                id TEXT PRIMARY KEY,
                site_id TEXT NOT NULL,
                library_item_id TEXT,
                title TEXT NOT NULL,
                slug TEXT NOT NULL,
                markdown TEXT NOT NULL,
                excerpt TEXT NOT NULL DEFAULT '',
                cover_url TEXT NOT NULL DEFAULT '',
                cover_alt TEXT NOT NULL DEFAULT '',
                categories_json TEXT NOT NULL DEFAULT '[]',
                tags_json TEXT NOT NULL DEFAULT '[]',
                -- scheduled: this app publishes it when due.
                -- scheduled_remote: WordPress holds it and publishes it, app open or not.
                status TEXT NOT NULL,
                scheduled_at TEXT,
                next_attempt_at TEXT,
                attempts INTEGER NOT NULL DEFAULT 0,
                published_at TEXT,
                remote_id TEXT,
                remote_url TEXT,
                error TEXT,
                notice TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_blog_posts_status ON blog_posts (status, scheduled_at);
            CREATE INDEX IF NOT EXISTS idx_blog_posts_site ON blog_posts (site_id, created_at DESC);
            """
        )
        # Only a process that died mid-publish leaves this behind. Retrying is safe: both
        # kinds of site recognise a post they already have by its id.
        conn.execute(
            "UPDATE blog_posts SET status = 'failed', updated_at = ?, error = ? WHERE status = 'publishing'",
            (now(), "The app closed while this was being published. Try again; it will not be posted twice."),
        )


# --- Sites ------------------------------------------------------------------


def _site(row) -> dict | None:
    if row is None:
        return None
    site = dict(row)
    site["config"] = json.loads(site.pop("config_json"))
    return site


def list_sites() -> list[dict]:
    with db._connect() as conn:
        return [_site(r) for r in conn.execute("SELECT * FROM blog_sites ORDER BY created_at").fetchall()]


def get_site(site_id: str) -> dict | None:
    with db._connect() as conn:
        return _site(conn.execute("SELECT * FROM blog_sites WHERE id = ?", (site_id,)).fetchone())


def add_site(kind: str, name: str, url: str, config: dict) -> dict:
    site_id, stamp = str(uuid.uuid4()), now()
    with db._connect() as conn:
        conn.execute(
            "INSERT INTO blog_sites (id, kind, name, url, config_json, verify_token, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (site_id, kind, name, url, json.dumps(config), secrets.token_hex(16), stamp, stamp),
        )
    return get_site(site_id)


def update_site(site_id: str, **fields) -> dict | None:
    if "config" in fields:
        fields["config_json"] = json.dumps(fields.pop("config"))
    fields["updated_at"] = now()
    sets = ", ".join(f"{key} = :{key}" for key in fields)
    with db._connect() as conn:
        conn.execute(f"UPDATE blog_sites SET {sets} WHERE id = :id", {**fields, "id": site_id})
    return get_site(site_id)


def delete_site(site_id: str) -> None:
    with db._connect() as conn:
        conn.execute("DELETE FROM blog_sites WHERE id = ?", (site_id,))


# --- Posts ------------------------------------------------------------------


def _post(row) -> dict | None:
    if row is None:
        return None
    post = dict(row)
    post["categories"] = json.loads(post.pop("categories_json"))
    post["tags"] = json.loads(post.pop("tags_json"))
    return post


def add_post(**fields) -> dict:
    stamp = now()
    row = {
        "id": str(uuid.uuid4()),
        "categories_json": json.dumps(fields.pop("categories", [])),
        "tags_json": json.dumps(fields.pop("tags", [])),
        "created_at": stamp,
        "updated_at": stamp,
        **fields,
    }
    columns = ", ".join(row)
    with db._connect() as conn:
        conn.execute(
            f"INSERT INTO blog_posts ({columns}) VALUES ({', '.join(':' + key for key in row)})", row
        )
    return get_post(row["id"])


def get_post(post_id: str) -> dict | None:
    with db._connect() as conn:
        return _post(conn.execute("SELECT * FROM blog_posts WHERE id = ?", (post_id,)).fetchone())


def list_posts(limit: int = 100) -> list[dict]:
    """Everything still pending, then the most recent of the rest."""
    marks = ", ".join("?" for _ in ACTIVE)
    with db._connect() as conn:
        rows = conn.execute(
            f"SELECT * FROM blog_posts ORDER BY status IN ({marks}) DESC, "
            f"CASE WHEN status IN ({marks}) THEN scheduled_at END, updated_at DESC LIMIT ?",
            (*ACTIVE, *ACTIVE, limit),
        ).fetchall()
        return [_post(r) for r in rows]


def posts_with_status(status: str) -> list[dict]:
    with db._connect() as conn:
        rows = conn.execute(
            "SELECT * FROM blog_posts WHERE status = ? ORDER BY scheduled_at", (status,)
        ).fetchall()
        return [_post(r) for r in rows]


def active_count(site_id: str) -> int:
    marks = ", ".join("?" for _ in ACTIVE)
    with db._connect() as conn:
        return conn.execute(
            f"SELECT COUNT(*) FROM blog_posts WHERE site_id = ? AND status IN ({marks})", (site_id, *ACTIVE)
        ).fetchone()[0]


def slug_taken(site_id: str, slug: str) -> bool:
    with db._connect() as conn:
        return conn.execute(
            "SELECT 1 FROM blog_posts WHERE site_id = ? AND slug = ? "
            "AND status IN ('scheduled', 'publishing', 'published') LIMIT 1",
            (site_id, slug),
        ).fetchone() is not None


def update_post(post_id: str, **fields) -> dict | None:
    fields["updated_at"] = now()
    sets = ", ".join(f"{key} = :{key}" for key in fields)
    with db._connect() as conn:
        conn.execute(f"UPDATE blog_posts SET {sets} WHERE id = :id", {**fields, "id": post_id})
    return get_post(post_id)


def move_post(post_id: str, expected: str, status: str) -> bool:
    """Change status only if nobody else has. Cancelling and publishing race for the same
    row, and whichever update lands first is the one that happened."""
    with db._connect() as conn:
        cursor = conn.execute(
            "UPDATE blog_posts SET status = ?, updated_at = ? WHERE id = ? AND status = ?",
            (status, now(), post_id, expected),
        )
        return cursor.rowcount > 0
