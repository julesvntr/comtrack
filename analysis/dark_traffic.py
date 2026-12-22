"""Dark tanker traffic: AIS-visible transits (IMF PortWatch) against published estimates.

PortWatch counts tankers whose AIS transponder is seen crossing a chokepoint. Since March 2026 most
tankers crossing Hormuz do so with AIS off, ship-to-ship transfers in the Gulf of Oman or under naval
escort, so the visible count collapses while barrels keep moving. This script puts the two side by side.

Inputs
- docs/data/portwatch.csv: daily tanker transits per chokepoint (IMF PortWatch).
- docs/data/dark_estimates.csv: curated, sourced public estimates (Kpler, Vortexa, IEA, EIA, Windward...),
  one row per published figure. Updated by hand when a new figure is published.
- docs/data/gfw_sar.json (optional): monthly satellite radar (Sentinel-1) vessel detections from Global
  Fishing Watch, split into detections matched to an AIS track and unmatched ("dark") detections.

Method, for each published estimate
1. Estimated share of pre-war traffic = value / prewar_value, both from the same source and scope. When a
   source publishes no pre-war level, the EIA level (20.9 mb/d, H1 2025) is used and flagged. A published
   share of transits is used as is.
2. Implied tanker transits per day = estimated share x PortWatch pre-war baseline (mean daily tanker
   transits over the 12 months before the shock). This converts every figure into PortWatch's own unit.
3. Visible transits per day = PortWatch mean over the estimate's own period.
4. Dark transits per day = implied - visible; dark share = 1 - visible / implied (floored at 0).

Caveat built into the output: a volume share converted into transits assumes an unchanged cargo per
transit. Ship-to-ship shuttles and fully laden VLCCs break that assumption, which is why Kpler's count
of tanker crossings (9 a day in mid-November, 18% of pre-war) sits well below its volume estimate (55%).
Only aggregates are written; no vessel position or identity.
"""
import csv
import json
from collections import defaultdict
from datetime import UTC, datetime, timedelta

from series import DATA, chokepoint_names, d, rnd

COMMON_PREWAR_MBD = 20.9   # EIA, crude and products through Hormuz, H1 2025
MIN_DAYS = 3               # minimum PortWatch days inside a period to compute the visible count
BASELINES = {              # 12 months before the shock that the estimates are measured against
    "hormuz": ("2025-03-01", "2026-02-27", "12 months before the strikes of 28 February 2026"),
    "bab_el_mandeb": ("2023-01-01", "2023-11-30", "January to November 2023, before the Houthi attacks"),
}
KIND = {  # metric -> how the figure is read
    "oil_mbd": "volume estimate",
    "tanker_transits_per_day": "transit estimate",
    "transit_share": "transit estimate",
    "ais_tanker_transits_per_day": "other AIS count",
    "ais_transit_share": "other AIS count",
}


def load_portwatch(path=DATA / "portwatch.csv"):
    out = defaultdict(dict)
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["n_tanker"] not in ("", None):
                out[r["chokepoint"]][d(r["date"])] = float(r["n_tanker"])
    return out


def load_estimates(path=DATA / "dark_estimates.csv"):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def mean_between(series, start, end):
    """Mean of daily values in [start, end] and the number of days found."""
    vals = [v for day, v in series.items() if start <= day <= end]
    return (sum(vals) / len(vals) if vals else None), len(vals)


def estimated_share(row):
    """Share of pre-war traffic implied by a published figure, and whether a common reference was used."""
    value = float(row["value"])
    if row["metric"] in ("transit_share", "ais_transit_share"):
        return value, False
    if row["prewar_value"]:
        return value / float(row["prewar_value"]), False
    if row["metric"] == "oil_mbd":
        return value / COMMON_PREWAR_MBD, True
    return None, False


def assess(row, series, baseline):
    share, common = estimated_share(row)
    start, end = d(row["period_start"]), d(row["period_end"])
    visible, n = mean_between(series, start, end)
    if n < MIN_DAYS:
        visible = None
    implied = share * baseline if share is not None and baseline else None
    out = {
        "period_start": row["period_start"], "period_end": row["period_end"], "source": row["source"],
        "metric": row["metric"], "kind": KIND.get(row["metric"], row["metric"]),
        "value": float(row["value"]), "prewar_value": float(row["prewar_value"]) if row["prewar_value"] else None,
        "prewar_basis": row["prewar_basis"], "common_reference": common, "scope": row["scope"],
        "reported_via": row["reported_via"], "note": row["note"],
        "estimated_share": rnd(share, 3), "implied_per_day": rnd(implied, 1),
        "visible_per_day": rnd(visible, 2), "visible_days": n,
        "visible_share": rnd(visible / baseline, 3) if visible is not None and baseline else None,
        "dark_per_day": None, "dark_share": None,
    }
    if implied and visible is not None and out["kind"] != "other AIS count":
        out["dark_per_day"] = rnd(max(implied - visible, 0.0), 1)
        out["dark_share"] = rnd(max(1 - visible / implied, 0.0), 3)
    return out


