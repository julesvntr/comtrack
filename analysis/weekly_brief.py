"""Weekly Brief: a short desk note written from the data, by rules and templates only.

Each Monday the collection ends with this script. It reads what the collectors and models wrote in
docs/data and turns the last complete week (Monday to Sunday, the last week with PortWatch transits)
into three to five sentences: what moved, how far from normal, what it means for the barrel. No
language model and no human editing: every sentence comes from a template filled with numbers, and
the rules that pick the sentences are in this file.

Outputs
  docs/data/briefs/<monday>.json   the brief as data (bullets, numbers, tables)
  docs/data/briefs/index.json      list of published briefs
  docs/brief/<monday>.html         one page per week
  docs/brief/index.html            latest brief and the archive
  docs/brief/feed.xml              RSS 2.0 feed

Usage
  python analysis/weekly_brief.py              brief for the latest week; earlier briefs stay frozen
  python analysis/weekly_brief.py --backfill 8 rewrite the last 8 weeks from today's data
  python analysis/weekly_brief.py --render     only re-render the pages from the JSON briefs
"""
import argparse
import csv
import html
import json
import statistics
import sys
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stress_index as si  # noqa: E402
from series import chokepoint_names  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
NAMES = chokepoint_names()
DATA = ROOT / "docs" / "data"
OUT_JSON = DATA / "briefs"
OUT_HTML = ROOT / "docs" / "brief"
SITE = "https://julesvntr.github.io/comtrack"
CAPE = next((k for k in NAMES if "cape" in NAMES[k].lower()), "cape_good_hope")
PREWAR = (date(2026, 1, 1), date(2026, 2, 27))      # radar reference window, as on radar.html
SHORT = {"hormuz": "Hormuz", "bab_el_mandeb": "Bab el-Mandeb", "suez": "Suez", "malacca": "Malacca",
         "panama": "Panama", CAPE: "the Cape"}
CATEGORY_LABELS = {"attaque": "attacks", "attack": "attacks", "saisie": "seizures", "seizure": "seizures",
                   "coercition": "coercion", "coercion": "coercion", "perturbation": "disruptions",
                   "disruption": "disruptions", "militaire": "military activity", "military": "military activity",
                   "contestation": "protests", "protest": "protests", "sanctions": "sanctions"}


def short(cp):
    if cp in SHORT:
        return SHORT[cp]
    name = NAMES.get(cp, cp.replace("_", " ").title())
    return name.split("(")[-1].rstrip(")") if "(" in name else name.replace("Strait of ", "")


def rnd(x, k=1):
    return None if x is None else round(float(x), k)


def signed(x, k=1, unit=""):
    return f"{x:+.{k}f}{unit}".replace("+-", "-")


def money(x):
    return f"${x:,.2f}"


def fmt_day(d):
    return f"{d.day} {d.strftime('%B %Y')}"


def fmt_span(w):
    end = w + timedelta(days=6)
    left = f"{w.day} {w.strftime('%B')}" + (f" {w.year}" if w.year != end.year else "")
    return f"{left} to {fmt_day(end)}"


# ----------------------------------------------------------------------------------------------- inputs

