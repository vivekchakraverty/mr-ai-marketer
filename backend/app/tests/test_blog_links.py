"""Blog Writer link placement: budget, Tranco gating, anchors, internal links, .docx.

No network and no model download: search, sitemaps and the Tranco download are
monkeypatched, and the embedder runs its word-overlap backend.
"""
import io
import re
import zipfile

import pytest
from docx import Document

from app import config
from app.services import blog_links, docx_links, tranco

ARTICLE = """# How to price a SaaS product

Pricing a SaaS product starts with understanding the value metric your customers care about most and how they buy.

## Value-based pricing

Value-based pricing ties the price of your subscription to the measurable value customers receive from the software every month.

| Plan | Price |
|------|-------|
| Basic | $10 |

## Free trials and freemium

A free trial lets prospects test the product before paying, while a freemium plan keeps a limited version free forever for everyone.

Churn rate and customer lifetime value tell you whether your pricing strategy actually works once customers start paying for it.

## Pricing pages

A clear pricing page with three tiers and an annual discount helps visitors compare plans and choose the right subscription quickly.

```
code block that should never get a link in it at all whatsoever ok
```
"""


@pytest.fixture
def lexical(monkeypatch):
    monkeypatch.setattr(blog_links.Embedder, "_local_failed", True)
    monkeypatch.setattr(blog_links.Embedder, "_local_model", None)
    return blog_links.Embedder("")


@pytest.fixture
def tranco_db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    rows = "\n".join(f"{i},filler{i}.com" for i in range(1, 12_000))
    rows += "\n12000,wikipedia.org\n12001,profitwell.com\n12002,github.io\n12003,docs.example.co.uk\n12004,example.co.uk"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("top-1m.csv", rows)
    tranco.build_index(buf.getvalue(), "TEST1", "test")
    return tmp_path


def test_outbound_budget_scales_2_to_4_per_thousand():
    assert blog_links.outbound_budget(1000) == (2, 3, 4)
    assert blog_links.outbound_budget(1200) == (2, 4, 5)
    assert blog_links.outbound_budget(2000) == (4, 6, 8)
    assert blog_links.outbound_budget(400) == (2, 2, 2)  # short posts still get two


def test_tranco_lookup_handles_subdomains_and_private_suffixes(tranco_db):
    assert tranco.rank("en.wikipedia.org") == 12000
    assert tranco.rank("www.profitwell.com") == 12001
    assert tranco.rank("docs.example.co.uk") == 12003  # listed subdomain wins over parent
    assert tranco.rank("blog.example.co.uk") == 12004
    # someone's github.io site must not inherit github.io's rank
    assert tranco.rank("randomuser.github.io") is None
    assert tranco.status()["listId"] == "TEST1"


