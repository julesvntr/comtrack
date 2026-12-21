"""The sitemap lists every indexable page once, and only pages that exist."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "analysis"))
import sitemap  # noqa: E402


def test_generated_sitemap_covers_every_page():
    rels = sitemap.pages()
    assert rels[0] == "index.html"
    assert "404.html" not in rels
    assert len(rels) == len(set(rels))
    for rel in rels:
        assert (sitemap.DOCS / rel).exists(), rel
    briefs = sorted(p.name for p in (sitemap.DOCS / "brief").glob("2*.html"))
    assert {f"brief/{b}" for b in briefs} <= set(rels)


def test_urls_match_the_canonical_links():
    for rel in sitemap.pages():
        if not rel.endswith(".html"):
            continue
        html = (sitemap.DOCS / rel).read_text(encoding="utf-8")
        canon = re.search(r'rel="canonical" href="([^"]+)"', html)
        assert canon, f"{rel}: no canonical link"
        assert canon.group(1) == sitemap.url(rel), rel


def test_committed_sitemap_points_to_existing_pages():
    """The committed copy is a fallback: the Pages build regenerates it, so a brief added by the
    weekly collection may be missing here, but every URL it lists must still exist."""
    text = (sitemap.DOCS / "sitemap.xml").read_text(encoding="utf-8")
    locs = re.findall(r"<loc>([^<]+)</loc>", text)
    assert len(locs) == len(set(locs))
    assert set(locs) <= {sitemap.url(r) for r in sitemap.pages()}


def test_render_leaves_out_missing_dates():
    out = sitemap.render([("https://example.org/a", "2026-12-01"), ("https://example.org/b", None)])
    assert "<lastmod>2026-12-01</lastmod>" in out
    assert out.count("<lastmod>") == 1
