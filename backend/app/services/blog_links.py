"""Add relevant outbound and internal links to a generated blog article.

Outbound links
  * Budget: 2-4 links per 1,000 words, aiming for 3. A 1,200-word article gets 2-5,
    usually 4.
  * Candidates: web search results for the topic, the keywords and the article's own
    section headings, plus Wikipedia. Brave Search is used when BRAVE_SEARCH_API_KEY is
    set; otherwise DuckDuckGo's HTML page.
  * A candidate must be on the Tranco top-1M list (services/tranco.py), must not be the
    user's own site, must not be social or user-generated content, and must answer.
    Only one link per domain.

Internal links
  * 2-3 links, taken from the user's own site: its sitemap(s), its WordPress REST API
    or its RSS feed. Skipped, with a note, when no website was given.

Relevance
  Paragraphs, candidates and anchor phrases are embedded with BAAI/bge-small-en-v1.5,
  a 33M-parameter model. It is already a dependency through sentence-transformers and
  runs locally for free. If it can't load, the same model is called through the Hugging
  Face Inference API with the user's token. If that fails too, a plain word-overlap
  score is used. Each candidate is matched to the paragraph it fits best, the anchor
  text is the phrase in that paragraph closest to the target page, and a link is only
  placed when the score clears a threshold. Fewer good links beat a quota met with poor
  ones, so outbound links can fall below 2 when nothing relevant clears the bar.
"""
from __future__ import annotations

import concurrent.futures as futures
import logging
import math
import os
import re
import threading
from dataclasses import asdict, dataclass, field
from urllib.parse import parse_qs, unquote, urlparse
from xml.etree import ElementTree

import numpy as np
import requests
from bs4 import BeautifulSoup

from . import public_research, tranco

log = logging.getLogger(__name__)

EMBED_MODEL = "BAAI/bge-small-en-v1.5"
# bge v1.5's instruction for short-query -> passage retrieval. A page title is the query
# and a paragraph the passage. Without it, bge scores almost any same-field pair
# 0.6-0.7, so a generic post from the same site can outscore the one that fits.
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
# Final check on every link: a 22M-parameter cross-encoder that reads the page and the
# paragraph together. Embeddings put "your brand voice evolves" next to a page about
# multilingual voice agents (0.70); the cross-encoder scores that pair -10.5, against
# -1 to -6 for real matches. It only vetoes, so a missing model costs nothing.
RERANK_MODEL = "cross-encoder/ms-marco-MiniLM-L6-v2"
RERANK_MIN = -8.0
USER_AGENT = "MrAIMarketer-BlogLinks/1.0 (desktop app; link checker)"

OUT_PER_1000 = (2, 3, 4)  # min, target, max outbound links per 1,000 words
INTERNAL_RANGE = (2, 3)  # min, max internal links
MIN_PARAGRAPH_WORDS = 12
MAX_SEARCH_QUERIES = 5
MAX_SITE_PAGES = 400

# Hosts that are not a good outbound citation, even though they rank high: social
# networks, user-generated Q&A, search engines and link shorteners.
BLOCKED_DOMAINS = {
    "facebook.com", "instagram.com", "twitter.com", "x.com", "tiktok.com", "pinterest.com",
    "reddit.com", "quora.com", "linkedin.com", "youtube.com", "youtu.be", "threads.net",
    "google.com", "bing.com", "duckduckgo.com", "yahoo.com", "baidu.com", "yandex.ru",
    "bit.ly", "t.co", "tinyurl.com", "amazon.com", "ebay.com", "aliexpress.com", "alibaba.com",
    "temu.com", "walmart.com", "etsy.com",
    "scribd.com", "slideshare.net", "issuu.com",
}
SKIP_EXTENSIONS = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".zip", ".mp4", ".mp3", ".xml", ".json")
SKIP_INTERNAL_PATH = re.compile(
    r"/(tag|tags|category|categories|author|authors|page|feed|wp-content|wp-admin|cart|checkout|"
    r"my-account|login|search|privacy|privacy-policy|terms|cookie|cookies)(/|$)",
    re.I,
)

STOPWORDS = set(
    """a an the and or but if then so of to in on at by for with from into onto over under about as is are
    was were be been being it its this that these those there their they them we our you your he she his her
    i me my not no can could should would will may might must do does did done have has had having than too
    very just also more most such which who whom whose what when where why how all any each both few other
    some own same only up down out off again further once here s t don now while because although though
    since whether between through during without within across among until unless whereas yet like via
    one ones get gets got make makes made way ways thing things lot lots really many much even still""".split()
)


