"""Collecteur hebdomadaire des incidents autour des goulets pétroliers, à partir de GDELT Events 2.0.

GDELT publie toutes les 15 minutes un fichier des événements extraits de la presse mondiale, chacun
codé (typologie CAMEO : attaque, coercition, menace...), géolocalisé et rattaché à l'article source.
Pour la dernière semaine complète (lundi à dimanche, UTC), le collecteur :
  - télécharge les 672 fichiers de la semaine (data.gdeltproject.org, sans clé ni quota) ;
  - garde les événements localisés précisément (ville ou lieu, pas un centroïde de pays) dans le
    rayon d'un goulet ET dont l'adresse de l'article contient un mot maritime (tanker, navy, port...)
    sans mot exclu (sport, huile de palme...) ;
  - les classe (code CAMEO, puis mots de l'adresse) en attaque, saisie, coercition, perturbation,
    militaire, contestation, sanctions ou simple actualité, et dédoublonne par article.

Paramètres dans docs/data/gdelt_config.json. Écrit docs/data/gdelt.json (lu par la carte) et met à
jour docs/data/gdelt_history.csv (une ligne par semaine et par goulet). GDELT_WEEKS=n (variable
d'environnement) traite les n dernières semaines, pour amorcer l'historique.

Pourquoi les fichiers bruts plutôt que l'API DOC de GDELT : depuis GitHub Actions, l'API DOC renvoie
une erreur 429 à la plupart des requêtes (adresses IP partagées), les fichiers statiques non.
"""
import csv
import io
import json
import math
import os
import re
import statistics
import sys
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "docs" / "data"
FILE_URL = "http://data.gdeltproject.org/gdeltv2/{ts}.export.CSV.zip"
UA = {"User-Agent": "comtrack-collector (github.com/julesvntr/comtrack)"}
WORKERS = 8
KEEP_ITEMS = 40  # articles publiés par goulet dans gdelt.json

# Colonnes du format GDELT Events 2.0 (61 colonnes, séparateur tabulation)
C_ROOT, C_GOLDSTEIN, C_NARTICLES = 28, 30, 33
C_GEO_TYPE, C_GEO_NAME, C_LAT, C_LON, C_ADDED, C_URL = 51, 52, 56, 57, 59, 60
PRECISE_GEO = {"3", "4"}  # 3 = ville US, 4 = ville ou lieu hors US ; 1, 2, 5 = pays ou région

HISTORY_COLS = ["semaine", "chokepoint", "articles", "incidents", "attaque", "saisie", "coercition",
                "perturbation", "militaire", "contestation", "sanctions"]


# --- configuration ---------------------------------------------------------------------------

def load_config():
    cfg = json.loads((DATA / "gdelt_config.json").read_text(encoding="utf-8"))
    chokes = json.loads((DATA / "chokepoints.json").read_text(encoding="utf-8"))["chokepoints"]
    return cfg, chokes


def word_regex(words):
    """Mots -> regex à frontières de mot, formes simples tolérées (s, es, ed, ing)."""
    alt = "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True))
    return re.compile(r"(?<![a-z])(?:" + alt + r")(?:s|es|ed|ing)?(?![a-z])")


def prepare(cfg, chokes):
    zones = []
    for c in chokes:
        r = cfg["radius_km"].get(c["id"])
        if r is None:
            continue
        lat, lon = c["center"]
        dlat = r / 111.0
        dlon = r / (111.0 * max(math.cos(math.radians(lat)), 0.1))
        zones.append({"id": c["id"], "name": c["name"], "lat": lat, "lon": lon, "r": r,
                      "box": (lat - dlat, lat + dlat, lon - dlon, lon + dlon)})
    return {"zones": zones, "maritime": word_regex(cfg["maritime_words"]),
            "exclude": word_regex(cfg.get("exclude_words") or ["\x00"]),
            "tags": {t: word_regex(w) for t, w in cfg["url_tags"].items()},
            "cameo": cfg["cameo_categories"], "rank": {c: i for i, c in enumerate(cfg["severity"])},
            "incident": set(cfg["incident_categories"])}


# --- outils ----------------------------------------------------------------------------------

def haversine_km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(a))


def url_text(url):
    """Chemin de l'URL en minuscules, séparateurs ramenés à des tirets (base des filtres par mots)."""
    path = urlparse(url).path.lower()
    return re.sub(r"(?:%20|[_+.])+", "-", path)


