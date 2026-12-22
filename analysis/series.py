"""Helpers shared by the analysis scripts: paths, calendar, weekly transits, small statistics."""
import csv
import json
import math
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "docs" / "data"
CRISIS_START = "2026-03-01"  # Hormuz closure: first day visible transits collapse (strikes of 28 February)

# The one rule for a source of transits that stops. PortWatch publishes every Tuesday, so its last day is at most
# two weeks old on a Monday run: beyond PAUSE_DAYS the transits count as paused. data_status.py passes the rule on
# to the pages (status/weekly.json, "transits"), which apply it to the reader's date (assets/site.js).
PAUSE_DAYS = 21
# Banner of portwatch.imf.org read on 22 December 2026: "Updates will be temporarily suspended from early 2027 to
# facilitate the transition to a new AIS data provider". Transits whose last day falls in this window (last day
# published when the banner was read, end of the first quarter) stopped for that reason; any other stop is unexplained.
ANNOUNCED_PAUSE = ("2026-12-13", "2027-03-31")


def d(s):
    return date.fromisoformat(s)


def week_end(day):
    """Friday closing the week of the given day (EIA convention)."""
    return day + timedelta(days=(4 - day.weekday()) % 7)


def monday(day):
    return day - timedelta(days=day.weekday())


def transits_paused(last_day, today=None):
    """True when the last day of transits (ISO string or date) is more than PAUSE_DAYS old."""
    if not last_day:
        return False
    today = today or datetime.now(UTC).date()
    return (today - date.fromisoformat(str(last_day))).days > PAUSE_DAYS


def pause_announced(last_day):
    """True when transits that stop on this day stop as IMF PortWatch had announced."""
    return bool(last_day) and ANNOUNCED_PAUSE[0] <= str(last_day) <= ANNOUNCED_PAUSE[1]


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
