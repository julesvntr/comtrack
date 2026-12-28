"""Weekly Brief: a short desk note written from the data, by rules and templates only.

Each Monday the collection ends with this script. It reads what the collectors and models wrote in
docs/data and turns the last complete week (Monday to Sunday, the last week with PortWatch transits)
into three to five sentences: what moved, how far from normal, what it means for the barrel. No
language model and no human editing: every sentence comes from a template filled with numbers, and
the rules that pick the sentences are in this file.

When PortWatch stops publishing there is no new week to write about: the last brief is left as it was published,
and no brief is written once transits count as paused (series.PAUSE_DAYS). When counts resume after such a gap,
briefs wait until the new counts have been compared with the old ones (COMPARED_RESUMPTIONS).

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
import itertools
import json
import math
import statistics
import sys
from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from email.utils import format_datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stress_index as si  # noqa: E402
from series import PAUSE_DAYS, chokepoint_names, transits_paused  # noqa: E402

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
    r = round(x, k)
    return (f"{r:+.{k}f}" if r else f"{0:.{k}f}") + unit     # never "-0" or "+0"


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


def load_refined():
    """Daily refined product and crude spot prices (collectors/refined.py) as {date: {column: value}}."""
    p = DATA / "refined_daily.csv"
    out = {}
    if p.exists():
        with open(p, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                out[date.fromisoformat(r["date"])] = {k: float(v) for k, v in r.items() if k != "date" and v}
    return out


def load_inputs():
    cfg = si.load_config()
    transits = si.load_transits()
    incidents = si.load_incidents(cfg)
    scores = si.build_scores(transits, incidents, cfg)
    return {"cfg": cfg, "transits": transits, "scores": scores, "csi": si.aggregate(scores, cfg),
            "cape": si.diversion(transits, cfg), "prices": load_prices(), "eia": load_eia(),
            "premium": load_json("risk_premium.json"), "incidents": load_incident_rows(),
            "gdelt": load_json("gdelt.json"), "radar": load_radar(), "gfw": load_json("gfw_sar.json"),
            "refined": load_refined()}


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


def week_margins(refined, w):
    """Weekly average diesel and jet cracks against Brent (USD/bbl) for week w and the week before.

    Diesel: New York Harbor ULSD; jet: US Gulf Coast. Only days up to the week's Sunday are read, so a
    brief never uses later prices."""
    if not refined:
        return None

    def avg(lo, hi, col):
        v = [p[col] * 42 - p["brent"] for d, p in refined.items() if lo <= d <= hi and col in p and "brent" in p]
        return sum(v) / len(v) if v else None

    end = w + timedelta(days=6)
    out = {}
    for name, col in (("diesel", "ulsd_nyh"), ("jet", "jet_usgc")):
        cur, prev = avg(w, end, col), avg(w - timedelta(days=7), w - timedelta(days=1), col)
        if cur is None or prev is None:
            return None
        out[name] = {"crack": rnd(cur), "chg": rnd(cur - prev), "avg_2019_2025": rnd(avg(date(2019, 1, 1), date(2025, 12, 31), col))}
    return out


def margins_bullet(m):
    d, j = m["diesel"], m["jet"]
    verb = lambda x: "rose" if x > 0 else "fell" if x < 0 else "held"
    txt = (f"Refining margins: the New York Harbor diesel crack {verb(d['chg'])} {money(abs(d['chg']))} to {money(d['crack'])} a barrel"
           f" over Brent on the week's average, {d['crack'] / d['avg_2019_2025']:.1f} times its 2019-2025 average,"
           f" and the Gulf Coast jet crack {verb(j['chg'])} to {money(j['crack'])}")
    return txt + " (EIA spot prices)."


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


PROPER = {w.lower(): w for w in (
    "Hormuz Iran Iranian Iraq Israel Israeli Saudi Arabia Arabian Oman Omani Gulf Yemen Yemeni Houthi Houthis Red Sea Suez "
    "Egypt Egyptian Panama Malacca Singapore Bosphorus Bosporus Turkey Turkish Russia Russian Ukraine Ukrainian China Chinese "
    "India Indian Qatar UAE Emirates Kuwait Bahrain Chabahar Bandar Abbas Fujairah Kharg Aden Djibouti Somalia Eritrea "
    "Europe European America American Washington Tehran Riyadh Trump Biden Hegseth Pentagon Navy OPEC NATO UN EU US USA UK "
    "IRGC CENTCOM LNG AIS F-16 Brent WTI Black Mediterranean Atlantic Pacific Africa Cape Good Hope Strait").split()}


def tidy_title(t):
    """GDELT titles come from URLs, all lower case: restore proper nouns and acronyms, cap the length."""
    words = []
    for i, w in enumerate(t.split()):
        core = w.strip(".,:;!?'\"()")
        fixed = PROPER.get(core.lower())
        if not fixed and len(core) > 4 and core.lower().endswith("s") and core.lower()[:-1] in PROPER:
            fixed = PROPER[core.lower()[:-1]] + "'s"          # "irans" in a URL slug is "Iran's"
        if core.lower() == "us" and i > 0:
            fixed = None                      # the pronoun, except at the start where it is the country
        if len(core) == 1 and core.isalpha() and core.lower() not in ("a", "i"):
            fixed = core.upper()              # "f fighter": the slug dropped the digits of "F-35"
        if fixed:
            w = w.replace(core, fixed)
        words.append(w)
    t = " ".join(words)
    if len(t) > 110:
        t = t[:110].rsplit(" ", 1)[0] + "..."
    return t[:1].upper() + t[1:]


def week_headlines(gdelt, w):
    """Most-cited incident reports, only when the GDELT snapshot covers this very week."""
    if not gdelt or gdelt.get("period", {}).get("start") != w.isoformat():
        return []
    items = []
    for c in gdelt.get("chokepoints", []):
        for it in c.get("items", []):
            if it.get("incident") and it.get("url", "").startswith("http"):
                t = (it.get("title") or "").strip()
                items.append({"chokepoint": c["id"], "title": tidy_title(t), "url": it["url"],
                              "domain": it.get("domain", ""), "articles": it.get("articles", 0)})
    seen, out = set(), []
    for it in sorted(items, key=lambda x: -x["articles"]):
        if it["url"] not in seen:
            seen.add(it["url"])
            out.append(it)
    return out[:4]


RADAR_WEEKS, RADAR_MIN_PASSES = 6, 4   # a change against the pre-war level needs a few passes, as on radar.html


def week_radar(radar, w):
    """Ships per pass this week, and the last six weeks against the pre-war passes of the same orbit tracks."""
    end = w + timedelta(days=6)
    out = {}
    for cp, passes in radar.items():
        cur = [p for p in passes if w <= p["date"] <= end]
        if not cur:
            continue
        window = [p for p in passes if end - timedelta(weeks=RADAR_WEEKS) < p["date"] <= end]
        before = now = used = 0
        for t in {p["track"] for p in window}:
            ref = [q["vessels"] for q in passes if q["track"] == t and PREWAR[0] <= q["date"] <= PREWAR[1]]
            if ref:
                recent = [p["vessels"] for p in window if p["track"] == t]
                before, now, used = before + sum(ref), now + statistics.mean(recent) * len(ref), used + len(recent)
        out[cp] = {"passes": len(cur), "vessels_mean": rnd(statistics.mean(p["vessels"] for p in cur), 0),
                   "window_passes": used,
                   "vs_prewar_pct": rnd(100 * (now / before - 1), 0) if before and used >= RADAR_MIN_PASSES else None}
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
        rows.append({"id": cp, "name": NAMES.get(cp, cp), "transits": int(r["x"]), "normal": float(math.floor(r["b"] + 0.5)),
                     "vs_normal_pct": rnd(-100 * r["gap"], 0), "prev_vs_normal_pct": rnd(-100 * p["gap"], 0) if p else None,
                     "per_day": rnd(r["x"] / 7), "S": rnd(r["S"]), "S_prev": rnd(p["S"]) if p else None})
    return rows


# ---------------------------------------------------------------------------------------------- writing

def csi_bullet(c):
    if c["chg_1w"] is None:
        txt = f"The Chokepoint Stress Index stands at {c['value']:.1f} ({c['regime']}), with no reading the week before"
    elif abs(c["chg_1w"]) >= 0.5:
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


def radar_change(r):
    """Table cell: the change against the pre-war level, left out when it rests on too few passes.

    Briefs frozen before December 2026 compared the passes of the week alone and carry no window."""
    if r["vs_prewar_pct"] is None or r.get("window_passes", r["passes"]) < RADAR_MIN_PASSES:
        return ""
    return f", {fmt(r['vs_prewar_pct'], 0, '%', sign=True)} " + ("over six weeks " if "window_passes" in r else "") + "vs pre-war"


def radar_bullet(rad):
    parts = []
    for cp in ("hormuz", "bab_el_mandeb"):
        r = rad.get(cp)
        if r and r["vs_prewar_pct"] is not None:
            parts.append(f"{short(cp)} {r['vessels_mean']:.0f} ships per pass, {signed(r['vs_prewar_pct'], 0, '%')} "
                         f"over six weeks against the same orbit tracks before the war")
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
    if abs(c["chg_1w"] or 0) >= 2:
        lead = f"Stress index {'climbs' if c['chg_1w'] > 0 else 'eases'} to {c['value']:.1f}"
        return lead + (f", Brent {signed(px['brent_chg_pct'], 1, '%')} at {money(px['brent'])}" if px else "")
    lead = "Hormuz still shut" if shut else f"Stress index {'at' if c['chg_1w'] is None else 'steady at'} {c['value']:.1f}"
    return lead + (f", Brent {signed(px['brent_chg_pct'], 1, '%')} at {money(px['brent'])}" if px else "")


def week_context(inp, w):
    """Everything the brief says about week w, before any sentence is chosen."""
    csi, scores = inp["csi"], inp["scores"]
    prev = csi.get(w - timedelta(weeks=1))
    wts = inp["cfg"]["weights_mbd"]
    contrib = {cp: scores[cp][w]["S"] * wts[cp] for cp in wts if w in scores.get(cp, {})}
    total = sum(contrib.values()) or 1
    top = sorted(contrib, key=lambda k: -contrib[k])
    hist = [v for k, v in csi.items() if k <= w]
    c = {"value": rnd(csi[w]), "chg_1w": rnd(csi[w] - prev) if prev is not None else None, "regime": si.regime(csi[w]),
         "percentile": rnd(100 * sum(v <= csi[w] for v in hist) / len(hist), 0),
         "top": top[:3], "top_share": rnd(100 * contrib[top[0]] / total, 0) if top else 0}
    cape, cape_prev = inp["cape"].get(w), inp["cape"].get(w - timedelta(weeks=1))
    return {"csi": c, "flows": chokepoint_table(inp, w), "prices": week_prices(inp["prices"], w),
            "eia": week_eia(inp["eia"], w), "premium": week_premium(inp["premium"], w),
            "incidents": week_incidents(inp["incidents"], w, inp["cfg"]), "headlines": week_headlines(inp["gdelt"], w),
            "radar": week_radar(inp["radar"], w), "dark": week_dark(inp["gfw"], w),
            "margins": week_margins(inp.get("refined"), w),
            "cape": 100 * cape if cape is not None else None,
            "cape_prev": 100 * cape_prev if cape_prev is not None else None}


def candidates(inp, ctx):
    """Optional sentences as (salience, id, kind, text, change): change says how much the item moved on the week."""
    wts = inp["cfg"]["weights_mbd"]
    cand = []
    for r in ctx["flows"]:
        if r["prev_vs_normal_pct"] is None:
            continue
        move = abs(r["vs_normal_pct"] - r["prev_vs_normal_pct"])
        level = min(abs(r["vs_normal_pct"]), 100) / 100
        weight = wts[r["id"]] / max(wts.values())
        if abs(r["vs_normal_pct"]) >= 25 or move >= 15:
            cand.append((weight * (2 * level + move / 10), f"flow:{r['id']}", "flow", flow_bullet(r), move / 10))
    cape, cape_prev = ctx["cape"], ctx["cape_prev"]
    if cape is not None and abs(cape) >= 25:
        d = abs(cape - (cape_prev if cape_prev is not None else cape))
        cand.append((0.9 + d / 40, "cape", "cape", cape_bullet(cape, cape_prev), d / 30))   # weekly counts are noisy
    inc = ctx["incidents"]
    if inc and inc[0]["ratio"] and inc[0]["ratio"] >= 1.5 and inc[0]["incidents"] >= 10:
        cand.append((0.8 + min(inc[0]["ratio"], 6) / 3, f"incidents:{inc[0]['id']}", "incidents",
                     incident_bullet(inc, ctx["headlines"]), inc[0]["ratio"] - 1))
    eia = ctx["eia"]
    if eia:
        b = stocks_bullet(eia)
        com = abs((eia.get("stocks") or {}).get("chg_mb", 0))
        spr = abs((eia.get("spr") or {}).get("chg_mb", 0))
        if b:   # a steady SPR release is not news every week: commercial stocks drive the novelty test
            cand.append((0.4 + (com + spr / 2) / 4, "stocks", "stocks", b, com / 4))
    if ctx["radar"]:
        b = radar_bullet(ctx["radar"])
        if b:
            moves = [abs(r["vs_prewar_pct"]) / 25 for r in ctx["radar"].values() if r["vs_prewar_pct"] is not None]
            cand.append((1.0, "radar", "radar", b, max(moves, default=0)))
    if ctx["dark"] and ctx["dark"]["new"]:
        cand.append((1.6, "dark", "dark", dark_bullet(ctx["dark"]), 2.0))
    m = ctx.get("margins")
    if m and m["diesel"]["avg_2019_2025"]:
        level = m["diesel"]["crack"] / m["diesel"]["avg_2019_2025"]
        move = abs(m["diesel"]["chg"]) / 6
        cand.append((0.3 + move + max(0, level - 1.5) / 2, "margins", "margins", margins_bullet(m), move))
    return sorted(cand, key=lambda x: -x[0])


def pick(cand, last_ids=()):
    """Three optional sentences. An item already told last week loses half its weight unless it moved a lot,
    so a closure that does not change gives way to news, and the note does not repeat itself."""
    scored = sorted(((sal * (0.5 if cid in last_ids and chg < 1 else 1), cid, kind, text) for sal, cid, kind, text, chg in cand),
                    key=lambda x: -x[0])
    picked, kinds = [], []
    for _, cid, kind, text in scored:
        if kind != "flow" and kind in kinds:
            continue
        if kind == "flow" and kinds.count("flow") >= 2:
            continue
        picked.append((cid, kind, text))
        kinds.append(kind)
        if len(picked) >= 3:
            break
    return picked


def spark_series(inp, w, n=12):
    """Last n weeks of the index and of Brent (last daily close of each week), for the small charts."""
    out = []
    both = [p for p in inp["prices"] if p[1] is not None]
    for k in range(n - 1, -1, -1):
        wk = w - timedelta(weeks=k)
        if wk not in inp["csi"]:
            continue
        closes = [p[1] for p in both if wk <= p[0] <= wk + timedelta(days=6)]
        out.append({"w": wk.isoformat(), "csi": rnd(inp["csi"][wk]), "brent": closes[-1] if closes else None})
    return out


def published_ids(w):
    """Ids of the optional sentences in the published brief of week w, or None if there is none."""
    f = OUT_JSON / f"{w.isoformat()}.json"
    if not f.exists():
        return None
    b = json.loads(f.read_text(encoding="utf-8"))
    return {x["id"] for x in b["bullets"] if "id" in x}


def first_published(w, today):
    """Day the brief of week w first went online: set by the run that first writes it, then never changed.

    None for a brief written after the fact (--backfill), which was not published in its own time."""
    f = OUT_JSON / f"{w.isoformat()}.json"
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8")).get("published")
    return today.isoformat() if (today - w).days <= 6 + 14 else None


def build_brief(inp, w):
    if w not in inp["csi"]:
        return None
    ctx = week_context(inp, w)
    last_w = w - timedelta(weeks=1)
    last_ids = published_ids(last_w)
    if last_ids is None:     # no brief that week: what it would have said
        last_ids = {cid for cid, _, _ in pick(candidates(inp, week_context(inp, last_w)))} if last_w in inp["csi"] else set()
    picked = pick(candidates(inp, ctx), last_ids)
    c, px = ctx["csi"], ctx["prices"]
    bullets = [{"kind": "csi", "text": csi_bullet(c)}]
    bullets += [{"kind": kind, "id": cid, "text": text} for cid, kind, text in picked]
    if px:
        bullets.insert(1, {"kind": "prices", "text": price_bullet(px, ctx["premium"])})
    bullets = bullets[:5]
    end = w + timedelta(days=6)
    return {"week": w.isoformat(), "week_end": end.isoformat(), "published": first_published(w, datetime.now(UTC).date()),
            "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "title": title_for(c, px, ctx["flows"]), "bullets": bullets,
            "csi": c, "chokepoints": ctx["flows"], "cape_vs_normal_pct": rnd(ctx["cape"], 0),
            "prices": px, "eia": ctx["eia"], "premium": ctx["premium"], "incidents": ctx["incidents"],
            "headlines": ctx["headlines"], "radar": ctx["radar"], "dark": ctx["dark"], "margins": ctx.get("margins"), "spark": spark_series(inp, w)}


# --------------------------------------------------------------------------------------------- rendering

# Brief-specific rules; the shared look comes from docs/assets/comtrack.css and the header from docs/assets/site.js.
CSS = """
  main { max-width: 824px; }
  main h2 { margin-top: 64px; }
  .hd > div { display: block; }
  .brief { margin: 0 0 40px; }
  main .brief ul { list-style: none; padding: 0; margin: 0; max-width: none; }
  .brief li { margin: 0; padding: 14px max(0px, calc(100% - 58ch)) 14px 0; border-bottom: 1px solid var(--border); }
  .brief li:first-child { padding-top: 0; }
  .brief li:first-child { font-size: 17.5px; }
  main .archive { list-style: none; padding: 0; max-width: none; }
  .archive li { display: flex; gap: 14px; padding: 10px 0; border-bottom: 1px solid var(--border); margin: 0; }
  .archive .d { color: var(--text-3); font-size: 13px; font-variant-numeric: tabular-nums; min-width: 150px; }
  .sparks { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 330px), 1fr)); gap: 24px 40px; margin: 0 0 8px; }
  .spark { margin: 0; padding: 0 0 6px; }
  .spark figcaption { font-size: 14px; font-weight: 600; }
  .spark text { font-size: 12px; }
  .spark text.v { font-size: 13px; font-weight: 650; fill: var(--text); }
  .pager { display: flex; justify-content: space-between; gap: 12px; font-size: 14px; margin: 28px 0 36px; }