def test_tranco_rejects_a_tiny_download(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("top-1m.csv", "1,google.com\n")
    with pytest.raises(ValueError):
        tranco.build_index(buf.getvalue(), "X", "test")


def test_stale_index_survives_a_failed_refresh(tranco_db, monkeypatch):
    monkeypatch.setattr(tranco, "_download", lambda: (_ for _ in ()).throw(RuntimeError("offline")))
    assert tranco.ensure_index(max_age=0) is True
    assert tranco.rank("profitwell.com") == 12001


def test_linkable_blocks_skip_headings_tables_and_code():
    blocks = blog_links.linkable_blocks(ARTICLE)
    texts = [b.text for b in blocks]
    assert all(not t.startswith(("#", "|")) for t in texts)
    assert not any("code block" in t for t in texts)
    assert len(blocks) == 5


def test_anchor_phrases_stay_out_of_existing_links_and_code():
    line = "Read the [pricing guide](https://x.com/a) and `value metric` before setting annual subscription prices."
    phrases = [p.text for p in blog_links.anchor_phrases(line)]
    assert "annual subscription prices" in phrases
    assert not any("pricing guide" in p or "value metric" in p for p in phrases)
    assert not any(p.split()[0].lower() in blog_links.STOPWORDS for p in phrases)


def _cands():
    return [
        blog_links.Candidate("https://en.wikipedia.org/wiki/Freemium", "Freemium",
                             "Freemium is a pricing strategy where a basic product is free and premium features cost money"),
        blog_links.Candidate("https://www.profitwell.com/recur/all/value-based-pricing", "Value-based pricing guide",
                             "Value based pricing sets subscription price on the value customers receive"),
        blog_links.Candidate("https://wikipedia.org/wiki/Churn_rate", "Churn rate",
                             "Churn rate measures customers lost; customer lifetime value"),  # same domain as #1
        blog_links.Candidate("https://example.com/cats", "Cute cats", "pictures of kittens sleeping"),
    ]


def test_add_links_places_relevant_outbound_and_internal_links(lexical, tranco_db, monkeypatch):
    monkeypatch.setattr(tranco, "ensure_index", lambda *a, **k: True)

    def fake_gather(queries, own_host, notes):
        kept = []
        ranked = tranco.ranks([c.host for c in _cands()])
        for c in _cands():
            if c.host in ranked:
                c.rank = ranked[c.host]
                kept.append(c)
        return kept

    monkeypatch.setattr(blog_links, "gather_outbound", fake_gather)
    monkeypatch.setattr(blog_links, "gather_internal", lambda site: [
        blog_links.Candidate("https://mysite.com/blog/pricing-page-examples", "Pricing page examples with three tiers"),
        blog_links.Candidate("https://mysite.com/blog/reduce-churn", "How to reduce churn rate and raise customer lifetime value"),
        blog_links.Candidate("https://mysite.com/blog/dog-food", "Best dog food brands"),
    ])

    res = blog_links.add_links(ARTICLE, topic="How to price a SaaS product", primary_keyword="saas pricing strategy",
                               site_url="mysite.com", verify_links=False, embedder=lexical, rerank=False)
    out = [link for link in res.links if link.kind == "outbound"]
    internal = [link for link in res.links if link.kind == "internal"]

    assert 2 <= len(out) <= 4, (res.notes, res.links)
    assert len({link.domain for link in out}) == len(out)  # one link per domain
    assert all(link.trancoRank for link in out)
    assert not any("cats" in link.url for link in res.links)
    assert 2 <= len(internal) <= 3
    assert not any("dog-food" in link.url for link in internal)

    for link in res.links:
        assert f"[{link.anchor}]({link.url})" in res.markdown
    # headings, the table and the code block are untouched
    assert "## Value-based pricing\n" in res.markdown
    assert "| Basic | $10 |" in res.markdown
    assert "code block that should never get a link" in res.markdown
    # no two links in one paragraph
    for line in res.markdown.splitlines():
        assert len(re.findall(r"\]\(https?://", line)) <= 1


def test_add_links_without_site_or_tranco_explains_itself(lexical, monkeypatch):
    monkeypatch.setattr(tranco, "ensure_index", lambda *a, **k: False)
    res = blog_links.add_links(ARTICLE, topic="SaaS pricing", verify_links=False, embedder=lexical, rerank=False)
    assert res.markdown == ARTICLE
    assert any("Tranco" in n for n in res.notes)
    assert any("website" in n for n in res.notes)


def test_docx_hyperlinks_wrap_the_anchor(tmp_path):
    path = tmp_path / "blog.docx"
    doc = Document()
    doc.add_paragraph("Value-based pricing ties the price to customer value.")
    doc.save(path)
    missed = docx_links.add_hyperlinks(path, [("customer value", "https://example.com/v"), ("not here", "https://x.y")])
    assert missed == ["not here"]
    doc = Document(path)
    xml = doc.paragraphs[0]._p.xml
    assert "w:hyperlink" in xml
    assert doc.paragraphs[0].text == "Value-based pricing ties the price to customer value."
    rels = [r.target_ref for r in doc.part.rels.values() if r.is_external]
    assert "https://example.com/v" in rels


def test_generate_endpoint_returns_linked_markdown_and_saves_it(tmp_path, monkeypatch):
    from app import db
    from app.routers import blog_writer

    db.init_db()
    monkeypatch.setattr(config, "OUTPUTS_DIR", tmp_path / "outputs")
    docx_src = tmp_path / "space.docx"
    d = Document()
    for line in ARTICLE.splitlines():
        d.add_paragraph(line)
    d.save(docx_src)

    class FakeClient:
        def predict(self, **kwargs):
            return "Done", ARTICLE, [], str(docx_src)

    monkeypatch.setattr(blog_writer, "_get_client", lambda: FakeClient())
    monkeypatch.setattr(tranco, "warm_in_background", lambda: None)
    link = blog_links.PlacedLink("outbound", "https://en.wikipedia.org/wiki/Freemium", "freemium plan",
                                 "Freemium", "wikipedia.org", 0.7, 12000)

    def fake_add_links(markdown, **kwargs):
        assert kwargs["site_url"] == "mysite.com"
        return blog_links.LinkResult(markdown.replace("freemium plan", f"[freemium plan]({link.url})"),
                                     [link], ["note"], 119, "test")

    monkeypatch.setattr(blog_links, "add_links", fake_add_links)
    res = blog_writer.generate_blog(blog_writer.GenerateBlogRequest(topic="SaaS pricing", hfToken="hf_x", siteUrl="mysite.com"))

    assert "[freemium plan](https://en.wikipedia.org/wiki/Freemium)" in res.markdown
    assert res.links[0].trancoRank == 12000 and res.linkNotes[0] == "note"
    assert db.get_item(res.libraryId)["content"] == res.markdown
    xml = "".join(p._p.xml for p in Document(res.docxPath).paragraphs)
    assert "w:hyperlink" in xml


def test_keyword_like_anchors_are_recognised_across_inflections():
    assert blog_links._keyword_like("Fine-tuning small language models", ["fine-tune small language models"])
    assert blog_links._keyword_like("small models", ["fine-tune small language models"])  # only keyword words
    assert not blog_links._keyword_like("adapter layers", ["fine-tune small language models"])


def test_reranker_veto_blocks_a_false_friend(lexical, monkeypatch):
    class Veto(blog_links.Reranker):
        def accepts(self, page, paragraph):
            return "kittens" not in page

    lines = ARTICLE.splitlines()
    blocks = blog_links.linkable_blocks(ARTICLE)
    cands = [blog_links.Candidate("https://x.org/kittens", "Value-based pricing kittens", "value based pricing subscription kittens", 100)]
    placed = blog_links._place(lexical, lines, blocks, cands, kind="outbound", target=1, minimum=1, used_lines=set(),
                               topic_text="pricing", avoid_anchor=[], verify=False, reranker=Veto())
    assert placed == []