def monthly(series, since):
    sums = defaultdict(list)
    for day, v in series.items():
        if day >= since:
            sums[day.strftime("%Y-%m")].append(v)
    return [[m, rnd(sum(v) / len(v), 2), len(v)] for m, v in sorted(sums.items())]


def summarize(items):
    """Headline: latest volume and transit estimates, and the range of dark shares over the last 60 days."""
    est = [e for e in items if e["kind"] != "other AIS count" and e["implied_per_day"] is not None]
    if not est:
        return None
    last_end = max(d(e["period_end"]) for e in est)
    recent = [e for e in est if d(e["period_end"]) >= last_end - timedelta(days=60)]
    # The share needs a visible count: after PortWatch stops, its window ends at the last estimate that has one
    seen = [e for e in est if e["dark_share"] is not None]
    share_end = max((d(e["period_end"]) for e in seen), default=None)
    shares = [e["dark_share"] for e in seen if d(e["period_end"]) >= share_end - timedelta(days=60)]
    implied = [e["implied_per_day"] for e in recent]
    latest = {}
    for kind in ("volume estimate", "transit estimate"):
        cands = [e for e in est if e["kind"] == kind]
        if cands:
            latest[kind] = max(cands, key=lambda e: (e["period_end"], e["source"]))
    return {
        "window_end": last_end.isoformat(), "share_window_end": share_end and share_end.isoformat(), "n_recent": len(recent),
        "implied_min": min(implied), "implied_max": max(implied),
        "dark_share_min": min(shares) if shares else None, "dark_share_max": max(shares) if shares else None,
        "latest": latest,
    }


def sar_summary(sar, today):
    """Radar check: share of unmatched detections before the shock against the last three complete months."""
    if not sar:
        return None
    out = {}
    current = today.strftime("%Y-%m")
    for cp, area in (sar.get("areas") or {}).items():
        b0, b1, label = BASELINES.get(cp, BASELINES["hormuz"])
        rows = [r for r in area.get("months", []) if r["month"] < current and r["matched"] + r["unmatched"] > 0]
        base = [r for r in rows if b0[:7] <= r["month"] <= b1[:7]]
        if cp == "bab_el_mandeb":   # no pre-Houthi radar data in the window: compare with the year before the Hormuz war
            base, label = [r for r in rows if "2025-03" <= r["month"] <= "2026-02"], "12 months before 28 February 2026"
        recent = rows[-3:]

        def share(rs):
            m, u = sum(r["matched"] for r in rs), sum(r["unmatched"] for r in rs)
            return rnd(u / (m + u), 3) if m + u else None

        def per_month(rs, key):
            return rnd(sum(r[key] for r in rs) / len(rs), 0) if rs else None

        out[cp] = {
            "baseline_label": label, "baseline_months": len(base),
            "baseline_dark_share": share(base), "recent_dark_share": share(recent),
            "recent_months": [r["month"] for r in recent],
            "baseline_unmatched_per_month": per_month(base, "unmatched"),
            "recent_unmatched_per_month": per_month(recent, "unmatched"),
            "baseline_matched_per_month": per_month(base, "matched"),
            "recent_matched_per_month": per_month(recent, "matched"),
        }
    return out


def build(pw, estimates, sar=None, today=None):
    now = today or datetime.now(UTC)
    out = {"generated_at": now.isoformat(timespec="seconds"),
           "common_prewar_mbd": COMMON_PREWAR_MBD, "chokepoints": {}, "sar": sar, "sar_summary": sar_summary(sar, now)}
    names = chokepoint_names()
    for cp, (b0, b1, label) in BASELINES.items():
        series = pw.get(cp, {})
        baseline, nb = mean_between(series, d(b0), d(b1))
        items = sorted((assess(r, series, baseline) for r in estimates if r["chokepoint"] == cp),
                       key=lambda e: (e["period_end"], e["source"]))
        days = sorted(series)
        last7 = mean_between(series, days[-1] - timedelta(days=6), days[-1])[0] if days else None
        out["chokepoints"][cp] = {
            "name": names[cp], "baseline_period": [b0, b1], "baseline_label": label,
            "baseline_per_day": rnd(baseline, 2), "baseline_days": nb,
            "last_date": days[-1].isoformat() if days else None, "visible_last7": rnd(last7, 2),
            "monthly_visible": monthly(series, d(b0)), "estimates": items, "summary": summarize(items),
        }
    return out


def main():
    pw = load_portwatch()
    sar_path = DATA / "gfw_sar.json"
    sar = json.loads(sar_path.read_text(encoding="utf-8")) if sar_path.exists() else None
    out = build(pw, load_estimates(), sar)
    (DATA / "dark_traffic.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    h = out["chokepoints"]["hormuz"]
    s = h["summary"] or {}
    print(f"[dark] Hormuz: visible {h['visible_last7']}/day (7 d to {h['last_date']}), "
          f"implied {s.get('implied_min')}-{s.get('implied_max')}/day, "
          f"dark share {s.get('dark_share_min')}-{s.get('dark_share_max')}")


if __name__ == "__main__":
    main()