# --------------------------------------------------------------------------- results


@dataclass
class PlacedLink:
    kind: str  # "outbound" | "internal"
    url: str
    anchor: str
    title: str
    domain: str
    score: float
    trancoRank: int | None = None


@dataclass
class LinkResult:
    markdown: str
    links: list[PlacedLink] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    wordCount: int = 0
    relevanceModel: str = ""

    def as_dict(self) -> dict:
        d = asdict(self)
        d["links"] = [asdict(link) for link in self.links]
        return d


@dataclass
class Candidate:
    url: str
    title: str
    snippet: str = ""
    rank: int | None = None

    @property
    def host(self) -> str:
        return (urlparse(self.url).hostname or "").lower()

    @property
    def text(self) -> str:
        return f"{self.title}. {self.snippet}".strip(". ")

    @property
    def is_homepage(self) -> bool:
        return urlparse(self.url).path.strip("/") == ""


# --------------------------------------------------------------------------- embeddings


class Reranker:
    _model = None
    _failed = False
    _lock = threading.Lock()

    def __init__(self) -> None:
        self._cache: dict[tuple[str, str], float] = {}

    @classmethod
    def _load(cls):
        if cls._model is None and not cls._failed:
            with cls._lock:
                if cls._model is None and not cls._failed:
                    try:
                        from sentence_transformers import CrossEncoder

                        cls._model = CrossEncoder(RERANK_MODEL)
                    except Exception as err:  # noqa: BLE001
                        log.warning("Reranker unavailable, links are gated on embeddings alone: %s", err)
                        cls._failed = True
        return cls._model

    @property
    def available(self) -> bool:
        return self._load() is not None

    def accepts(self, page: str, paragraph: str) -> bool:
        model = self._load()
        if model is None:
            return True
        key = (page, paragraph)
        if key not in self._cache:
            self._cache[key] = float(model.predict([(page, paragraph)])[0])
        return self._cache[key] >= RERANK_MIN


def _stem(word: str) -> str:
    for suffix in ("ing", "ed", "es", "s", "e"):
        if len(word) > len(suffix) + 2 and word.endswith(suffix):
            return word[: -len(suffix)]
    return word


def _tokens(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9][a-z0-9'\-]*", text.lower())
    return [w[:-1] if len(w) > 4 and w.endswith("s") else w for w in words if w not in STOPWORDS]


class Embedder:
    """Unit-vector embeddings: local bge-small, then the HF Inference API, then word overlap.

    Each backend has its own score scale, so the thresholds live here too.
    """

    _local_model = None
    _local_failed = False
    _local_lock = threading.Lock()

    def __init__(self, hf_token: str = ""):
        self.hf_token = hf_token.strip()
        self.name = ""
        self._vocab: dict[str, int] = {}

    # thresholds: (outbound, internal, floor-for-minimum)
    @property
    def thresholds(self) -> tuple[float, float, float]:
        if self.name == "lexical":
            return 0.10, 0.08, 0.06
        # Calibrated on real search results and a real site's sitemap, scored as
        # 0.7 x best paragraph (with QUERY_PREFIX) + 0.3 x topic. Pages that match the
        # article scored 0.72-0.82; tangential ones scored 0.57-0.70. The floor applies
        # only while reaching the minimum of 2 links, and keeps that minimum on-topic too.
        return 0.72, 0.72, 0.68

    @classmethod
    def _load_local(cls):
        if cls._local_model is None and not cls._local_failed:
            with cls._local_lock:
                if cls._local_model is None and not cls._local_failed:
                    try:
                        from sentence_transformers import SentenceTransformer

                        cls._local_model = SentenceTransformer(EMBED_MODEL)
                    except Exception as err:  # noqa: BLE001 — fall through to the next backend
                        log.warning("Local embedding model unavailable: %s", err)
                        cls._local_failed = True
        return cls._local_model

    def _normalize(self, vecs: np.ndarray) -> np.ndarray:
        vecs = np.asarray(vecs, dtype=np.float32)
        if vecs.ndim == 3:  # token-level output: mean-pool
            vecs = vecs.mean(axis=1)
        norms = np.linalg.norm(vecs, axis=1, keepdims=True)
        norms[norms == 0] = 1
        return vecs / norms

    def _lexical(self, texts: list[str]) -> np.ndarray:
        rows = []
        for t in texts:
            counts: dict[int, float] = {}
            for tok in _tokens(t):
                idx = self._vocab.setdefault(tok, len(self._vocab))
                counts[idx] = counts.get(idx, 0) + 1
            rows.append(counts)
        mat = np.zeros((len(texts), max(len(self._vocab), 1)), dtype=np.float32)
        for i, counts in enumerate(rows):
            for j, c in counts.items():
                mat[i, j] = 1 + math.log(c)
        return mat

    def embed(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, 1), dtype=np.float32)
        if self.name in ("", "local"):
            model = self._load_local()
            if model is not None:
                self.name = "local"
                return self._normalize(model.encode(texts, batch_size=32, show_progress_bar=False))
        if self.name in ("", "hf-api") and self.hf_token:
            try:
                from huggingface_hub import InferenceClient

                client = InferenceClient(api_key=self.hf_token, timeout=60)
                out = []
                for i in range(0, len(texts), 64):
                    out.append(np.asarray(client.feature_extraction(texts[i : i + 64], model=EMBED_MODEL)))
                self.name = "hf-api"
                return self._normalize(np.concatenate(out))
            except Exception as err:  # noqa: BLE001
                log.warning("HF embedding API failed, using word overlap: %s", err)
        self.name = "lexical"
        return self._normalize(self._lexical(texts))

    def similarity(self, a: list[str], b: list[str], query: bool = False) -> np.ndarray:
        """Cosine matrix [len(a), len(b)], embedding both sides with the same backend.

        `query=True` marks `a` as short queries searched against passages `b`."""
        if self.name == "lexical" or (not self.name and self._load_local() is None and not self.hf_token):
            self.name = "lexical"
            ea, eb = self._lexical(a), self._lexical(b)
            width = max(ea.shape[1], eb.shape[1])
            ea = np.pad(ea, ((0, 0), (0, width - ea.shape[1])))
            eb = np.pad(eb, ((0, 0), (0, width - eb.shape[1])))
            return self._normalize(ea) @ self._normalize(eb).T
        ea = self.embed([QUERY_PREFIX + t for t in a] if query else a)
        eb = self.embed(b)
        if self.name == "lexical":  # a backend failed between the two calls
            return self.similarity(a, b)
        return ea @ eb.T