def headline(url):
    """Titre lisible tiré de l'adresse : le segment le plus long qui contient au moins trois mots."""
    best = ""
    for s in (unquote(s) for s in urlparse(url).path.split("/") if s):
        s = re.sub(r"\.(html?|php|aspx?|cms|ece)$", "", s.split("=")[0], flags=re.I)
        s = re.sub(r"[^\w\s+'’-]", "", s).replace("’", "'").strip()
        words = [w for w in re.split(r"[-_+\s]+", s) if w and not re.fullmatch(r"\d+|[0-9a-f]{8,}", w, re.I)]
        if len(words) >= 3 and len(" ".join(words)) > len(best):
            best = " ".join(words)
    if not best:
        return None
    best = best[:140]
    return best[0].upper() + best[1:]


def iso_added(s):
    try:
        return datetime.strptime(s, "%Y%m%d%H%M%S").strftime("%Y-%m-%dT%H:%MZ")
    except ValueError:
        return None


def week_bounds(now=None, weeks_back=1):
    """Lundi 00:00 UTC de la semaine complète visée (weeks_back=1 : la dernière) et lundi suivant."""
    now = now or datetime.now(timezone.utc)
    this_monday = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    start = this_monday - timedelta(weeks=weeks_back)
    return start, start + timedelta(weeks=1)


def slots(start, end):
    t = start
    while t < end:
        yield t.strftime("%Y%m%d%H%M%S")
        t += timedelta(minutes=15)


# --- filtrage et classement ------------------------------------------------------------------

def categorize(root, url_t, prep):
    """Catégorie la plus grave entre le code CAMEO et les mots de l'adresse, plus les étiquettes."""
    tags = [t for t, rx in prep["tags"].items() if rx.search(url_t)]
    cands = tags + ([prep["cameo"][root]] if root in prep["cameo"] else [])
    cat = min(cands, key=lambda c: prep["rank"].get(c, 99)) if cands else "actualité"
    return cat, tags


def match_rows(lines, prep):
    """Lignes du fichier Events -> événements retenus, chacun rattaché à un goulet."""
    out = []
    for line in lines:
        f = line.rstrip("\r\n").split("\t")
        if len(f) < 61 or f[C_GEO_TYPE] not in PRECISE_GEO:
            continue
        try:
            lat, lon = float(f[C_LAT]), float(f[C_LON])
        except ValueError:
            continue
        for z in prep["zones"]:
            a, b, c, d = z["box"]
            if not (a <= lat <= b and c <= lon <= d):
                continue
            if haversine_km(lat, lon, z["lat"], z["lon"]) > z["r"]:
                continue
            url = f[C_URL]
            ut = url_text(url)
            if not prep["maritime"].search(ut) or prep["exclude"].search(ut):
                break
            cat, tags = categorize(f[C_ROOT], ut, prep)
            try:
                n_art, gold = int(f[C_NARTICLES] or 0), float(f[C_GOLDSTEIN] or 0)
            except ValueError:
                n_art, gold = 0, 0.0
            out.append({"zone": z["id"], "url": url, "date": iso_added(f[C_ADDED]), "lat": round(lat, 3),
                        "lon": round(lon, 3), "place": f[C_GEO_NAME], "category": cat, "tags": tags,
                        "articles": n_art, "goldstein": gold})
            break
    return out


def parse_zip(payload):
    with zipfile.ZipFile(io.BytesIO(payload)) as z:
        with z.open(z.namelist()[0]) as fh:
            return list(io.TextIOWrapper(fh, encoding="utf-8", errors="replace"))


def fetch_slot(ts, prep, retries=3):
    """Un fichier de 15 minutes -> événements retenus. None si le fichier manque (GDELT a quelques trous)."""
    url = FILE_URL.format(ts=ts)
    err = None
    for _ in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=60) as r:
                return match_rows(parse_zip(r.read()), prep)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            err = e
        except Exception as e:
            err = e
    print(f"[gdelt] {ts} illisible : {err}", file=sys.stderr)
    return None


def merge(events, prep):
    """Un article produit souvent plusieurs événements, et une dépêche est reprise par plusieurs sites :
    une seule entrée par goulet et par titre (ou par adresse quand aucun titre n'est lisible)."""
    by = {}
    for e in events:
        k = (e["zone"], (headline(e["url"]) or e["url"]).lower())
        cur = by.get(k)
        if cur is None:
            by[k] = dict(e, events=1)
            continue
        cur["events"] += 1
        cur["articles"] = max(cur["articles"], e["articles"])
        cur["tags"] = sorted(set(cur["tags"]) | set(e["tags"]))
        if prep["rank"].get(e["category"], 99) < prep["rank"].get(cur["category"], 99):
            cur.update(category=e["category"], lat=e["lat"], lon=e["lon"], place=e["place"])
        if e["date"] and (not cur["date"] or e["date"] < cur["date"]):
            cur["date"] = e["date"]
    return list(by.values())


# --- agrégation ------------------------------------------------------------------------------