"""

E = html.escape


def page(title, desc, body, canonical, brief_link=True):
    """Full HTML page; the head carries the same sharing tags and icons as the rest of the site."""
    og_type = "article" if brief_link else "website"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: https://server.arcgisonline.com; font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'">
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
<meta property="og:image:alt" content="Map of the oil chokepoints: tankers seen on AIS in the latest week against a normal week">
<meta name="twitter:card" content="summary_large_image">
<meta name="author" content="Jules Ventre">
<link rel="icon" href="../favicon.ico" sizes="any">
<link rel="icon" href="../favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="../apple-touch-icon.png">
<link rel="alternate" type="application/rss+xml" title="Comtrack weekly brief" href="{SITE}/brief/feed.xml">
<link rel="stylesheet" href="../assets/comtrack.css">
<script src="../assets/site.js"></script>
<style>{CSS}</style>
</head>
<body>
<main>
{body}
  <p class="note">Written automatically from the data every Monday after the weekly collection: each sentence is a fixed
  template filled with that week's numbers, and the rules that choose the sentences are in
  <a href="https://github.com/julesvntr/comtrack/blob/main/analysis/weekly_brief.py">analysis/weekly_brief.py</a>.
  No human or language-model editing. Sources: IMF PortWatch (transits), GDELT Project (incidents), U.S. EIA and the Federal Reserve Board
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


def spark_svg(points, key, label, unit_fmt, color):
    """Small line chart of one series over the last weeks, last point labelled; inline SVG, no script."""
    pts = [(i, p[key]) for i, p in enumerate(points) if p.get(key) is not None]
    if len(pts) < 2:
        return ""
    W, H, pad = 360, 100, 6
    lo, hi = min(v for _, v in pts), max(v for _, v in pts)
    span = (hi - lo) or 1
    n = max(len(points) - 1, 1)
    xy = [(pad + (W - 2 * pad - 70) * i / n, pad + 20 + (H - 2 * pad - 36) * (1 - (v - lo) / span)) for i, v in pts]
    path = " ".join(f"{'M' if k == 0 else 'L'}{x:.1f},{y:.1f}" for k, (x, y) in enumerate(xy))
    x1, y1 = xy[-1]
    first, last = points[pts[0][0]]["w"], points[pts[-1][0]]["w"]
    return (f'<figure class="spark"><figcaption>{E(label)}</figcaption>'
            f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{E(label)}, {len(pts)} weeks to {last}: last {unit_fmt(pts[-1][1])}">'
            f'<path d="{path}" fill="none" stroke="{color}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>'
            f'<circle cx="{x1:.1f}" cy="{y1:.1f}" r="3.2" fill="{color}"/>'
            f'<text x="{x1 + 8:.1f}" y="{y1 + 4:.1f}" class="v">{E(unit_fmt(pts[-1][1]))}</text>'
            f'<text x="{pad}" y="{H - 2}" class="a">{E(fmt_day(date.fromisoformat(first))[:-5])}</text>'
            f'<text x="{W - 70 - pad}" y="{H - 2}" class="a" text-anchor="end">{E(fmt_day(date.fromisoformat(last))[:-5])}</text>'
            f'<text x="{W - 4}" y="{pad + 5}" class="a" text-anchor="end">high {E(unit_fmt(hi))}</text>'
            f'<text x="{W - 4}" y="{H - 2}" class="a" text-anchor="end">low {E(unit_fmt(lo))}</text>'
            "</svg></figure>")


# Filled and shown by site.js only when transits are paused; on the page of the latest brief, not on the archive.
PAUSE_NOTICE = '  <p class="lead" data-pause="No new brief is published until transit counts resume." style="margin-top:14px" hidden></p>'


def brief_body(b, notice=False):
    w = date.fromisoformat(b["week"])
    published = f' Published {E(fmt_day(date.fromisoformat(b["published"])))}.' if b["published"] else ""
    out = [f"  <div class=\"hd\">\n    <h1>{E(b['title'])}</h1>",
           f'    <div><div class="stamp">Weekly brief for the week of {E(fmt_span(w))}.{published} Data to {E(fmt_day(date.fromisoformat(b["week_end"])))}.</div></div>\n  </div>',
           *([PAUSE_NOTICE] if notice else []),
           '  <div class="brief"><ul>']
    out += [f"    <li>{E(x['text'])}</li>" for x in b["bullets"]]
    out.append("  </ul></div>")
    sp = b.get("spark") or []
    if sp:
        out.append('  <div class="sparks">'
                   + spark_svg(sp, "csi", f"Stress index, last {len(sp)} weeks", lambda v: f"{v:.1f}", "var(--accent)")
                   + spark_svg(sp, "brent", f"Brent, weekly close, last {len(sp)} weeks", lambda v: f"${v:.0f}", "var(--text)")
                   + "</div>")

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
                     f"{r['passes']} passes" + radar_change(r)))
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
        pub = (f"\n    <pubDate>{format_datetime(datetime.combine(date.fromisoformat(b['published']), time(6, 0), tzinfo=UTC))}</pubDate>"
               if b["published"] else "")
        link = f"{SITE}/brief/{b['week']}.html"
        desc = "<ul>" + "".join(f"<li>{E(x['text'])}</li>" for x in b["bullets"]) + "</ul>"
        items.append(f"""  <item>
    <title>{E(b['title'])}</title>
    <link>{link}</link>
    <guid isPermaLink="true">{link}</guid>{pub}
    <description>{E(desc)}</description>
  </item>""")
    last = max((b["published"] for b in briefs if b["published"]), default=date.today().isoformat())
    built = format_datetime(datetime.combine(date.fromisoformat(last), time(6, 0), tzinfo=UTC))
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
                 f'    <span>{f"<a href=\"{older["week"]}.html\">Previous: week of {E(fmt_day(date.fromisoformat(older["week"])))}</a>" if older else ""}</span>',
                 '    <a href="./">All briefs</a>',
                 f'    <span>{f"<a href=\"{newer["week"]}.html\">Next: week of {E(fmt_day(date.fromisoformat(newer["week"])))}</a>" if newer else ""}</span>',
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
    body = (brief_body(latest, notice=True) + f'\n  <p><a href="{latest["week"]}.html">Permalink to this brief</a>. '
            '<a href="feed.xml">Subscribe by RSS</a>.</p>\n' + "\n".join(arch))
    (OUT_HTML / "index.html").write_text(
        page("Weekly oil chokepoint brief | Comtrack",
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


# First weeks (Monday) of transits after a pause, once their level has been compared by hand with the counts before it.
# A new AIS provider can count more or fewer ships at the same traffic, which a brief would report as a move.
COMPARED_RESUMPTIONS = ()


def resumption_to_compare(weeks, compared=COMPARED_RESUMPTIONS):
    """First week after a gap longer than the pause rule that nobody has compared yet, else None."""
    for a, b in itertools.pairwise(sorted(weeks)):
        if (b - a).days - 7 > PAUSE_DAYS and b.isoformat() not in compared:
            return b
    return None


def due(w, today):
    """Whether the run of this day writes the brief of week w, the latest one with transits.

    A brief is rewritten while its week is the latest one a source on time can give (two weeks), which completes a
    brief written early. After that it stays as published, and a week older than the pause rule gets none."""
    end = w + timedelta(days=6)
    if (OUT_JSON / f"{w.isoformat()}.json").exists():
        return (today - end).days <= 14
    return not transits_paused(end, today)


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
        resumed = resumption_to_compare(inp["transits"]["hormuz"])
        if not a.backfill and resumed:
            print(f"[brief] transits resumed in the week of {resumed} after a pause: compare them with the counts before it, "
                  "then add that week to COMPARED_RESUMPTIONS; no brief until then")
            weeks = []
        elif not a.backfill and not due(weeks[-1], datetime.now(UTC).date()):
            print(f"[brief] no transits after the week of {weeks[-1]}: no new brief, published ones left as they are")
            weeks = []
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
