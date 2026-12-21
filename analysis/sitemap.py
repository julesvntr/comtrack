"""Sitemap: docs/sitemap.xml from the pages that exist, with last-modified dates from the git log.

  python analysis/sitemap.py

Lists every indexable page of docs/ (the 404 page is left out), each weekly brief and the research
note PDF. lastmod is the date of the latest commit that touched the page; pages that draw their
figures from docs/data at load time also count the latest data commit, so a weekly collection
moves their date. Run by the Pages workflow on a full clone, so new briefs are listed as soon as
they are published; the committed copy is a fallback. Without git, lastmod is left out.
Google ignores changefreq and priority, so they are not written. Standard library only.
"""
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
SITE = "https://julesvntr.github.io/comtrack/"
EXCLUDED = {"404.html"}
# Pages whose text is fixed when written: their date is their own last commit.
STATIC = ("brief/", "research/")


def pages(docs=DOCS):
    """Site-relative paths of the indexable pages, home page first."""
    found = [p.relative_to(docs).as_posix() for p in docs.glob("*.html") if p.name not in EXCLUDED]
    found += [p.relative_to(docs).as_posix() for p in docs.glob("research/*.html")]
    found += [p.relative_to(docs).as_posix() for p in docs.glob("research/*.pdf")]
    found += [p.relative_to(docs).as_posix() for p in docs.glob("brief/*.html")]
    order = {"index.html": 0, "brief/index.html": 2}
    return sorted(found, key=lambda r: (order.get(r, 1 if r.startswith("research/") else 3 if r.startswith("brief/2") else 1.5), r))


def url(rel):
    """Canonical URL: directory indexes end with a slash, as in the pages' canonical links."""
    if rel == "index.html":
        return SITE
    if rel.endswith("/index.html"):
        return SITE + rel[: -len("index.html")]
    return SITE + rel


def last_commit(*paths):
    """ISO date (YYYY-MM-DD) of the latest commit touching any of the paths, or None."""
    try:
        out = subprocess.run(["git", "log", "-1", "--format=%cs", "--", *paths], cwd=ROOT,
                             capture_output=True, text=True, timeout=30, check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return out or None


def lastmod(rel):
    page = f"docs/{rel}"
    if rel.startswith(STATIC) and rel != "brief/index.html":
        return last_commit(page)
    return last_commit(page, "docs/data")


def render(entries):
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for loc, mod in entries:
        lines.append(f"  <url><loc>{loc}</loc>" + (f"<lastmod>{mod}</lastmod>" if mod else "") + "</url>")
    lines.append("</urlset>")
    return "\n".join(lines) + "\n"


def main():
    entries = [(url(r), lastmod(r)) for r in pages()]
    (DOCS / "sitemap.xml").write_text(render(entries), encoding="utf-8")
    print(f"sitemap.xml: {len(entries)} URLs, {sum(1 for _, m in entries if m)} with lastmod")


if __name__ == "__main__":
    main()