# --------------------------------------------------------------------------- markdown


_FENCE = re.compile(r"^\s*(```|~~~)")
_SKIP_LINE = re.compile(r"^\s*(#{1,6}\s|\||!\[|<|>?\s*$|-{3,}\s*$|\*{3,}\s*$|_{3,}\s*$)")
_LIST_PREFIX = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(?:\[[ xX]\]\s+)?")
# Spans an anchor may not overlap: existing links/images, inline code, bare URLs, HTML.
_PROTECTED = re.compile(r"!?\[[^\]]*\]\([^)]*\)|`[^`]*`|https?://\S+|<[^>]+>|\[[^\]]*\]")
_MD_LINK = re.compile(r"(?<!!)\[([^\]]+)\]\((https?://[^)\s]+)[^)]*\)")


@dataclass
class Block:
    line_no: int
    text: str  # plain text, for scoring


def _plain(line: str) -> str:
    line = _LIST_PREFIX.sub("", line)
    line = _MD_LINK.sub(r"\1", line)
    line = re.sub(r"[*_`]", "", line)
    return line.strip()


def linkable_blocks(markdown: str) -> list[Block]:
    """Body paragraphs and list items long enough to carry a link. Headings, tables,
    code, images and HTML are never touched."""
    blocks = []
    in_fence = False
    for i, line in enumerate(markdown.splitlines()):
        if _FENCE.match(line):
            in_fence = not in_fence
            continue
        if in_fence or _SKIP_LINE.match(line):
            continue
        text = _plain(line)
        if len(text.split()) >= MIN_PARAGRAPH_WORDS:
            blocks.append(Block(i, text))
    return blocks


def count_words(markdown: str) -> int:
    text = re.sub(r"```.*?```", " ", markdown, flags=re.S)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
    text = _MD_LINK.sub(r"\1", text)
    return len(re.findall(r"[A-Za-z0-9][A-Za-z0-9'’\-]*", text))


def headings(markdown: str, level: int = 2) -> list[str]:
    pat = re.compile(rf"^{'#' * level}\s+(.+?)\s*#*\s*$")
    return [re.sub(r"[*_`]", "", m.group(1)) for line in markdown.splitlines() if (m := pat.match(line))]


def existing_links(markdown: str) -> list[str]:
    return [m.group(2) for m in _MD_LINK.finditer(markdown)]


