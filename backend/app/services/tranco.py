"""The Tranco top-1M list, kept as a local SQLite index.

Blog Writer only links out to domains on this list. The list counts as a vetted set of
real, established sites: a domain is on it only if it shows up in five independent
popularity sources (Chrome UX Report, Cloudflare Radar, Umbrella, Majestic, Farsight),
averaged over 30 days. A ranking that hard to game is a good bar for "a site worth
linking to".

Where the list comes from, in order:
  1. config.TRANCO_MIRROR_URL. This is a Cloudflare Worker that copies the daily list
     into R2 (source in cloudflare/tranco-mirror/). It means link-building never
     depends on tranco-list.eu being up.
  2. tranco-list.eu directly, in case the mirror itself can't be reached.

The zip is about 8 MB. It is downloaded at most once a week and unpacked into
DATA_DIR/tranco/tranco.sqlite3, about 50 MB with the domain index. After that every
lookup is local. If a refresh fails, the last good index stays in use. Only an install
that has never downloaded the list has no index, and then outbound linking is skipped
with a note instead of failing the article.
"""
from __future__ import annotations

import csv
import io
import logging
import sqlite3
import threading
import time
import zipfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import requests
import tldextract

from .. import config

# The public-suffix snapshot bundled with tldextract, not a live download: a lookup must
# never wait on, or fail because of, publicsuffix.org.
_EXTRACT = tldextract.TLDExtract(suffix_list_urls=(), cache_dir=None, include_psl_private_domains=True)

log = logging.getLogger(__name__)

MAX_AGE_SECONDS = 7 * 24 * 3600
DOWNLOAD_TIMEOUT = 90
USER_AGENT = "MrAIMarketer/1.0 (desktop app; Tranco list refresh)"
TRANCO_DIRECT = "https://tranco-list.eu"

_lock = threading.Lock()
_warm_thread: threading.Thread | None = None


def _dir() -> Path:
    d = config.DATA_DIR / "tranco"
    d.mkdir(parents=True, exist_ok=True)
    return d


def db_path() -> Path:
    return _dir() / "tranco.sqlite3"


