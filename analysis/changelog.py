"""Changelog: CHANGELOG.md from the curated docs/data/changelog.json, and the git log for the site.

  python analysis/changelog.py --md    rewrites CHANGELOG.md at the repository root
  python analysis/changelog.py --git   writes docs/data/changelog_git.json: recent commits (data
                                       commits left out) and the dated open data snapshots (tags
                                       data-YYYY-MM-DD). Run by the Pages workflow on a full clone;
                                       the file is not committed.

docs/changelog.html shows both: the curated entries first, then the commit log.
Standard library only.
"""
import json
import subprocess
import sys
from collections import OrderedDict
from datetime import date

from series import DATA

ROOT = DATA.parent.parent
SITE = "https://julesvntr.github.io/comtrack/"
TYPES = OrderedDict([("new", "New"), ("improved", "Improved"), ("fixed", "Fixed")])


def load():
    return json.loads((DATA / "changelog.json").read_text(encoding="utf-8"))["entries"]


def render_md(entries):
    lines = ["# Changelog", "",
             "Modules added, method changes and corrections that move a published figure, newest first.",
             f"Also on the site: [{SITE}changelog.html]({SITE}changelog.html). Each weekly data run is listed on",
             f"[{SITE}status.html]({SITE}status.html).", "",
             "<!-- Generated from docs/data/changelog.json by analysis/changelog.py --md. Edit the JSON, not this file. -->", ""]
    days = OrderedDict()
    for e in entries:
        days.setdefault(e["date"], []).append(e)
    for day, items in days.items():
        lines += [f"## {date.fromisoformat(day):%-d %B %Y}", ""]
        for t, label in TYPES.items():
            group = [e for e in items if e["type"] == t]
            if not group:
                continue
            lines += [f"### {label}", ""]
            lines += [f"- **[{e['title']}]({SITE}{e['link']})**. {e['text']}" for e in group]
            lines.append("")
    return "\n".join(lines)


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout


def git_log(limit=150):
    commits = []
    for line in git("log", "--no-merges", f"-n{limit * 3}", "--format=%H%x09%cI%x09%s").splitlines():
        sha, when, subject = line.split("\t", 2)
        if subject.startswith("data:"):  # weekly and monthly data commits: see the status page
            continue
        commits.append({"sha": sha[:7], "date": when[:10], "subject": subject})
        if len(commits) == limit:
            break
    snapshots = []
    for line in git("tag", "-l", "data-*", "--sort=-creatordate", "--format=%(refname:short)%09%(creatordate:short)").splitlines():
        tag, when = line.split("\t")
        snapshots.append({"tag": tag, "date": when})
    return {"commits": commits, "snapshots": snapshots,
            "total_commits": int(git("rev-list", "--count", "HEAD").strip())}


def main(argv):
    if "--md" in argv:
        (ROOT / "CHANGELOG.md").write_text(render_md(load()), encoding="utf-8")
        print("[changelog] CHANGELOG.md written")
    if "--git" in argv:
        doc = git_log()
        (DATA / "changelog_git.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"[changelog] {len(doc['commits'])} commits, {len(doc['snapshots'])} data snapshots")


if __name__ == "__main__":
    main(sys.argv[1:])