def outbound_budget(words: int) -> tuple[int, int, int]:
    k = max(words, 1) / 1000
    lo, mid, hi = (max(1, round(n * k)) for n in OUT_PER_1000)
    lo = max(2, lo)
    hi = max(lo, hi)
    return lo, min(max(mid, lo), hi), hi


@dataclass
class Phrase:
    start: int
    end: int
    text: str


def anchor_phrases(line: str, min_words: int = 2, max_words: int = 6) -> list[Phrase]:
    """Candidate anchors in a raw markdown line: runs of 2-6 words inside one clause,
    outside any protected span, not starting or ending on a stopword."""
    protected = [m.span() for m in _PROTECTED.finditer(line)]
    lead = _LIST_PREFIX.match(line)
    if lead:
        protected.append((0, lead.end()))
    words = [m for m in re.finditer(r"[A-Za-z0-9][A-Za-z0-9'’\-]*", line)]
    out: list[Phrase] = []
    for i in range(len(words)):
        for n in range(min_words, max_words + 1):
            j = i + n - 1
            if j >= len(words):
                break
            start, end = words[i].start(), words[j].end()
            between = line[start:end]
            if re.search(r"[.,;:!?()\"“”\[\]*_`|]", between):
                break  # crossed a clause boundary or markdown; longer runs will too
            if any(s < end and start < e for s, e in protected):
                continue
            first, last = words[i].group().lower(), words[j].group().lower()
            if first in STOPWORDS or last in STOPWORDS:
                continue
            out.append(Phrase(start, end, between))
    return out


def insert_link(line: str, phrase: Phrase, url: str) -> str:
    return f"{line[: phrase.start]}[{phrase.text}]({url}){line[phrase.end :]}"


# --------------------------------------------------------------------------- outbound candidates


def _search_brave(query: str, key: str) -> list[Candidate]:
    r = requests.get(
        "https://api.search.brave.com/res/v1/web/search",
        params={"q": query, "count": 10},
        headers={"X-Subscription-Token": key, "Accept": "application/json"},
        timeout=15,
    )
    r.raise_for_status()
    return [
        Candidate(x.get("url", ""), x.get("title", ""), re.sub(r"<[^>]+>", "", x.get("description", "")))
        for x in r.json().get("web", {}).get("results", [])
    ]


def _search_ddg(query: str) -> list[Candidate]:
    response = public_research.get("https://html.duckduckgo.com/html/", params={"q": query})
    soup = BeautifulSoup(response.text[:400_000], "html.parser")
    out = []
    for node in soup.select(".result")[:12]:
        a = node.select_one(".result__a")
        if not a:
            continue
        url = a.get("href", "")
        if url.startswith("//"):
            url = "https:" + url
        if "duckduckgo.com/l/" in url:
            url = unquote(parse_qs(urlparse(url).query).get("uddg", [""])[0])
        if "duckduckgo.com/y.js" in url:  # ads
            continue
        snip = node.select_one(".result__snippet")
        out.append(Candidate(url, a.get_text(" ", strip=True), snip.get_text(" ", strip=True) if snip else ""))
    return out


def _search_wikipedia(query: str) -> list[Candidate]:
    r = public_research.get(
        "https://en.wikipedia.org/w/api.php",
        params={"action": "query", "list": "search", "srsearch": query, "format": "json", "srlimit": 3},
    )
    out = []
    for hit in r.json().get("query", {}).get("search", []):
        title = hit.get("title", "")
        snippet = re.sub(r"<[^>]+>", "", hit.get("snippet", ""))
        out.append(Candidate("https://en.wikipedia.org/wiki/" + title.replace(" ", "_"), title, snippet))
    return out


def search_queries(topic: str, primary: str, secondary: str, markdown: str) -> list[str]:
    qs = [primary or topic, topic, secondary]
    base = primary or topic
    for h in headings(markdown)[:6]:
        if not re.search(r"\b(conclusion|faq|frequently asked|introduction|summary|final thoughts)\b", h, re.I):
            qs.append(f"{base} {h}" if base.lower() not in h.lower() else h)
    seen, out = set(), []
    for q in qs:
        q = " ".join((q or "").split())[:120]
        if q and q.lower() not in seen:
            seen.add(q.lower())
            out.append(q)
    return out[:MAX_SEARCH_QUERIES]


