"""Analyse des passages de pétroliers à Ormuz (et aux autres goulets) face au Brent.

Entrées : docs/data/portwatch.csv (passages quotidiens IMF PortWatch) et docs/data/eia.json (prix
hebdomadaires EIA). Sortie : docs/data/analysis.json, lu par docs/analyse.html.

Tout est calculé en fréquence hebdomadaire, semaines finissant le vendredi comme les prix EIA
(moyenne des prix quotidiens de la semaine). Les passages sont la moyenne quotidienne de la semaine.
Aucune dépendance hors bibliothèque standard, pour tourner tel quel dans GitHub Actions.
"""
import csv
import json
import math
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "docs" / "data"
CHOKEPOINTS = ["hormuz", "bab_el_mandeb", "suez", "bonne_esperance", "malacca", "bosphore", "panama"]
CRISIS_START = "2026-03-01"   # premier jour où les passages visibles s'effondrent (frappes du 28/02)
MAX_LAG = 8                   # semaines

# Épisodes comparés : date de rupture, goulet touché, fenêtre (semaines) avant et après.
EVENTS = [
    {"id": "abqaiq", "label": "Attaque d'Abqaiq (Arabie saoudite)", "date": "2019-09-14",
     "chokepoint": "hormuz", "kind": "choc d'offre sans fermeture de détroit"},
    {"id": "redsea", "label": "Mer Rouge : attaques houthies", "date": "2023-12-15",
     "chokepoint": "bab_el_mandeb", "kind": "contournement possible par le Cap"},
    {"id": "war12", "label": "Guerre Israël-Iran de 12 jours", "date": "2025-06-13",
     "chokepoint": "hormuz", "kind": "menace sans baisse des passages"},
    {"id": "hormuz", "label": "Fermeture d'Ormuz", "date": CRISIS_START,
     "chokepoint": "hormuz", "kind": "pas de route maritime alternative"},
]
WINDOW = 6


def d(s):
    return date.fromisoformat(s)


def week_end(day):
    """Vendredi qui clôt la semaine du jour donné (convention EIA)."""
    return day + timedelta(days=(4 - day.weekday()) % 7)