def _read_meta(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        with closing(sqlite3.connect(path)) as conn, conn:
            return dict(conn.execute("SELECT key, value FROM meta").fetchall())
    except sqlite3.Error:
        return {}


def status() -> dict:
    meta = _read_meta(db_path())
    return {
        "available": bool(meta.get("rows")),
        "listId": meta.get("list_id", ""),
        "source": meta.get("source", ""),
        "builtAt": meta.get("built_at", ""),
        "rows": int(meta.get("rows") or 0),
    }


def _get(url: str, timeout: float = DOWNLOAD_TIMEOUT) -> requests.Response:
    r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
    r.raise_for_status()
    return r


def _download() -> tuple[bytes, str, str]:
    """Return (zip bytes, list id, source). Raises if no source answered."""
    errors: list[str] = []
    mirror = config.TRANCO_MIRROR_URL
    if mirror:
        try:
            meta = _get(f"{mirror}/v1/meta", timeout=20).json()
            data = _get(f"{mirror}/v1/top-1m.csv.zip").content
            return data, str(meta.get("listId", "")), mirror
        except (requests.RequestException, ValueError) as err:
            errors.append(f"mirror: {err}")
    try:
        list_id = ""
        try:
            list_id = _get(f"{TRANCO_DIRECT}/top-1m-id", timeout=20).text.strip()[:20]
        except requests.RequestException:
            pass
        data = _get(f"{TRANCO_DIRECT}/top-1m.csv.zip").content
        return data, list_id, TRANCO_DIRECT
    except requests.RequestException as err:
        errors.append(f"tranco-list.eu: {err}")
    raise RuntimeError("Could not download the Tranco list (" + "; ".join(errors) + ")")


def build_index(zip_bytes: bytes, list_id: str, source: str, dest: Path | None = None) -> int:
    """Unpack a Tranco zip into a fresh SQLite file and swap it in atomically."""
    dest = dest or db_path()
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        names = [n for n in zf.namelist() if n.lower().endswith(".csv")]
        if not names:
            raise ValueError("Tranco zip holds no CSV")
        text = zf.read(names[0]).decode("utf-8", errors="replace")

    rows: list[tuple[str, int]] = []
    for rec in csv.reader(io.StringIO(text)):
        if len(rec) < 2 or not rec[0].strip().isdigit():
            continue
        rows.append((rec[1].strip().lower(), int(rec[0])))
    if len(rows) < 10_000:  # a real list has a million; anything tiny is a broken download
        raise ValueError(f"Tranco CSV has only {len(rows)} rows")

    tmp = dest.with_suffix(".building")
    tmp.unlink(missing_ok=True)
    # `with sqlite3.connect()` only commits; without closing() the file stays open and Windows
    # refuses the rename below.
    with closing(sqlite3.connect(tmp)) as conn, conn:
        conn.execute("CREATE TABLE ranks (domain TEXT PRIMARY KEY, rank INTEGER NOT NULL) WITHOUT ROWID")
        conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
        # A domain listed twice keeps its better rank.
        conn.executemany("INSERT OR IGNORE INTO ranks VALUES (?, ?)", sorted(rows, key=lambda r: r[1]))
        conn.executemany(
            "INSERT INTO meta VALUES (?, ?)",
            [
                ("list_id", list_id),
                ("source", source),
                ("built_at", datetime.now(timezone.utc).isoformat(timespec="seconds")),
                ("built_epoch", str(int(time.time()))),
                ("rows", str(len(rows))),
            ],
        )
    tmp.replace(dest)
    return len(rows)


def ensure_index(max_age: float = MAX_AGE_SECONDS) -> bool:
    """Make sure a usable index exists, refreshing it once it is `max_age` old.

    Returns True if lookups will work, whether from a fresh index or a stale one kept
    because the refresh failed.
    """
    with _lock:
        path = db_path()
        meta = _read_meta(path)
        have = bool(meta.get("rows"))
        age = time.time() - float(meta.get("built_epoch") or 0)
        if have and age < max_age:
            return True
        try:
            data, list_id, source = _download()
            if have and list_id and list_id == meta.get("list_id"):
                # Same list as before: just restart the clock.
                with closing(sqlite3.connect(path)) as conn, conn:
                    conn.execute("UPDATE meta SET value=? WHERE key='built_epoch'", (str(int(time.time())),))
                return True
            n = build_index(data, list_id, source, path)
            log.info("Tranco index built: %s rows, list %s from %s", n, list_id, source)
            return True
        except Exception as err:  # noqa: BLE001 — a stale index beats none
            log.warning("Tranco refresh failed: %s", err)
            return have


def warm_in_background() -> None:
    """Start building or refreshing the index without waiting, for example while the
    Space writes the article."""
    global _warm_thread
    if _warm_thread and _warm_thread.is_alive():
        return
    _warm_thread = threading.Thread(target=ensure_index, name="tranco-warm", daemon=True)
    _warm_thread.start()


def registrable(host: str) -> str:
    """`blog.example.co.uk` -> `example.co.uk`, while `someone.github.io` stays as it is.

    Private suffixes count as suffixes here. Otherwise every blog on a shared platform
    would inherit the platform's rank: github.io and blogspot.com are both on the list,
    and a random user's site under them should not pass as an established domain.
    """
    ext = _EXTRACT(host)
    return f"{ext.domain}.{ext.suffix}".lower() if ext.domain and ext.suffix else ""


def _candidates(host: str) -> list[str]:
    """`a.blog.example.co.uk` -> [a.blog.example.co.uk, blog.example.co.uk, example.co.uk].

    The host is tried first, then each parent, stopping at the registrable domain. The
    default Tranco list is mostly pay-level domains but does include some subdomains.
    """
    host = host.strip().lower().rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    base = registrable(host)
    if not base:
        return []
    labels = host.split(".")
    out = []
    for i in range(len(labels)):
        name = ".".join(labels[i:])
        out.append(name)
        if name == base:
            break
    return out


def ranks(hosts: list[str]) -> dict[str, int]:
    """Map each host to its best Tranco rank. Hosts not on the list are left out."""
    path = db_path()
    if not path.exists():
        return {}
    out: dict[str, int] = {}
    with closing(sqlite3.connect(path)) as conn, conn:
        for host in dict.fromkeys(hosts):
            for name in _candidates(host):
                row = conn.execute("SELECT rank FROM ranks WHERE domain=?", (name,)).fetchone()
                if row:
                    out[host] = int(row[0])
                    break
    return out


def rank(host: str) -> int | None:
    return ranks([host]).get(host)