def gather_outbound(queries: list[str], own_host: str, notes: list[str]) -> list[Candidate]:
    brave = os.environ.get("BRAVE_SEARCH_API_KEY", "").strip()
    found: list[Candidate] = []
    failures = 0
    for q in queries:
        try:
            found += _search_brave(q, brave) if brave else _search_ddg(q)
        except Exception as err:  # noqa: BLE001 — one failed query shouldn't sink the rest
            failures += 1
            log.info("search failed for %r: %s", q, err)
    wiki_ok = False
    for q in queries[:2]:
        try:
            found += _search_wikipedia(q)
            wiki_ok = True
        except Exception as err:  # noqa: BLE001
            log.info("wikipedia search failed for %r: %s", q, err)
    if failures == len(queries):
        notes.append(
            "Web search didn't answer, so outbound links come from Wikipedia only."
            if wiki_ok else "Neither web search nor Wikipedia answered (offline?), so no outbound links were added."
        )

    own = tranco.registrable(own_host) if own_host else ""
    seen: set[str] = set()
    clean: list[Candidate] = []
    for c in found:
        p = urlparse(c.url)
        if p.scheme not in ("http", "https") or not c.host or c.url in seen:
            continue
        if p.path.lower().endswith(SKIP_EXTENSIONS):
            continue
        base = tranco.registrable(c.host)
        if not base or base in BLOCKED_DOMAINS or (own and base == own):
            continue
        seen.add(c.url)
        clean.append(c)

    ranked = tranco.ranks([c.host for c in clean])
    kept = []
    for c in clean:
        if c.host in ranked:
            c.rank = ranked[c.host]
            kept.append(c)
    return kept


def url_is_live(url: str) -> bool:
    """Cheap liveness check. Bot walls (401/403/429) count as alive: the page exists and
    a reader's browser will get it."""
    try:
        host = urlparse(url).hostname or ""
        if not public_research._public_host(host):
            return False
        headers = {"User-Agent": USER_AGENT}
        r = requests.head(url, headers=headers, timeout=8, allow_redirects=True)
        if r.status_code in (405, 501) or r.status_code >= 500:
            r = requests.get(url, headers=headers, timeout=10, allow_redirects=True, stream=True)
            r.close()
        return r.status_code < 400 or r.status_code in (401, 403, 429)
    except requests.RequestException:
        return False


# --------------------------------------------------------------------------- internal candidates


def _site_get(url: str, timeout: float = 12) -> requests.Response | None:
    try:
        if not public_research._public_host(urlparse(url).hostname or ""):
            return None
        r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout, allow_redirects=True)
        return r if r.status_code == 200 else None
    except requests.RequestException:
        return None


def _slug_title(url: str) -> str:
    slug = urlparse(url).path.rstrip("/").rsplit("/", 1)[-1]
    slug = re.sub(r"\.(html?|php|aspx?)$", "", slug)
    return re.sub(r"[-_]+", " ", unquote(slug)).strip().capitalize()


def _parse_sitemap(xml: bytes) -> tuple[list[str], list[str]]:
    """Return (page urls, child sitemap urls)."""
    try:
        root = ElementTree.fromstring(xml)
    except ElementTree.ParseError:
        return [], []
    locs = [el.text.strip() for el in root.iter() if el.tag.endswith("loc") and el.text]
    if root.tag.endswith("sitemapindex"):
        return [], locs
    return locs, []


def normalize_site(site_url: str) -> str:
    site_url = (site_url or "").strip()
    if not site_url:
        return ""
    if not re.match(r"^https?://", site_url, re.I):
        site_url = "https://" + site_url
    p = urlparse(site_url)
    return f"{p.scheme}://{p.netloc}" if p.netloc else ""


