"""Helpers shared by the analysis scripts: paths, calendar, weekly transits, small statistics."""
import csv
import json
import math
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "docs" / "data"
CRISIS_START = "2026-03-01"  # Hormuz closure: first day visible transits collapse (strikes of 28 February)


def d(s):
    return date.fromisoformat(s)


def week_end(day):
    """Friday closing the week of the given day (EIA convention)."""
    return day + timedelta(days=(4 - day.weekday()) % 7)


def monday(day):
    return day - timedelta(days=day.weekday())


def chokepoint_names():
    """{id: name} from docs/data/chokepoints.json, in file order."""
    js = json.loads((DATA / "chokepoints.json").read_text(encoding="utf-8"))
    return {c["id"]: c["name"] for c in js["chokepoints"]}


def weekly_transits(path=None, week=week_end, how="mean"):
    """Daily PortWatch tanker transits -> {chokepoint: {week: mean or sum}}, complete weeks only."""
    path = Path(path or DATA / "portwatch.csv")
    if not path.exists():
        return {}
    acc = defaultdict(lambda: defaultdict(list))
    with path.open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["n_tanker"]:
                acc[r["chokepoint"]][week(d(r["date"]))].append(float(r["n_tanker"]))
    agg = (lambda v: sum(v) / len(v)) if how == "mean" else sum
    return {cp: {w: agg(v) for w, v in ws.items() if len(v) == 7} for cp, ws in acc.items()}


def rnd(x, k=3):
    """Round, mapping None, NaN and infinities to None (JSON null)."""
    if x is None:
        return None
    x = float(x)
    return round(x, k) if math.isfinite(x) else None


def mean(v):
    return sum(v) / len(v) if v else None


def pearson(x, y):
    n = len(x)
    if n < 3:
        return None
    mx, my = sum(x) / n, sum(y) / n
    sxx = sum((a - mx) ** 2 for a in x)
    syy = sum((b - my) ** 2 for b in y)
    if sxx == 0 or syy == 0:
        return None
    return sum((a - mx) * (b - my) for a, b in zip(x, y, strict=True)) / math.sqrt(sxx * syy)
