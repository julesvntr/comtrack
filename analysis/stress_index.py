"""Chokepoint Stress Index (CSI): one weekly number for how strained seaborne oil supply is.

Inputs (all in docs/data/): portwatch.csv (daily tanker transits, IMF PortWatch),
gdelt_daily_history.csv (weekly incidents, GDELT), eia.json (Brent), stress_config.json (parameters).
Outputs: docs/data/stress_index.json, read by the site, and docs/data/transits_weekly.json (weekly tankers and
their normal at the seven chokepoints, for the ledger chart of the home page).

For each chokepoint and week (Monday to Sunday):
  flow gap    F = max(0, 1 - X / B), X = tanker transits of the week, B = median of the last 52 *calm*
              weeks (|gap| below 25 %). The baseline does not learn from disrupted weeks, so a closed
              strait stays stressed until traffic returns instead of becoming the new normal.
  incidents   I = clip((ln((s + 1) / (m + 1)) - ln 2) / (ln 10 - ln 2), 0, 1), s = severity-weighted
              incidents of the week, m = max(floor, median of the last 52 calm weeks): nothing below twice
              the normal (press noise), full score at ten times the normal.
  score       S = 100 * (2/3 F + 1/3 I)
Global index = average of S weighted by the oil that crosses each chokepoint (EIA, 2023).

Every value uses only data available at that week (expanding windows, no look-ahead), so the history
is what the index would have shown live. Standard library only.
"""
import csv
import json
import math
import statistics
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import series
from series import DATA, chokepoint_names, monday, pearson

NAMES = chokepoint_names()  # {id: name}, also used by weekly_brief.py


def rnd(x, k=1):
    return series.rnd(x, k)


def load_config():
    return json.loads((DATA / "stress_config.json").read_text(encoding="utf-8"))


def load_transits(path=None):
    """Weekly tanker transits per chokepoint (Monday to Sunday sums); only complete weeks."""
    return series.weekly_transits(path, week=monday, how="sum")


def load_incidents(cfg, path=None):
    """Weekly severity points per chokepoint, or {} if the history file is missing."""
    path = path or DATA / "gdelt_daily_history.csv"
    if not Path(path).exists():
        return {}
    pts = cfg["severity_points"]
    out = defaultdict(dict)
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            out[r["chokepoint"]][date.fromisoformat(r["week"])] = sum(float(r[c]) * p for c, p in pts.items())
    return dict(out)


def load_brent(path=None):
    js = json.loads(Path(path or DATA / "eia.json").read_text(encoding="utf-8"))
    for s in js["series"]:
        if s["id"] == "brent":
            # EIA weeks end on Friday: map each to its Monday
            return {monday(date.fromisoformat(p[0])): p[1] for p in s["points"]}
    return {}


def flow_gaps(weekly, cfg):
    """{week: (gap, transits, baseline)} with a calm-only rolling median baseline."""
    calm, out = [], {}
    band, n, warm = cfg["flow_calm_band"], cfg["baseline_weeks"], cfg["min_history_weeks"]
    for w in sorted(weekly):
        x = weekly[w]
        if len(calm) < warm:
            calm.append(x)
            continue
        b = statistics.median(calm[-n:])
        g = 1 - x / b if b > 0 else 0.0
        out[w] = (g, x, b)
        if abs(g) < band:
            calm.append(x)
    return out


def incident_pressure(weekly, cfg):
    """{week: (I in [0, 1], points, baseline)} against the median of calm weeks."""
    calm, out = [], {}
    n, warm = cfg["baseline_weeks"], cfg["min_history_weeks"]
    lim_calm, floor = math.log(cfg["incident_calm_ratio"]), cfg["incident_floor"]
    dead, full = math.log(cfg["incident_dead_ratio"]), math.log(cfg["incident_full_ratio"])
    for w in sorted(weekly):
        s = weekly[w]
        if len(calm) < warm:
            calm.append(s)
            continue
        m = max(floor, statistics.median(calm[-n:]))
        r = math.log((s + 1) / (m + 1))
        out[w] = (min(1.0, max(0.0, (r - dead) / (full - dead))), s, m)
        if r < lim_calm:
            calm.append(s)
    return out