def gather_internal(site: str) -> list[Candidate]:
    """Pages of the user's own site, with titles where the site exposes them."""
    pages: dict[str, str] = {}

    # 1. WordPress REST API gives real titles and excerpts.
    r = _site_get(f"{site}/wp-json/wp/v2/posts?per_page=100&_fields=link,title,excerpt")
    if r is not None:
        try:
            for post in r.json():
                title = BeautifulSoup(post.get("title", {}).get("rendered", ""), "html.parser").get_text(" ", strip=True)
                excerpt = BeautifulSoup(post.get("excerpt", {}).get("rendered", ""), "html.parser").get_text(" ", strip=True)
                if post.get("link"):
                    pages[post["link"]] = f"{title}||{excerpt[:300]}"
        except ValueError:
            pass

    # 2. Sitemaps: robots.txt first, then the usual locations; one level of index.
    if len(pages) < 20:
        maps: list[str] = []
        robots = _site_get(f"{site}/robots.txt", timeout=8)
        if robots is not None:
            maps += re.findall(r"(?im)^\s*sitemap:\s*(\S+)", robots.text)
        maps += [f"{site}/sitemap.xml", f"{site}/sitemap_index.xml", f"{site}/wp-sitemap.xml"]
        seen_maps: set[str] = set()
        queue = list(dict.fromkeys(maps))
        while queue and len(seen_maps) < 8 and len(pages) < MAX_SITE_PAGES:
            sm = queue.pop(0)
            if sm in seen_maps:
                continue
            seen_maps.add(sm)
            resp = _site_get(sm)
            if resp is None:
                continue
            urls, children = _parse_sitemap(resp.content)
            # Post and page sitemaps first; image/video/tag sitemaps are no use here.
            children = [c for c in children if not re.search(r"(image|video|tag|category|author)", c, re.I)]
            children.sort(key=lambda c: 0 if re.search(r"post|blog|article|page", c, re.I) else 1)
            queue = children + queue
            for u in urls:
                pages.setdefault(u, "")

    # 3. RSS as a last resort.
    if not pages:
        for feed in (f"{site}/feed", f"{site}/rss.xml", f"{site}/feed.xml", f"{site}/index.xml"):
            resp = _site_get(feed)
            if resp is None:
                continue
            soup = BeautifulSoup(resp.content, "xml")
            for item in soup.find_all(["item", "entry"]):
                link = item.find("link")
                href = (link.get("href") or link.get_text(strip=True)) if link else ""
                title = item.find("title").get_text(" ", strip=True) if item.find("title") else ""
                if href:
                    pages[href] = title
            if pages:
                break

    site_host = urlparse(site).hostname or ""
    own = tranco.registrable(site_host) or site_host
    out = []
    for url, meta in list(pages.items())[: MAX_SITE_PAGES * 2]:
        p = urlparse(url)
        if (tranco.registrable(p.hostname or "") or p.hostname) != own:
            continue
        if not p.path.strip("/") or SKIP_INTERNAL_PATH.search(p.path) or p.path.lower().endswith(SKIP_EXTENSIONS):
            continue
        title, _, excerpt = meta.partition("||")
        out.append(Candidate(url, title or _slug_title(url), excerpt))
        if len(out) >= MAX_SITE_PAGES:
            break
    return out


ENRICH_TOP = 12
INTERNAL_MIN_Z = 1.5


def _page_meta(url: str) -> tuple[str, str]:
    """A page's real title and description. Sitemap slugs ("lora-fast") say too little."""
    r = _site_get(url, timeout=8)
    if r is None or "html" not in r.headers.get("Content-Type", "text/html"):
        return "", ""
    soup = BeautifulSoup(r.text[:300_000], "html.parser")

    def meta(*names: str) -> str:
        for n in names:
            tag = soup.find("meta", attrs={"property": n}) or soup.find("meta", attrs={"name": n})
            if tag and tag.get("content"):
                return " ".join(str(tag["content"]).split())
        return ""

    title = meta("og:title") or (soup.title.get_text(" ", strip=True) if soup.title else "")
    return title[:160], meta("description", "og:description")[:300]


def shortlist_internal(embedder: Embedder, pages: list[Candidate], blocks: list[Block]) -> list[Candidate]:
    """Narrow a whole site to the pages worth linking from this article.

    Two things a fixed threshold can't do:
      * Relative gating. Everything on a single-topic site scores alike against an
        article in that field, so on a site with 20+ pages a page must stand clearly
        above the site's typical score (z >= 1.5), not just clear a number.
      * Real metadata. The survivors' titles and descriptions are fetched and replace
        slug-derived titles before the final scoring.
    """
    if not pages:
        return []
    best = embedder.similarity([p.text for p in pages], [b.text for b in blocks], query=True).max(axis=1)
    order = [int(i) for i in np.argsort(-best)]
    if len(pages) >= 20 and embedder.name != "lexical":
        med, sd = float(np.median(best)), float(best.std()) or 1e-6
        order = [i for i in order if (best[i] - med) / sd >= INTERNAL_MIN_Z]
    top = [pages[i] for i in order[:ENRICH_TOP]]
    with futures.ThreadPoolExecutor(max_workers=6) as pool:
        for cand, (title, desc) in zip(top, pool.map(lambda c: _page_meta(c.url), top)):
            if title:
                cand.title = title
            if desc:
                cand.snippet = desc
    return top