def load_portwatch():
    weekly = defaultdict(lambda: defaultdict(list))
    with open(DATA / "portwatch.csv", newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            weekly[r["chokepoint"]][week_end(d(r["date"]))].append(float(r["n_tanker"]))
    out = {}
    for cp, weeks in weekly.items():
        # une semaine incomplète (moins de 7 jours) est écartée, sauf pour l'affichage de la dernière
        out[cp] = {w: sum(v) / len(v) for w, v in weeks.items() if len(v) == 7}
    return out


def load_eia():
    js = json.loads((DATA / "eia.json").read_text(encoding="utf-8"))
    return {s["id"]: {d(p[0]): p[1] for p in s.get("points", [])} for s in js["series"]}


def pearson(x, y):
    n = len(x)
    if n < 3:
        return None
    mx, my = sum(x) / n, sum(y) / n
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
    sxx = sum((a - mx) ** 2 for a in x)
    syy = sum((b - my) ** 2 for b in y)
    if sxx == 0 or syy == 0:
        return None
    return sxy / math.sqrt(sxx * syy)


def mean(v):
    return sum(v) / len(v) if v else None


def rnd(x, k=3):
    return None if x is None else round(x, k)


def cross_corr(weeks, flows, price, max_lag):
    """Corrélation entre variation des passages en t et variation du log-Brent en t+lag.

    lag > 0 : les passages précèdent le prix ; lag < 0 : le prix précède les passages.
    Variations hebdomadaires, pour éviter la corrélation fallacieuse entre séries en niveau.
    """
    df = {}
    dp = {}
    for a, b in zip(weeks, weeks[1:]):
        if (b - a).days == 7 and a in flows and b in flows and a in price and b in price:
            df[b] = flows[b] - flows[a]
            dp[b] = math.log(price[b]) - math.log(price[a])
    keys = sorted(df)
    res = []
    for lag in range(-max_lag, max_lag + 1):
        x, y = [], []
        for k in keys:
            k2 = k + timedelta(weeks=lag)
            if k2 in dp:
                x.append(df[k])
                y.append(dp[k2])
        r = pearson(x, y)
        res.append({"lag": lag, "r": rnd(r), "n": len(x)})
    n = len(keys)
    return res, (1.96 / math.sqrt(n) if n else None)


def window_mean(series, center, before, weeks):
    ks = sorted(series)
    if before:
        sel = [series[k] for k in ks if center - timedelta(weeks=weeks) <= k < center]
    else:
        sel = [series[k] for k in ks if center < k <= center + timedelta(weeks=weeks)]
    return mean(sel)


def pct(a, b):
    return None if a in (None, 0) or b is None else 100 * (b / a - 1)


def event_table(pw, eia):
    out = []
    brent = eia.get("brent", {})
    for ev in EVENTS:
        c = week_end(d(ev["date"]))
        fl = pw.get(ev["chokepoint"], {})
        f0, f1 = window_mean(fl, c, True, WINDOW), window_mean(fl, c, False, WINDOW)
        p0, p1 = window_mean(brent, c, True, WINDOW), window_mean(brent, c, False, WINDOW)
        # pic du Brent dans les 6 semaines suivantes, par rapport à la moyenne d'avant
        after = [v for k, v in brent.items() if c <= k <= c + timedelta(weeks=WINDOW)]
        peak = max(after) if after else None
        out.append({**ev, "flows_before": rnd(f0, 1), "flows_after": rnd(f1, 1),
                    "flows_chg_pct": rnd(pct(f0, f1), 1), "brent_before": rnd(p0, 2),
                    "brent_after": rnd(p1, 2), "brent_chg_pct": rnd(pct(p0, p1), 1),
                    "brent_peak_pct": rnd(pct(p0, peak), 1), "complete": f1 is not None and p1 is not None})
    return out


def regime_stats(weeks, pw, eia):
    brent, wti = eia.get("brent", {}), eia.get("wti", {})
    h = pw.get("hormuz", {})
    cs = d(CRISIS_START)
    out = {}
    for name, sel in (("avant", lambda w: w < cs), ("crise", lambda w: w >= week_end(cs) + timedelta(weeks=1))):
        ws = [w for w in weeks if sel(w) and w in h and w in brent]
        x = [h[w] for w in ws]
        y = [brent[w] for w in ws]
        spread = [brent[w] - wti[w] for w in ws if w in wti]
        out[name] = {"weeks": len(ws), "from": ws[0].isoformat() if ws else None,
                     "to": ws[-1].isoformat() if ws else None,
                     "hormuz_mean": rnd(mean(x), 1), "brent_mean": rnd(mean(y), 2),
                     "brent_min": rnd(min(y), 2) if y else None, "brent_max": rnd(max(y), 2) if y else None,
                     "brent_vol_ann_pct": rnd(vol(y), 1), "spread_mean": rnd(mean(spread), 2),
                     "spread_max": rnd(max(spread), 2) if spread else None,
                     "brent_vol_52w_pct": rnd(vol(y[-53:]), 1),
                     "corr_levels": rnd(pearson(x, y))}
    return out


def vol(prices):
    r = [math.log(b / a) for a, b in zip(prices, prices[1:]) if a and b]
    if len(r) < 3:
        return None
    m = mean(r)
    return 100 * math.sqrt(sum((v - m) ** 2 for v in r) / (len(r) - 1)) * math.sqrt(52)


def yoy(series, w):
    prev = w - timedelta(weeks=52)
    return pct(series.get(prev), series.get(w)) if prev in series and w in series else None


def build():
    pw = load_portwatch()
    eia = load_eia()
    brent, wti = eia.get("brent", {}), eia.get("wti", {})
    weeks = sorted(set(pw.get("hormuz", {})) | set(brent))
    cs = d(CRISIS_START)
    pre_weeks = [w for w in weeks if w < cs]

    lags, band = cross_corr(pre_weeks, pw["hormuz"], brent, MAX_LAG)
    # même calcul pour les autres goulets, au décalage 0 et au meilleur décalage
    others = {}
    for cp in CHOKEPOINTS:
        res, b = cross_corr(pre_weeks, pw.get(cp, {}), brent, MAX_LAG)
        valid = [r for r in res if r["r"] is not None]
        best = max(valid, key=lambda r: abs(r["r"])) if valid else None
        others[cp] = {"r0": next((r["r"] for r in res if r["lag"] == 0), None),
                      "best_lag": best and best["lag"], "best_r": best and best["r"], "band": rnd(b)}

    # écart moyen des passages en crise par rapport aux mêmes semaines de l'année d'avant
    crisis_yoy = {}
    for cp in CHOKEPOINTS:
        s = pw.get(cp, {})
        vals = [yoy(s, w) for w in weeks if w >= week_end(cs) + timedelta(weeks=1)]
        vals = [v for v in vals if v is not None]
        crisis_yoy[cp] = rnd(mean(vals), 1)

    series = []
    for w in weeks:
        row = {"w": w.isoformat()}
        for cp in CHOKEPOINTS:
            v = pw.get(cp, {}).get(w)
            row[cp] = rnd(v, 2)
        row["brent"] = brent.get(w)
        row["wti"] = wti.get(w)
        series.append(row)

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "crisis_start": CRISIS_START,
        "brent_from": min(brent).isoformat() if brent else None,
        "series": series,
        "regimes": regime_stats(weeks, pw, eia),
        "cross_corr_hormuz": {"sample": "avant crise", "lags": lags, "band95": rnd(band)},
        "cross_corr_others": others,
        "crisis_yoy_pct": crisis_yoy,
        "events": event_table(pw, eia),
        "sources": "IMF PortWatch (passages AIS), U.S. Energy Information Administration (prix spot)",
    }


def main():
    out = build()
    (DATA / "analysis.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")),
                                        encoding="utf-8")
    r = out["regimes"]
    print(f"[analyse] {len(out['series'])} semaines ; Brent depuis {out['brent_from']} ; "
          f"Ormuz {r['avant']['hormuz_mean']} -> {r['crise']['hormuz_mean']} pétroliers/jour")


if __name__ == "__main__":
    main()