def build_scores(transits, incidents, cfg):
    """Per chokepoint and week: F, I, S. A chokepoint without incident data gets I = 0 (flagged)."""
    fw, iw = cfg["flow_weight"], cfg["incident_weight"]
    res = {}
    for cp in cfg["weights_mbd"]:
        fg = flow_gaps(transits.get(cp, {}), cfg)
        ip = incident_pressure(incidents.get(cp, {}), cfg) if incidents else {}
        rows = {}
        for w, (g, x, b) in fg.items():
            f = min(1.0, max(0.0, g))
            i, s, m = ip.get(w, (None, None, None))
            score = 100 * (fw * f + iw * (i or 0.0))
            rows[w] = {"F": f, "gap": g, "x": x, "b": b, "I": i, "pts": s, "m": m, "S": score}
        res[cp] = rows
    return res


def aggregate(scores, cfg, key="S", weights=None):
    """Weighted mean over chokepoints that have a value that week (weights renormalised)."""
    weights = weights or cfg["weights_mbd"]
    weeks = sorted(set().union(*[set(v) for v in scores.values()]))
    out = {}
    for w in weeks:
        num = den = 0.0
        for cp, wt in weights.items():
            r = scores.get(cp, {}).get(w)
            if r is not None:
                num += wt * r[key]
                den += wt
        if den >= 0.8 * sum(weights.values()):  # at least 80 % of the weight observed
            out[w] = num / den
    return out


def diversion(transits, cfg):
    cp = cfg["diversion_route"]
    return {w: -g for w, (g, x, b) in flow_gaps(transits.get(cp, {}), cfg).items()}


# --- validation ------------------------------------------------------------------------------


def episodes(scores, csi, brent, cfg):
    out = []
    for ep in cfg["episodes"]:
        a, b = date.fromisoformat(ep["start"]), date.fromisoformat(ep["end"])
        pre = [csi[w] for w in csi if a - timedelta(weeks=8) <= w < a]
        win = [w for w in csi if a <= w <= b]
        if not win:
            out.append({**ep, "covered": False})
            continue
        peak_w = max(win, key=lambda w: csi[w])
        cps = {}
        for cp in ep["chokepoints"]:
            ws = [w for w in scores[cp] if a <= w <= b]
            if ws:
                pw = max(ws, key=lambda w: scores[cp][w]["S"])
                r = scores[cp][pw]
                cps[cp] = {"peak_week": pw.isoformat(), "peak_S": rnd(r["S"]), "F": rnd(r["F"], 2),
                           "I": rnd(r["I"], 2), "transits_vs_normal_pct": rnd(-100 * r["gap"])}
        blind = sorted({w for cp in ep["chokepoints"] for w in scores[cp] if a <= w <= b and scores[cp][w]["I"] is None})
        b_pre = [brent[w] for w in brent if a - timedelta(weeks=4) <= w < a]
        b_win = [brent[w] for w in brent if a <= w <= b + timedelta(weeks=4)]
        bp = statistics.mean(b_pre) if b_pre else None
        out.append({**ep, "covered": True, "csi_before": rnd(statistics.mean(pre)) if pre else None,
                    "csi_peak": rnd(csi[peak_w]), "csi_peak_week": peak_w.isoformat(), "chokepoints_detail": cps,
                    "weeks_without_incident_data": [w.isoformat() for w in blind],
                    "brent_before": rnd(bp, 2), "brent_peak_pct": rnd(100 * (max(b_win) / bp - 1)) if bp and b_win else None})
    return out