# --------------------------------------------------------------------------- placement


def _keyword_like(phrase: str, keywords: list[str]) -> bool:
    """True when a phrase is essentially one of the article's own keywords, inflections
    included ("Fine-tuning small language models" ~ "fine-tune small language models")."""
    pt = {_stem(t) for t in _tokens(phrase)}
    for kw in keywords:
        kt = {_stem(t) for t in _tokens(kw)}
        # Most of the keyword, or nothing but keyword words ("small models").
        if kt and (len(pt & kt) / len(kt) >= 0.6 or (pt and pt <= kt)):
            return True
    return False


def _choose_anchor(embedder: Embedder, line: str, cand: Candidate, avoid: list[str], used: set[str]) -> Phrase | None:
    phrases = [p for p in anchor_phrases(line) if p.text.lower() not in used]
    if not phrases:
        return None
    phrases = phrases[:220]
    sims = embedder.similarity([p.text for p in phrases], [cand.text], query=True)[:, 0]
    cand_tokens = set(_tokens(cand.text))
    avoid_l = [a.lower() for a in avoid if a]
    best, best_score = None, -1.0
    for p, s in zip(phrases, sims):
        toks = _tokens(p.text)
        overlap = len(set(toks) & cand_tokens) / max(len(toks), 1)
        n = len(p.text.split())
        length_pref = {2: 0.0, 3: 0.03, 4: 0.03, 5: 0.01}.get(n, -0.02)
        score = float(s) + 0.15 * overlap + length_pref
        if avoid_l and _keyword_like(p.text, avoid_l):
            score -= 0.25  # keep the article's own keyword as anchor text for your own pages
        if score > best_score:
            best, best_score = p, score
    return best


def _place(
    embedder: Embedder,
    lines: list[str],
    blocks: list[Block],
    cands: list[Candidate],
    *,
    kind: str,
    target: int,
    minimum: int,
    used_lines: set[int],
    topic_text: str,
    avoid_anchor: list[str],
    verify: bool,
    reranker: Reranker | None = None,
    used_anchors: set[str] | None = None,
) -> list[PlacedLink]:
    used_anchors = used_anchors if used_anchors is not None else set()
    if not cands or not blocks or target <= 0:
        return []
    para_sim = embedder.similarity([c.text for c in cands], [b.text for b in blocks], query=True)
    topic_sim = embedder.similarity([c.text for c in cands], [topic_text])[:, 0]
    # Read after scoring: which backend answered decides the scale.
    t_out, t_in, floor = embedder.thresholds
    threshold = t_out if kind == "outbound" else t_in

    pairs = []
    for ci, c in enumerate(cands):
        bonus = 0.0
        if c.rank:  # small nudge toward more established sites: +0.03 at rank 1, ~0 at 1M
            bonus += 0.03 * max(0.0, 1 - math.log10(c.rank) / 6)
        if c.is_homepage:
            bonus -= 0.04
        for bi in range(len(blocks)):
            score = 0.7 * float(para_sim[ci, bi]) + 0.3 * float(topic_sim[ci]) + bonus
            pairs.append((score, ci, bi))
    pairs.sort(reverse=True)

    live: dict[str, bool] = {}
    if verify:
        top = []
        for _, ci, _ in pairs:
            if ci not in top:
                top.append(ci)
            if len(top) >= target * 3:
                break
        with futures.ThreadPoolExecutor(max_workers=8) as pool:
            for ci, ok in zip(top, pool.map(lambda i: url_is_live(cands[i].url), top)):
                live[cands[ci].url] = ok

    placed: list[PlacedLink] = []
    used_cands: set[int] = set()
    used_domains: set[str] = set()
    for score, ci, bi in pairs:
        if len(placed) >= target:
            break
        bar = threshold if len(placed) >= minimum else floor
        if score < bar:
            break
        c, b = cands[ci], blocks[bi]
        domain = tranco.registrable(c.host) or c.host
        if ci in used_cands or b.line_no in used_lines:
            continue
        if kind == "outbound" and domain in used_domains:
            continue
        if any(abs(b.line_no - u) <= 1 for u in used_lines):
            continue  # keep links apart: never in adjacent paragraphs
        if verify and not live.get(c.url, False):
            continue
        if reranker is not None and not reranker.accepts(c.text, b.text):
            continue
        phrase = _choose_anchor(embedder, lines[b.line_no], c, avoid_anchor, used_anchors)
        if phrase is None:
            continue
        used_anchors.add(phrase.text.lower())
        lines[b.line_no] = insert_link(lines[b.line_no], phrase, c.url)
        used_lines.add(b.line_no)
        used_cands.add(ci)
        used_domains.add(domain)
        placed.append(PlacedLink(kind, c.url, phrase.text, c.title, domain, round(score, 3), c.rank))
    return placed