def load_json(name):
    p = DATA / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def load_prices():
    """Daily closes as (date, brent, wti); a missing close (holiday on one side) is None."""
    def num(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return None
    rows = []
    p = DATA / "prices_daily.csv"
    if p.exists():
        with open(p, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                b, w = num(r.get("brent")), num(r.get("wti"))
                if b is not None or w is not None:
                    rows.append((date.fromisoformat(r["date"]), b, w))
    return rows


def load_eia():
    js = load_json("eia.json") or {"series": []}
    return {s["id"]: {date.fromisoformat(d): v for d, v in s["points"] if v is not None} for s in js["series"]}


def load_incident_rows():
    out = defaultdict(dict)
    p = DATA / "gdelt_daily_history.csv"
    if p.exists():
        with open(p, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                out[r["chokepoint"]][date.fromisoformat(r["week"])] = r
    return out


def load_radar():
    out = defaultdict(list)
    p = DATA / "sar_history.csv"
    if p.exists():
        with open(p, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                h, m = map(int, r["time_utc"].split(":"))
                out[r["chokepoint"]].append({"date": date.fromisoformat(r["date"]), "track": round((h * 60 + m) / 15),
                                             "vessels": int(r["vessels"]), "large": int(r["large_vessels"])})
    return out


def load_inputs():
    cfg = si.load_config()
    transits = si.load_transits()
    incidents = si.load_incidents(cfg)
    scores = si.build_scores(transits, incidents, cfg)
    return {"cfg": cfg, "transits": transits, "scores": scores, "csi": si.aggregate(scores, cfg),
            "cape": si.diversion(transits, cfg), "prices": load_prices(), "eia": load_eia(),
            "premium": load_json("risk_premium.json"), "incidents": load_incident_rows(),
            "gdelt": load_json("gdelt.json"), "radar": load_radar(), "gfw": load_json("gfw_sar.json")}


# --------------------------------------------------------------------------------------------- analysis

def week_prices(prices, w):
    """Last close of week w and of the week before (Monday to Sunday), with the week's range.

    Only days with both closes count, so Brent and WTI (and their spread) always share a date."""
    both = [p for p in prices if p[1] is not None and p[2] is not None]
    end, prev_end = w + timedelta(days=6), w - timedelta(days=1)
    cur = [p for p in both if w <= p[0] <= end]
    before = [p for p in both if p[0] <= prev_end]
    if not cur or not before:
        return None
    last, prev = cur[-1], before[-1]
    window = [p for p in both if end - timedelta(days=364) <= p[0] <= end]
    return {"date": last[0].isoformat(), "brent": last[1], "wti": last[2], "spread": rnd(last[1] - last[2], 2),
            "brent_prev": prev[1], "wti_prev": prev[2], "spread_prev": rnd(prev[1] - prev[2], 2),
            "brent_chg": rnd(last[1] - prev[1], 2), "brent_chg_pct": rnd(100 * (last[1] / prev[1] - 1)),
            "wti_chg": rnd(last[2] - prev[2], 2), "wti_chg_pct": rnd(100 * (last[2] / prev[2] - 1)),
            "brent_hi": max(p[1] for p in cur), "brent_lo": min(p[1] for p in cur),
            "brent_52w_hi": max(p[1] for p in window), "brent_52w_lo": min(p[1] for p in window),
            "spread_52w_max": rnd(max(p[1] - p[2] for p in window), 2)}


def week_eia(eia, w):
    """EIA week ending on the Friday of week w."""
    fri = w + timedelta(days=4)
    out = {}
    for sid, key in (("us_crude_stocks", "stocks"), ("us_spr", "spr")):
        s = eia.get(sid, {})
        if fri in s and fri - timedelta(weeks=1) in s:
            yr = s.get(fri - timedelta(weeks=52))
            out[key] = {"level_mb": rnd(s[fri] / 1000), "chg_mb": rnd((s[fri] - s[fri - timedelta(weeks=1)]) / 1000),
                        "yoy_mb": rnd((s[fri] - yr) / 1000) if yr is not None else None}
    return out or None


def week_premium(prem, w):
    if not prem:
        return None
    rows = {date.fromisoformat(r["w"]): r for r in prem.get("series", [])}
    fri = w + timedelta(days=4)
    cur, prev = rows.get(fri), rows.get(fri - timedelta(weeks=1))
    if not cur or cur.get("prem_usd") is None:
        return None
    return {"premium_usd": rnd(cur["prem_usd"]), "premium_pct": rnd(cur.get("prem_pct")),
            "fair": rnd(cur.get("fair"), 2), "brent": cur.get("brent"),
            "chg_usd": rnd(cur["prem_usd"] - prev["prem_usd"]) if prev and prev.get("prem_usd") is not None else None,
            "inside_band": cur.get("lo") is not None and cur["lo"] <= cur["brent"] <= cur["hi"]}


def week_incidents(rows, w, cfg):
    cats = list(cfg["severity_points"])
    out = []
    for cp, weeks in rows.items():
        r = weeks.get(w)
        if r is None:
            continue
        hist = [int(weeks[x]["incidents"]) for x in sorted(weeks) if w - timedelta(weeks=12) <= x < w]
        normal = statistics.median(hist) if hist else None
        n = int(r["incidents"])
        top = sorted(((c, int(float(r.get(c) or 0))) for c in cats if c in r), key=lambda kv: -kv[1])
        out.append({"id": cp, "incidents": n, "articles": int(r["articles"]), "normal_12w": rnd(normal),
                    "ratio": rnd((n + 1) / (normal + 1), 2) if normal is not None else None,
                    "top": [(CATEGORY_LABELS.get(c, c), k) for c, k in top if k > 0][:2]})
    return sorted(out, key=lambda x: -x["incidents"])


def week_headlines(gdelt, w):
    """Most-cited incident reports, only when the GDELT snapshot covers this very week."""
    if not gdelt or gdelt.get("period", {}).get("start") != w.isoformat():
        return []
    items = []
    for c in gdelt.get("chokepoints", []):
        for it in c.get("items", []):
            if it.get("incident") and it.get("url", "").startswith("http"):
                t = (it.get("title") or "").strip()
                if len(t) > 110:
                    t = t[:110].rsplit(" ", 1)[0] + "..."
                items.append({"chokepoint": c["id"], "title": t[:1].upper() + t[1:], "url": it["url"],
                              "domain": it.get("domain", ""), "articles": it.get("articles", 0)})
    seen, out = set(), []
    for it in sorted(items, key=lambda x: -x["articles"]):
        if it["url"] not in seen:
            seen.add(it["url"])
            out.append(it)
    return out[:4]


def week_radar(radar, w):
    end = w + timedelta(days=6)
    out = {}
    for cp, passes in radar.items():
        cur = [p for p in passes if w <= p["date"] <= end]
        if not cur:
            continue
        ratios = []
        for p in cur:
            ref = [q["vessels"] for q in passes if q["track"] == p["track"] and PREWAR[0] <= q["date"] <= PREWAR[1]]
            if ref and statistics.mean(ref) > 0:
                ratios.append(p["vessels"] / statistics.mean(ref))
        out[cp] = {"passes": len(cur), "vessels_mean": rnd(statistics.mean(p["vessels"] for p in cur), 0),
                   "vs_prewar_pct": rnd(100 * (statistics.mean(ratios) - 1), 0) if ratios else None}
    return out or None


def week_dark(gfw, w):
    """Latest complete month of Global Fishing Watch detections before the end of week w."""
    if not gfw:
        return None
    end = w + timedelta(days=6)
    area = gfw.get("areas", {}).get("hormuz")
    if not area:
        return None
    done = []
    for m in area["months"]:
        y, mo = map(int, m["month"].split("-"))
        last = date(y + (mo == 12), mo % 12 + 1, 1) - timedelta(days=1)
        if last + timedelta(days=5) <= end and m.get("dark_share") is not None:
            done.append(m)
    if len(done) < 2:
        return None
    cur, prev = done[-1], done[-2]
    y, mo = map(int, cur["month"].split("-"))
    ready = date(y + (mo == 12), mo % 12 + 1, 1) + timedelta(days=4)    # month end + 5 days
    return {"month": cur["month"], "dark_share_pct": rnd(100 * cur["dark_share"], 0),
            "prev_pct": rnd(100 * prev["dark_share"], 0), "unmatched": cur.get("unmatched"),
            "new": ready >= w}


def chokepoint_table(inp, w):
    rows = []
    wts = inp["cfg"]["weights_mbd"]
    for cp in sorted(wts, key=lambda k: -wts[k]):
        r = inp["scores"].get(cp, {}).get(w)
        p = inp["scores"].get(cp, {}).get(w - timedelta(weeks=1))
        if r is None:
            continue
        rows.append({"id": cp, "name": NAMES.get(cp, cp), "transits": int(r["x"]), "normal": rnd(r["b"], 0),
                     "vs_normal_pct": rnd(-100 * r["gap"], 0), "prev_vs_normal_pct": rnd(-100 * p["gap"], 0) if p else None,
                     "per_day": rnd(r["x"] / 7), "S": rnd(r["S"]), "S_prev": rnd(p["S"]) if p else None})
    return rows


# ---------------------------------------------------------------------------------------------- writing

def csi_bullet(c):
    if abs(c["chg_1w"]) >= 0.5:
        txt = (f"The Chokepoint Stress Index {'rose' if c['chg_1w'] > 0 else 'fell'} {abs(c['chg_1w']):.1f} points "
               f"to {c['value']:.1f} ({c['regime']})")
    else:
        txt = f"The Chokepoint Stress Index held at {c['value']:.1f} ({c['regime']})"
    if c["percentile"] >= 90:
        txt += f", higher than {c['percentile']:.0f}% of weeks since 2019"
    elif c["percentile"] <= 25:
        txt += ", close to its pre-2024 calm"
    if c["top"]:
        txt += f"; {short(c['top'][0])} accounts for {c['top_share']:.0f}% of the reading"
    return txt + "."


def flow_bullet(row):
    cp, v, prev = row["id"], row["vs_normal_pct"], row["prev_vs_normal_pct"]
    pace = f"{row['transits']} tanker transits ({row['per_day']:.1f} a day)" if row["per_day"] < 10 else f"{row['transits']} tanker transits"
    base = f"{short(cp)}: {pace} against a normal of {row['normal']:.0f}, {signed(v, 0, '%')}"
    if prev is None:
        return base + "."
    d = v - prev
    if v <= -80 and abs(d) < 10:
        return base + ": the strait is still shut to visible traffic."
    if abs(d) < 5:
        return base + ", little changed on the week."
    trend = "recovering" if d > 0 and v < 0 else "falling further" if d < 0 and v < 0 else "above normal" if v > 0 else "back near normal"
    return base + f" against {signed(prev, 0, '%')} a week earlier, {trend}."


def cape_bullet(cape, prev):
    d = cape - prev if prev is not None else 0
    lead = f"Tanker traffic round the Cape of Good Hope runs {signed(cape, 0, '%')} against normal"
    if abs(d) >= 1:
        lead += f", {'up' if d > 0 else 'down'} {abs(d):.0f} points on the week"
    return lead + ": cargoes for Europe and Asia still go round Africa."


def price_bullet(px, prem):
    b, s = px, px["spread"]
    move = "rose" if b["brent_chg"] > 0 else "fell" if b["brent_chg"] < 0 else "was flat"
    txt = f"Brent {move}"
    if b["brent_chg"]:
        txt += f" {money(abs(b['brent_chg']))} ({signed(b['brent_chg_pct'], 1, '%')})"
    txt += f" to close the week at {money(b['brent'])}; WTI {money(b['wti'])} ({signed(b['wti_chg_pct'], 1, '%')})"
    txt += f", so the Brent-WTI spread is {money(s)}"
    if s >= b["spread_52w_max"] - 0.01:
        txt += ", its widest in a year"
    elif abs(s - b["spread_prev"]) >= 1:
        txt += f" ({signed(s - b['spread_prev'], 2)} on the week)"
    if b["brent"] >= b["brent_52w_hi"] - 0.01:
        txt += ". Brent sets a 52-week high"
    if prem:
        verb = "widened" if (prem["chg_usd"] or 0) >= 0.5 else "narrowed" if (prem["chg_usd"] or 0) <= -0.5 else "held"
        txt += (f". On the weekly average Brent of {money(prem['brent'])}, the fundamentals model puts fair value at "
                f"{money(prem['fair'])}: a geopolitical premium of {signed(prem['premium_usd'], 1)} USD, which {verb} on the week")
        if prem["chg_usd"] is not None and verb != "held":
            txt += f" ({signed(prem['chg_usd'], 1)})"
    return txt + "."


def incident_bullet(inc, headlines):
    hot = inc[0]
    txt = (f"The press reported {hot['incidents']} incidents near {short(hot['id'])} (GDELT), "
           f"{hot['ratio']:.1f} times its 12-week median of {hot['normal_12w']:.0f}")
    if hot["top"]:
        txt += ", mostly " + ", ".join(f"{lbl} ({k})" for lbl, k in hot["top"])
    if len(inc) > 1 and inc[1]["incidents"] >= 10:
        txt += f"; {short(inc[1]['id'])} follows with {inc[1]['incidents']}"
    return txt + "."


def stocks_bullet(e):
    s, spr = e.get("stocks"), e.get("spr")
    parts = []
    if s:
        verb = "built" if s["chg_mb"] > 0 else "drew"
        parts.append(f"US commercial crude stocks {verb} {abs(s['chg_mb']):.1f} mb to {s['level_mb']:.1f} mb"
                     + (f" ({signed(s['yoy_mb'], 1)} mb on a year)" if s["yoy_mb"] is not None else ""))
    if spr and abs(spr["chg_mb"]) >= 0.1:
        verb = "released" if spr["chg_mb"] < 0 else "added"
        parts.append(f"the SPR {verb} {abs(spr['chg_mb']):.1f} mb and holds {spr['level_mb']:.0f} mb")
    return "; ".join(parts)[:1].upper() + "; ".join(parts)[1:] + " (EIA)." if parts else None


def radar_bullet(rad):
    parts = []
    for cp in ("hormuz", "bab_el_mandeb"):
        r = rad.get(cp)
        if r and r["vs_prewar_pct"] is not None:
            parts.append(f"{short(cp)} {r['vessels_mean']:.0f} ships per pass, {signed(r['vs_prewar_pct'], 0, '%')} "
                         f"against the same orbit tracks before the war")
    if not parts:
        return None
    return "Sentinel-1 radar, which sees ships with transponders off: " + "; ".join(parts) + "."


def dark_bullet(d):
    return (f"Global Fishing Watch radar for {datetime.strptime(d['month'], '%Y-%m').strftime('%B %Y')}: "
            f"{d['dark_share_pct']:.0f}% of vessels detected near Hormuz had no AIS match, against "
            f"{d['prev_pct']:.0f}% the month before.")


def title_for(c, px, flows):
    """Headline from the largest move of the week, in a fixed order of precedence."""
    hz = next((r for r in flows if r["id"] == "hormuz"), None)
    shut = hz is not None and hz["vs_normal_pct"] <= -80
    reopening = (hz is not None and hz["prev_vs_normal_pct"] is not None
                 and hz["vs_normal_pct"] - hz["prev_vs_normal_pct"] >= 15)
    if reopening:
        lead = f"Hormuz traffic picks up to {signed(hz['vs_normal_pct'], 0, '%')} of normal"
        return lead + (f", Brent {signed(px['brent_chg_pct'], 1, '%')}" if px else "")
    if px and abs(px["brent_chg_pct"]) >= 5:
        verb = "jumps" if px["brent_chg_pct"] > 0 else "slides"
        return f"Brent {verb} {abs(px['brent_chg_pct']):.1f}% to {money(px['brent'])}" + (" with Hormuz still shut" if shut else "")
    if abs(c["chg_1w"]) >= 2:
        lead = f"Stress index {'climbs' if c['chg_1w'] > 0 else 'eases'} to {c['value']:.1f}"
        return lead + (f", Brent {signed(px['brent_chg_pct'], 1, '%')} at {money(px['brent'])}" if px else "")
    lead = "Hormuz still shut" if shut else f"Stress index steady at {c['value']:.1f}"
    return lead + (f", Brent {signed(px['brent_chg_pct'], 1, '%')} at {money(px['brent'])}" if px else "")


def build_brief(inp, w):
    csi, scores = inp["csi"], inp["scores"]
    if w not in csi:
        return None
    prev = csi.get(w - timedelta(weeks=1))
    wts = inp["cfg"]["weights_mbd"]
    contrib = {cp: scores[cp][w]["S"] * wts[cp] for cp in wts if w in scores.get(cp, {})}
    total = sum(contrib.values()) or 1
    top = sorted(contrib, key=lambda k: -contrib[k])
    hist = [v for k, v in csi.items() if k <= w]
    c = {"value": rnd(csi[w]), "chg_1w": rnd(csi[w] - prev) if prev is not None else 0.0, "regime": si.regime(csi[w]),
         "percentile": rnd(100 * sum(v <= csi[w] for v in hist) / len(hist), 0),
         "top": top[:3], "top_share": rnd(100 * contrib[top[0]] / total, 0) if top else 0}
    flows = chokepoint_table(inp, w)
    px = week_prices(inp["prices"], w)
    eia = week_eia(inp["eia"], w)
    prem = week_premium(inp["premium"], w)
    inc = week_incidents(inp["incidents"], w, inp["cfg"])
    heads = week_headlines(inp["gdelt"], w)
    rad = week_radar(inp["radar"], w)
    dark = week_dark(inp["gfw"], w)
    cape = inp["cape"].get(w)
    cape_prev = inp["cape"].get(w - timedelta(weeks=1))

    # candidate sentences with a salience score; the index and prices always lead
    cand = []
    for r in flows:
        if r["prev_vs_normal_pct"] is None:
            continue
        move = abs(r["vs_normal_pct"] - r["prev_vs_normal_pct"])
        level = min(abs(r["vs_normal_pct"]), 100) / 100
        weight = wts[r["id"]] / max(wts.values())
        score = weight * (2 * level + move / 10)
        if abs(r["vs_normal_pct"]) >= 25 or move >= 15:
            cand.append((score, "flow", flow_bullet(r)))
    if cape is not None and abs(100 * cape) >= 25:
        cand.append((0.9 + abs(100 * (cape - (cape_prev or cape))) / 20, "cape",
                     cape_bullet(100 * cape, 100 * cape_prev if cape_prev is not None else None)))
    if inc and inc[0]["ratio"] and inc[0]["ratio"] >= 1.5 and inc[0]["incidents"] >= 10:
        cand.append((0.8 + min(inc[0]["ratio"], 6) / 3, "incidents", incident_bullet(inc, heads)))
    if eia:
        b = stocks_bullet(eia)
        big = abs((eia.get("stocks") or {}).get("chg_mb", 0)) + abs((eia.get("spr") or {}).get("chg_mb", 0))
        if b:
            cand.append((0.4 + big / 4, "stocks", b))
    if rad:
        b = radar_bullet(rad)
        if b:
            cand.append((1.0, "radar", b))
    if dark and dark["new"]:
        cand.append((1.6, "dark", dark_bullet(dark)))
    cand.sort(key=lambda x: -x[0])
    picked, kinds = [], set()
    for s, kind, text in cand:
        if kind != "flow" and kind in kinds:
            continue
        if kind == "flow" and sum(k == "flow" for k in kinds_list(picked)) >= 2:
            continue
        picked.append((kind, text))
        kinds.add(kind)
        if len(picked) >= 3:
            break
    bullets = [{"kind": "csi", "text": csi_bullet(c)}]
    bullets += [{"kind": k, "text": t} for k, t in picked]
    if px:
        bullets.insert(1, {"kind": "prices", "text": price_bullet(px, prem)})
    bullets = bullets[:5]

    end = w + timedelta(days=6)
    return {"week": w.isoformat(), "week_end": end.isoformat(), "published": (end + timedelta(days=1)).isoformat(),
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "title": title_for(c, px, flows), "bullets": bullets,
            "csi": c, "chokepoints": flows, "cape_vs_normal_pct": rnd(100 * cape, 0) if cape is not None else None,
            "prices": px, "eia": eia, "premium": prem, "incidents": inc, "headlines": heads,
            "radar": rad, "dark": dark}


def kinds_list(picked):
    return [k for k, _ in picked]


# --------------------------------------------------------------------------------------------- rendering

CSS = """
  :root { --surface:#fff; --surface-2:#f6f8fa; --border:#d9dee5; --text:#1c2430; --text-2:#5b6675; --accent:#257de0; }
  html, body { margin:0; font-family:system-ui, sans-serif; color:var(--text); background:var(--surface-2); }
  main { max-width:820px; margin:0 auto; padding:24px 18px 60px; }
  a { color:#2b6cb0; }
  nav { font-size:13px; margin-bottom:14px; }
  h1 { font-size:26px; margin:0 0 6px; line-height:1.25; }
  h2 { font-size:17px; margin:30px 0 8px; }
  p, li { font-size:15px; line-height:1.55; }
  .kicker { font-size:12px; letter-spacing:.06em; text-transform:uppercase; color:var(--accent); font-weight:650; }
  .stamp { font-size:12px; color:var(--text-2); margin-bottom:14px; }
  .brief { background:var(--surface); border:1px solid var(--border); border-radius:8px; padding:6px 20px; }
  .brief li { margin:10px 0; }
  table { border-collapse:collapse; width:100%; font-size:13px; background:var(--surface); }
  th, td { border-bottom:1px solid var(--border); padding:6px 8px; text-align:right; font-variant-numeric:tabular-nums; }
  th:first-child, td:first-child { text-align:left; }
  th { font-weight:600; color:var(--text-2); font-size:12px; }
  .tbl { border:1px solid var(--border); border-radius:8px; overflow-x:auto; margin:10px 0; }
  .note { font-size:12px; color:var(--text-2); line-height:1.5; }
  .archive li { margin:6px 0; }
  .archive .d { color:var(--text-2); font-size:13px; font-variant-numeric:tabular-nums; margin-right:8px; }
  .pager { display:flex; justify-content:space-between; font-size:14px; margin-top:26px; }
"""

NAV = ('<nav><a href="../">Home</a> · <a href="../map.html">Chokepoint map</a> · <a href="../stress.html">Stress index</a> · '
       '<a href="../premium.html">Risk premium</a> · <a href="../dark.html">Dark tankers</a> · <a href="../radar.html">Radar view</a> · '
       '{brief} · <a href="feed.xml">RSS</a> · <a href="https://github.com/julesvntr/comtrack">Code</a></nav>')
E = html.escape


def page(title, desc, body, canonical, brief_link=True):
    """Full HTML page; the head carries the same sharing tags and icons as the rest of the site."""
    nav = NAV.format(brief='<a href="./">Weekly brief</a>' if brief_link else "<b>Weekly brief</b>")
    og_type = "article" if brief_link else "website"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{E(title)}</title>
<meta name="description" content="{E(desc)}">
<link rel="canonical" href="{canonical}">
<meta property="og:type" content="{og_type}">
<meta property="og:site_name" content="Comtrack">
<meta property="og:title" content="{E(title)}">
<meta property="og:description" content="{E(desc)}">
<meta property="og:url" content="{canonical}">
<meta property="og:image" content="{SITE}/og.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="Hormuz tanker transits against Brent since 2025, with the latest chokepoint figures">
<meta name="twitter:card" content="summary_large_image">
<meta name="author" content="Jules Ventre">
<link rel="icon" href="../favicon.ico" sizes="any">
<link rel="icon" href="../favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="../apple-touch-icon.png">
<link rel="alternate" type="application/rss+xml" title="Comtrack weekly brief" href="{SITE}/brief/feed.xml">
<style>{CSS}</style>
</head>
<body>
<main>
  {nav}
{body}
  <p class="note">Written automatically from the data every Monday after the weekly collection: each sentence is a fixed
  template filled with that week's numbers, and the rules that choose the sentences are in
  <a href="https://github.com/julesvntr/comtrack/blob/main/analysis/weekly_brief.py">analysis/weekly_brief.py</a>.
  No human or language-model editing. Sources: IMF PortWatch (transits), GDELT Project (incidents), U.S. EIA and FRED
  (prices and stocks), Copernicus Sentinel-1 via Microsoft Planetary Computer (radar), Global Fishing Watch (dark vessels).
  Transit counts are AIS-visible traffic, not barrels.</p>
</main>
</body>
</html>
"""


def fmt(x, k=1, unit="", sign=False):
    if x is None:
        return "n/a"
    return (signed(x, k) if sign else f"{x:,.{k}f}") + unit


def brief_body(b):
    w = date.fromisoformat(b["week"])
    out = [f'  <div class="kicker">Weekly brief · week of {E(fmt_span(w))}</div>',
           f"  <h1>{E(b['title'])}</h1>",
           f'  <div class="stamp">Published {E(fmt_day(date.fromisoformat(b["published"])))}. Data to {E(fmt_day(date.fromisoformat(b["week_end"])))}.</div>',
           '  <div class="brief"><ul>']
    out += [f"    <li>{E(x['text'])}</li>" for x in b["bullets"]]
    out.append("  </ul></div>")

    rows = []
    c = b["csi"]
    rows.append(("Chokepoint Stress Index", fmt(c["value"]), fmt(c["chg_1w"], sign=True), f"{c['regime']}, percentile {c['percentile']:.0f}"))
    px = b.get("prices")
    if px:
        rows.append(("Brent, last close (USD)", fmt(px["brent"], 2), fmt(px["brent_chg"], 2, sign=True), f"week range {px['brent_lo']:.2f} to {px['brent_hi']:.2f}"))
        rows.append(("WTI, last close (USD)", fmt(px["wti"], 2), fmt(px["wti_chg"], 2, sign=True), ""))
        rows.append(("Brent-WTI spread (USD)", fmt(px["spread"], 2), fmt(px["spread"] - px["spread_prev"], 2, sign=True), f"52-week max {px['spread_52w_max']:.2f}"))
    p = b.get("premium")
    if p:
        rows.append(("Geopolitical premium (USD)", fmt(p["premium_usd"]), fmt(p["chg_usd"], sign=True), f"fair value {p['fair']:.2f}"))
    e = b.get("eia") or {}
    if e.get("stocks"):
        rows.append(("US commercial crude stocks (mb)", fmt(e["stocks"]["level_mb"]), fmt(e["stocks"]["chg_mb"], sign=True), f"{fmt(e['stocks']['yoy_mb'], sign=True)} on a year"))
    if e.get("spr"):
        rows.append(("US SPR (mb)", fmt(e["spr"]["level_mb"]), fmt(e["spr"]["chg_mb"], sign=True), f"{fmt(e['spr']['yoy_mb'], sign=True)} on a year"))
    if b.get("cape_vs_normal_pct") is not None:
        rows.append(("Cape of Good Hope tankers vs normal", fmt(b["cape_vs_normal_pct"], 0, "%", sign=True), "", "rerouting round Africa"))
    for cp, r in (b.get("radar") or {}).items():
        rows.append((f"Radar, {short(cp)} (ships per pass)", fmt(r["vessels_mean"], 0), "",
                     f"{r['passes']} passes, {fmt(r['vs_prewar_pct'], 0, '%', sign=True)} vs pre-war"))
    d = b.get("dark")
    if d:
        rows.append((f"Hormuz dark share, {datetime.strptime(d['month'], '%Y-%m').strftime('%B %Y')}", fmt(d["dark_share_pct"], 0, "%"), "", f"{d['prev_pct']:.0f}% the month before"))
    out.append("  <h2>The numbers</h2>")
    out.append('  <div class="tbl"><table><tr><th>Indicator</th><th>Level</th><th>Week on week</th><th>Context</th></tr>')
    out += [f"    <tr><td>{E(a)}</td><td>{E(v)}</td><td>{E(ch)}</td><td>{E(ctx)}</td></tr>" for a, v, ch, ctx in rows]
    out.append("  </table></div>")

    inc = {r["id"]: r for r in b.get("incidents", [])}
    out.append("  <h2>Chokepoints</h2>")
    out.append('  <div class="tbl"><table><tr><th>Chokepoint</th><th>Tanker transits</th><th>Normal</th><th>vs normal</th><th>Stress score</th><th>Incidents (GDELT)</th></tr>')
    for r in b["chokepoints"]:
        i = inc.get(r["id"])
        out.append(f"    <tr><td>{E(r['name'])}</td><td>{r['transits']}</td><td>{fmt(r['normal'], 0)}</td>"
                   f"<td>{fmt(r['vs_normal_pct'], 0, '%', sign=True)}</td><td>{fmt(r['S'])}</td>"
                   f"<td>{i['incidents'] if i else 'n/a'}</td></tr>")
    out.append("  </table></div>")
    out.append('  <p class="note">Normal: rolling median of calm weeks, frozen during a disruption (see the <a href="../stress.html">stress index</a> method). '
               "Stress score from 0 (normal) to 100 (closed and under attack).</p>")
    if b.get("headlines"):
        out.append("  <h2>Most-cited incident reports</h2><ul>")
        out += [f'    <li><a href="{E(h["url"])}" rel="nofollow noopener">{E(h["title"])}</a> <span class="note">{E(h["domain"])}, {E(short(h["chokepoint"]))}, {h["articles"]} articles</span></li>'
                for h in b["headlines"]]
        out.append("  </ul>")
    return "\n".join(out)


def rss(briefs):
    items = []
    for b in briefs[:20]:
        pub = datetime.combine(date.fromisoformat(b["published"]), time(6, 0), tzinfo=timezone.utc)
        link = f"{SITE}/brief/{b['week']}.html"
        desc = "<ul>" + "".join(f"<li>{E(x['text'])}</li>" for x in b["bullets"]) + "</ul>"
        items.append(f"""  <item>
    <title>{E(b['title'])}</title>
    <link>{link}</link>
    <guid isPermaLink="true">{link}</guid>
    <pubDate>{format_datetime(pub)}</pubDate>
    <description>{E(desc)}</description>
  </item>""")
    last = briefs[0]["published"] if briefs else date.today().isoformat()
    built = format_datetime(datetime.combine(date.fromisoformat(last), time(6, 0), tzinfo=timezone.utc))
    return f"""<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">
<channel>
  <title>Comtrack weekly brief</title>
  <link>{SITE}/brief/</link>
  <atom:link href="{SITE}/brief/feed.xml" rel="self" type="application/rss+xml"/>
  <description>What moved in seaborne oil this week: chokepoint transits, stress index, incidents, Brent and WTI, US stocks, risk premium. Written from the data by rules, every Monday.</description>
  <language>en</language>
  <lastBuildDate>{built}</lastBuildDate>
{chr(10).join(items)}
</channel>
</rss>
"""


def render_all():
    briefs = sorted((json.loads(p.read_text(encoding="utf-8")) for p in OUT_JSON.glob("????-??-??.json")),
                    key=lambda b: b["week"], reverse=True)
    if not briefs:
        return []
    OUT_HTML.mkdir(parents=True, exist_ok=True)
    for i, b in enumerate(briefs):
        newer = briefs[i - 1] if i > 0 else None
        older = briefs[i + 1] if i + 1 < len(briefs) else None
        pager = ['  <div class="pager">',
                 f'    <span>{f"<a href=\"{older["week"]}.html\">&larr; Week of {E(fmt_day(date.fromisoformat(older["week"])))}</a>" if older else ""}</span>',
                 '    <a href="./">All briefs</a>',
                 f'    <span>{f"<a href=\"{newer["week"]}.html\">Week of {E(fmt_day(date.fromisoformat(newer["week"])))} &rarr;</a>" if newer else ""}</span>',
                 "  </div>"]
        body = brief_body(b) + "\n" + "\n".join(pager)
        desc = " ".join(x["text"] for x in b["bullets"])[:300]
        (OUT_HTML / f"{b['week']}.html").write_text(
            page(f"Comtrack weekly brief, {fmt_span(date.fromisoformat(b['week']))}: {b['title']}", desc, body,
                 f"{SITE}/brief/{b['week']}.html"), encoding="utf-8")
    latest = briefs[0]
    arch = ["  <h2>Archive</h2>", '  <ul class="archive">']
    arch += [f'    <li><span class="d">{E(fmt_span(date.fromisoformat(b["week"])))}</span><a href="{b["week"]}.html">{E(b["title"])}</a></li>'
             for b in briefs]
    arch.append("  </ul>")
    body = (brief_body(latest) + f'\n  <p><a href="{latest["week"]}.html">Permalink to this brief</a> · '
            '<a href="feed.xml">Subscribe by RSS</a></p>\n' + "\n".join(arch))
    (OUT_HTML / "index.html").write_text(
        page("Comtrack weekly brief: seaborne oil, week by week",
             "A short weekly desk note on oil chokepoints, written from the data every Monday: transits, stress index, incidents, Brent, WTI, US stocks, risk premium.",
             body, f"{SITE}/brief/", brief_link=False), encoding="utf-8")
    (OUT_HTML / "feed.xml").write_text(rss(briefs), encoding="utf-8")
    idx = [{"week": b["week"], "week_end": b["week_end"], "published": b["published"], "title": b["title"],
            "bullets": [x["text"] for x in b["bullets"]], "url": f"brief/{b['week']}.html"} for b in briefs]
    (OUT_JSON / "index.json").write_text(json.dumps(idx, ensure_ascii=False, indent=1), encoding="utf-8")
    return briefs


def write_brief(b):
    OUT_JSON.mkdir(parents=True, exist_ok=True)
    (OUT_JSON / f"{b['week']}.json").write_text(json.dumps(b, ensure_ascii=False, indent=1), encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--backfill", type=int, default=0, help="rewrite the last N weeks from today's data")
    ap.add_argument("--render", action="store_true", help="only re-render the pages from the JSON briefs")
    a = ap.parse_args(argv)
    if not a.render:
        inp = load_inputs()
        weeks = sorted(inp["csi"])
        if not weeks:
            print("[brief] no stress index weeks: nothing to write")
            return 1
        for w in weeks[-max(1, a.backfill):]:
            b = build_brief(inp, w)
            if b:
                write_brief(b)
                print(f"[brief] {w}: {b['title']}")
                for x in b["bullets"]:
                    print(f"[brief]   - {x['text']}")
    briefs = render_all()
    print(f"[brief] {len(briefs)} briefs rendered to docs/brief/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