def brent_link(csi, brent):
    """Level and change correlations; changes avoid the spurious fit of two trending levels."""
    ws = sorted(w for w in csi if w in brent)
    lv = pearson([csi[w] for w in ws], [brent[w] for w in ws])
    lags = []
    for lag in range(0, 5):
        x, y = [], []
        for w in ws:
            w0, w1 = w - timedelta(weeks=1), w + timedelta(weeks=lag)
            w1p = w1 - timedelta(weeks=1)
            if w0 in csi and w1 in brent and w1p in brent:
                x.append(csi[w] - csi[w0])
                y.append(math.log(brent[w1] / brent[w1p]))
        lags.append({"lag_weeks": lag, "r": rnd(pearson(x, y), 3), "n": len(x)})
    # 4-week horizon: does a jump in the index come with a Brent move?
    x4, y4 = [], []
    for w in ws:
        w4 = w - timedelta(weeks=4)
        if w4 in csi and w4 in brent:
            x4.append(csi[w] - csi[w4])
            y4.append(100 * math.log(brent[w] / brent[w4]))
    beta = None
    if len(x4) > 10:
        mx, my = statistics.mean(x4), statistics.mean(y4)
        sxx = sum((a - mx) ** 2 for a in x4)
        beta = sum((a - mx) * (b - my) for a, b in zip(x4, y4)) / sxx if sxx else None
    n = lags[0]["n"]
    return {"weeks": len(ws), "level_r": rnd(lv, 3), "weekly_change_lags": lags,
            "sig_threshold": rnd(1.96 / math.sqrt(n), 3) if n else None,
            "chg4w_r": rnd(pearson(x4, y4), 3), "chg4w_beta_pct_per_point": rnd(beta, 3), "chg4w_n": len(x4)}


def sensitivity(transits, incidents, cfg, base):
    """How much the history depends on the choices: alternative variants against the baseline index."""
    variants = {
        "flows_only": dict(cfg, flow_weight=1.0, incident_weight=0.0),
        "half_half": dict(cfg, flow_weight=0.5, incident_weight=0.5),
        "equal_chokepoint_weights": dict(cfg, weights_mbd={k: 1.0 for k in cfg["weights_mbd"]}),
        "calm_band_15pct": dict(cfg, flow_calm_band=0.15),
    }
    out = []
    for name, c in variants.items():
        v = aggregate(build_scores(transits, incidents, c), c, weights=c["weights_mbd"])
        ws = sorted(set(v) & set(base))
        out.append({"variant": name, "corr_with_csi": rnd(pearson([v[w] for w in ws], [base[w] for w in ws]), 3),
                    "peak_week": max(ws, key=lambda w: v[w]).isoformat() if ws else None,
                    "latest": rnd(v[ws[-1]]) if ws else None})
    return out


def pre_ref(csi, cutoff=date(2023, 11, 1)):
    """Median and 90th percentile of the index before the Red Sea crisis: what 'normal' looked like."""
    v = sorted(x for w, x in csi.items() if w < cutoff)
    return {"until": cutoff.isoformat(), "median": rnd(statistics.median(v)), "p90": rnd(v[int(0.9 * (len(v) - 1))])} if v else None


def regime(x):
    return "calm" if x < 10 else "elevated" if x < 20 else "high" if x < 35 else "severe"