def add_links(
    markdown: str,
    *,
    topic: str,
    primary_keyword: str = "",
    secondary_keyword: str = "",
    site_url: str = "",
    hf_token: str = "",
    verify_links: bool = True,
    embedder: Embedder | None = None,
    rerank: bool = True,
) -> LinkResult:
    """Return the article with outbound and internal links placed, plus a report.

    Never raises for a network or model problem: the worst case is the original
    markdown back, with notes saying why links are missing.
    """
    result = LinkResult(markdown=markdown, wordCount=count_words(markdown))
    notes = result.notes
    embedder = embedder or Embedder(hf_token)
    reranker = Reranker() if rerank else None
    used_anchors: set[str] = set()
    lines = markdown.splitlines()
    blocks = linkable_blocks(markdown)
    if not blocks:
        notes.append("No body paragraphs long enough to carry a link.")
        return result

    topic_text = " ".join(x for x in (topic, primary_keyword, secondary_keyword) if x)
    site = normalize_site(site_url)
    site_host = urlparse(site).hostname or ""
    used_lines = {i for i, line in enumerate(lines) if _MD_LINK.search(line)}

    # ---- outbound
    lo, mid, hi = outbound_budget(result.wordCount)
    already = [u for u in existing_links(markdown) if (urlparse(u).hostname or "") and
               tranco.registrable(urlparse(u).hostname or "") != tranco.registrable(site_host or "-")]
    ranked_existing = tranco.ranks([urlparse(u).hostname or "" for u in already])
    have = len(ranked_existing)
    target = max(0, mid - have)
    minimum = max(0, lo - have)
    if target:
        if not tranco.ensure_index():
            notes.append("The Tranco list isn't available yet (no download has succeeded), so no outbound links were added.")
        else:
            cands = gather_outbound(search_queries(topic, primary_keyword, secondary_keyword, markdown), site_host, notes)
            if not cands:
                notes.append("No search result was on a Tranco top-1M domain, so no outbound links were added.")
            placed = _place(
                embedder, lines, blocks, cands, kind="outbound", target=target, minimum=minimum,
                used_lines=used_lines, topic_text=topic_text,
                avoid_anchor=[primary_keyword, secondary_keyword], verify=verify_links,
                reranker=reranker, used_anchors=used_anchors,
            )
            result.links += placed
            if cands and len(placed) < minimum:
                notes.append(
                    f"Only {len(placed)} outbound link(s) were relevant enough to place "
                    f"(budget {lo}-{hi} for {result.wordCount} words)."
                )
    elif have:
        notes.append(f"The article already cites {have} Tranco-listed site(s); no more outbound links were needed.")

    # ---- internal
    if not site:
        notes.append("Add your website to get 2-3 internal links to your own pages.")
    else:
        pages = gather_internal(site)
        shortlist = shortlist_internal(embedder, pages, blocks)
        if pages and not shortlist:
            notes.append(f"None of the {len(pages)} pages found on {site_host} stood out as relevant to this article.")
        elif not pages:
            notes.append(f"Couldn't read a sitemap, WordPress API or RSS feed on {site_host}, so no internal links were added.")
        else:
            placed = _place(
                embedder, lines, blocks, shortlist, kind="internal", target=INTERNAL_RANGE[1], minimum=INTERNAL_RANGE[0],
                used_lines=used_lines, topic_text=topic_text,
                avoid_anchor=[], verify=False, reranker=reranker, used_anchors=used_anchors,
            )
            result.links += placed
            if len(placed) < INTERNAL_RANGE[0]:
                notes.append(f"Only {len(placed)} page(s) on {site_host} were relevant enough to link to.")

    result.relevanceModel = {"local": f"{EMBED_MODEL} (local)", "hf-api": f"{EMBED_MODEL} (HF Inference API)"}.get(
        embedder.name, "word overlap (embedding model unavailable)"
    )
    if reranker is not None and result.links and reranker.available:
        result.relevanceModel += f", checked by {RERANK_MODEL}"
    trailing = "\n" if markdown.endswith("\n") else ""
    result.markdown = "\n".join(lines) + trailing
    return result