def summarize_zone(items, prep):
    counts = {}
    for it in items:
        counts[it["category"]] = counts.get(it["category"], 0) + 1
    incidents = sum(1 for it in items if it["category"] in prep["incident"])
    return len(items), incidents, counts


def alert_level(history_rows, zone, week, incidents):
    """Incidents de la semaine contre la médiane des 12 semaines précédentes (au moins 4 connues)."""
    prev = sorted((r["semaine"], int(r["incidents"])) for r in history_rows
                  if r["chokepoint"] == zone and r["semaine"] < week)
    prev = [v for _, v in prev[-12:]]
    if len(prev) < 4:
        return "n.d.", None
    base = statistics.median(prev)
    if base == 0:
        return ("élevé" if incidents >= 3 else "normal"), None
    ratio = round(incidents / base, 2)
    if ratio >= 2 and incidents >= 3:
        return "élevé", ratio
    if ratio >= 1.3 and incidents >= 3:
        return "en hausse", ratio
    return "normal", ratio


def read_history(path):
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_history(path, rows):
    rows = sorted(rows, key=lambda r: (r["semaine"], r["chokepoint"]))
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=HISTORY_COLS)
        w.writeheader()
        w.writerows(rows)


def history_row(week, zone, items, prep):
    n, inc, counts = summarize_zone(items, prep)
    row = {"semaine": week, "chokepoint": zone, "articles": n, "incidents": inc}
    for c in HISTORY_COLS[4:]:
        row[c] = counts.get(c, 0)
    return row


def collect_week(start, end, prep, fetcher=fetch_slot, workers=WORKERS):
    stamps = list(slots(start, end))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(lambda ts: fetcher(ts, prep), stamps))
    missing = sum(1 for r in results if r is None)
    events = [e for r in results if r for e in r]
    return merge(events, prep), len(stamps), missing


def build(items, start, end, files, missing, prep, history_rows):
    week = start.date().isoformat()
    out = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "source": "GDELT Project, Events 2.0 (événements extraits de la presse mondiale)",
           "period": {"start": week, "end": (end - timedelta(days=1)).date().isoformat()},
           "files": files, "files_missing": missing, "chokepoints": []}
    for z in prep["zones"]:
        zi = [it for it in items if it["zone"] == z["id"]]
        n, inc, counts = summarize_zone(zi, prep)
        level, ratio = alert_level(history_rows, z["id"], week, inc)
        zi.sort(key=lambda it: (prep["rank"].get(it["category"], 99), -it["articles"], it["date"] or ""))
        pub = [{"title": headline(it["url"]), "url": it["url"],
                "domain": urlparse(it["url"]).netloc.removeprefix("www."), "date": it["date"],
                "lat": it["lat"], "lon": it["lon"], "place": it["place"], "category": it["category"],
                "incident": it["category"] in prep["incident"], "tags": it["tags"], "articles": it["articles"]}
               for it in zi[:KEEP_ITEMS]]
        out["chokepoints"].append({"id": z["id"], "name": z["name"], "center": [z["lat"], z["lon"]],
                                   "radius_km": z["r"], "articles": n, "incidents": inc, "counts": counts,
                                   "level": level, "ratio": ratio, "items": pub})
    return out


def main():
    cfg, chokes = load_config()
    prep = prepare(cfg, chokes)
    weeks = max(1, int(os.environ.get("GDELT_WEEKS", "1")))
    hist_path = DATA / "gdelt_history.csv"
    history = read_history(hist_path)
    out = None
    for back in range(weeks, 0, -1):  # du plus ancien au plus récent, pour que le niveau voie l'historique
        start, end = week_bounds(weeks_back=back)
        items, files, missing = collect_week(start, end, prep)
        week = start.date().isoformat()
        print(f"[gdelt] semaine du {week} : {files - missing}/{files} fichiers, {len(items)} articles retenus")
        if files - missing < files * 0.8:
            print(f"[gdelt] semaine du {week} trop incomplète, ignorée", file=sys.stderr)
            continue
        out = build(items, start, end, files, missing, prep, history)
        history = [r for r in history if r["semaine"] != week]
        history += [history_row(week, z["id"], [i for i in items if i["zone"] == z["id"]], prep)
                    for z in prep["zones"]]
    if out is None:
        print("[gdelt] aucune semaine exploitable, fichiers précédents conservés", file=sys.stderr)
        sys.exit(1)
    (DATA / "gdelt.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    write_history(hist_path, history)
    for c in out["chokepoints"]:
        print(f"[gdelt] {c['id']}: {c['articles']} articles, {c['incidents']} incidents, niveau {c['level']}, {c['counts']}")


if __name__ == "__main__":
    main()