def build(transits, incidents, brent, cfg):
    scores = build_scores(transits, incidents, cfg)
    csi = aggregate(scores, cfg)
    div = diversion(transits, cfg)
    weeks = sorted(csi)
    last = weeks[-1]

    def at(w, k=0):
        ws = [x for x in weeks if x <= w - timedelta(weeks=k)]
        return csi[ws[-1]] if ws else None

    total_w = sum(cfg["weights_mbd"].values())
    latest_cp = []
    for cp, wt in sorted(cfg["weights_mbd"].items(), key=lambda kv: -kv[1]):
        r = scores[cp].get(last)
        if r is None:
            continue
        prev = scores[cp].get(last - timedelta(weeks=4))
        latest_cp.append({"id": cp, "name": NAMES.get(cp, cp), "weight_pct": rnd(100 * wt / total_w),
                          "oil_mbd_2023": wt, "S": rnd(r["S"]), "S_4w_ago": rnd(prev["S"]) if prev else None,
                          "F": rnd(r["F"], 3), "I": rnd(r["I"], 3), "transits": r["x"], "normal": rnd(r["b"]),
                          "transits_vs_normal_pct": rnd(-100 * r["gap"]), "incident_points": r["pts"],
                          "incident_normal": r["m"], "contribution": rnd(r["S"] * wt / total_w)})
    series = []
    for w in weeks:
        row = {"w": w.isoformat(), "csi": rnd(csi[w])}
        for cp in cfg["weights_mbd"]:
            r = scores[cp].get(w)
            row[cp] = rnd(r["S"]) if r else None
        row["cape"] = rnd(100 * div[w]) if w in div else None
        row["brent"] = brent.get(w)
        series.append(row)
    inc_weeks = sorted(set().union(*[set(v) for v in incidents.values()])) if incidents else []
    return {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "name": "Chokepoint Stress Index",
        "sources": ["IMF PortWatch (tanker transits)", "GDELT Project (incidents, daily event files)",
                    "U.S. EIA (oil flows by chokepoint, Brent)"],
        "params": {k: cfg[k] for k in ("weights_mbd", "weights_source", "flow_weight", "incident_weight",
                                        "baseline_weeks", "min_history_weeks", "flow_calm_band",
                                        "incident_calm_ratio", "incident_dead_ratio", "incident_full_ratio", "incident_floor",
                                        "severity_points")},
        "coverage": {"first_week": weeks[0].isoformat(), "last_week": last.isoformat(),
                     "incidents_first_week": inc_weeks[0].isoformat() if inc_weeks else None,
                     "incidents_last_week": inc_weeks[-1].isoformat() if inc_weeks else None},
        "latest": {"week": last.isoformat(), "csi": rnd(csi[last]), "regime": regime(csi[last]),
                   "chg_1w": rnd(csi[last] - at(last, 1)) if at(last, 1) is not None else None,
                   "chg_4w": rnd(csi[last] - at(last, 4)) if at(last, 4) is not None else None,
                   "chg_52w": rnd(csi[last] - at(last, 52)) if at(last, 52) is not None else None,
                   "percentile_since_start": rnd(100 * sum(v <= csi[last] for v in csi.values()) / len(csi)),
                   "cape_diversion_pct": rnd(100 * div[last]) if last in div else None,
                   "chokepoints": latest_cp},
        "pre_2024_reference": pre_ref(csi),
        "max": {"week": max(weeks, key=lambda w: csi[w]).isoformat(), "csi": rnd(max(csi.values()))},
        "episodes": episodes(scores, csi, brent, cfg),
        "brent_link": brent_link(csi, brent),
        "sensitivity": sensitivity(transits, incidents, cfg, csi),
        "series": series,
    }


def weekly_history(transits, cfg):
    """Tankers of each week and their normal, for the six weighted chokepoints and the bypass route.

    Same calculation as the flow gap of the index, so the last row equals the published figures."""
    gaps = {cp: flow_gaps(transits.get(cp, {}), cfg) for cp in (*cfg["weights_mbd"], cfg["diversion_route"])}
    weeks = sorted(set().union(*gaps.values()))
    return {
        "source": "IMF PortWatch (tanker transits), Monday to Sunday sums",
        "normal": "median of the last 52 calm weeks, frozen during a disruption (analysis/stress_index.py)",
        "weeks": [w.isoformat() for w in weeks],
        "chokepoints": {cp: {"transits": [round(g[w][1]) if w in g else None for w in weeks],
                             "normal": [rnd(g[w][2]) if w in g else None for w in weeks]} for cp, g in gaps.items()},
    }


def main():
    cfg = load_config()
    transits = load_transits()
    incidents = load_incidents(cfg)
    if not incidents:
        print("[stress] no incident history: flows only, I = 0")
    out = build(transits, incidents, load_brent(), cfg)
    (DATA / "stress_index.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (DATA / "transits_weekly.json").write_text(json.dumps(weekly_history(transits, cfg), separators=(",", ":")) + "\n", encoding="utf-8")
    L = out["latest"]
    print(f"[stress] week of {L['week']}: CSI {L['csi']} ({L['regime']}), 4w {L['chg_4w']}, 52w {L['chg_52w']}")
    for c in L["chokepoints"]:
        print(f"[stress]   {c['id']:<14} S {c['S']:>5}  transits {c['transits_vs_normal_pct']:+}% vs normal, I {c['I']}")


if __name__ == "__main__":
    main()
