"""A copy of every live file before this app overwrites or deletes it.

Copies stay on this computer, in the app's data folder. Leaving "page.html.bak" next to the
page would publish it, and an old draft is not always something to show the world.

One visit to a site is one batch, so undoing "deleted the post" brings back its page and its
pictures together.
"""
from __future__ import annotations

import json
import uuid
from pathlib import Path

from .. import config, db
from .errors import PublishError
from .store import now
from .transports import Entry, Transport

#: Copies kept per file. Enough to walk back a bad afternoon without hoarding every publish.
KEEP_PER_FILE = 20


def _folder() -> Path:
    return config.DATA_DIR / "site-backups"


class Recorded(Transport):
    """A site connection that keeps a copy of what it is about to replace.

    `kind` is "post" when the batch belongs to a blog post and "page" otherwise; `meta` is what
    undoing it needs besides the files (see cms.restore).
    """

    def __init__(self, inner: Transport, site: dict, kind: str, label: str):
        self.inner, self.site_url, self.kind, self.label = inner, site["url"], kind, label
        self.meta: dict = {}
        self.batch = str(uuid.uuid4())
        self.deploys_later = inner.deploys_later
        self._touched: set[str] = set()

    def read(self, path: str) -> bytes | None:
        return self.inner.read(path)

    def list(self, path: str) -> list[Entry] | None:
        return self.inner.list(path)

    def write(self, path: str, data: bytes) -> None:
        if path not in self._touched:
            current = self.inner.read(path)
            if current == data:
                return
            if current is not None:
                self._keep(path, current)
            self._touched.add(path)
        self.inner.write(path, data)

    def delete(self, path: str) -> None:
        current = self.inner.read(path)
        if current is None:
            return
        if path not in self._touched:
            self._keep(path, current)
            self._touched.add(path)
        self.inner.delete(path)

    def commit(self, message: str) -> None:
        self.inner.commit(message)

    def close(self) -> None:
        self.inner.close()

    def _keep(self, path: str, data: bytes) -> None:
        copy_id = str(uuid.uuid4())
        try:
            _folder().mkdir(parents=True, exist_ok=True)
            (_folder() / copy_id).write_bytes(data)
        except OSError as err:
            raise PublishError(f"A copy of {path} could not be kept, so it was not changed: {err}") from err
        with db._connect() as conn:
            conn.execute(
                "INSERT INTO blog_backups (id, batch, site_url, path, kind, label, meta_json, size, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (copy_id, self.batch, self.site_url, path, self.kind, self.label, json.dumps(self.meta), len(data), now()),
            )
            stale = [
                r["id"]
                for r in conn.execute(
                    "SELECT id FROM blog_backups WHERE site_url = ? AND path = ? "
                    "ORDER BY created_at DESC, rowid DESC LIMIT -1 OFFSET ?",
                    (self.site_url, path, KEEP_PER_FILE),
                ).fetchall()
            ]
            conn.executemany("DELETE FROM blog_backups WHERE id = ?", [(s,) for s in stale])
        for old in stale:
            (_folder() / old).unlink(missing_ok=True)


def content(copy_id: str) -> bytes:
    try:
        return (_folder() / copy_id).read_bytes()
    except OSError as err:
        raise PublishError("That earlier copy is no longer on this computer.") from err


def _batches(rows) -> list[dict]:
    found: dict[str, dict] = {}
    for row in rows:
        batch = found.setdefault(
            row["batch"],
            {
                "id": row["batch"], "site_url": row["site_url"], "kind": row["kind"], "label": row["label"],
                "meta": json.loads(row["meta_json"]), "created_at": row["created_at"], "files": [],
            },
        )
        batch["files"].append({"id": row["id"], "path": row["path"], "size": row["size"]})
    return list(found.values())


def list_batches(site_url: str) -> list[dict]:
    """Keyed by address, not by site id, so removing and re-adding a site keeps its history."""
    with db._connect() as conn:
        return _batches(
            conn.execute(
                "SELECT * FROM blog_backups WHERE site_url = ? ORDER BY created_at DESC, rowid DESC", (site_url,)
            ).fetchall()
        )


def get_batch(site_url: str, batch_id: str) -> dict | None:
    with db._connect() as conn:
        rows = conn.execute(
            "SELECT * FROM blog_backups WHERE site_url = ? AND batch = ? ORDER BY rowid", (site_url, batch_id)
        ).fetchall()
    return _batches(rows)[0] if rows else None
