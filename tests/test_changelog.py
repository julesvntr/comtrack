import json
import re
from pathlib import Path

import changelog

ROOT = Path(__file__).resolve().parent.parent


def test_changelog_md_matches_json():
    """CHANGELOG.md is generated: run python analysis/changelog.py --md after editing changelog.json."""
    assert (ROOT / "CHANGELOG.md").read_text(encoding="utf-8") == changelog.render_md(changelog.load())


def test_entries_are_valid():
    entries = changelog.load()
    dates = [e["date"] for e in entries]
    assert dates == sorted(dates, reverse=True), "newest first"
    for e in entries:
        assert set(e) == {"date", "type", "title", "link", "text"}, e["title"]
        assert e["type"] in changelog.TYPES
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", e["date"])
        target = ROOT / "docs" / e["link"]
        assert target.exists() or (target / "index.html").exists(), e["link"]
        assert "—" not in e["text"] + e["title"]


def test_git_log_reads_this_repository():
    doc = changelog.git_log(limit=5)
    assert 0 < len(doc["commits"]) <= 5
    assert not any(c["subject"].startswith("data:") for c in doc["commits"])
    json.dumps(doc)
