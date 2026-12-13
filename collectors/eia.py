"""Collecteur hebdomadaire des fondamentaux pétrole publiés par l'EIA (Energy Information Administration).

Séries suivies (définies dans docs/data/eia_series.json) : prix spot Brent et WTI, stocks commerciaux
de brut américains, réserve stratégique (SPR), production, importations et exportations de brut.

Deux modes d'accès, choisis automatiquement :
  - EIA_API_KEY présent : API v2 de l'EIA (endpoint seriesid), clé gratuite sur eia.gov/opendata ;
  - sinon : fichiers historiques publics de l'EIA (hist_xls), sans clé.

Écrit docs/data/eia.json, lu par la carte. Une série en échec n'arrête pas les autres : elle est
marquée en erreur dans le fichier et l'ancienne valeur est conservée si elle existe.
"""
import json
import os
import sys
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "docs" / "data"
API_URL = "https://api.eia.gov/v2/seriesid/PET.{sid}.W?api_key={key}"
XLS_URL = "https://www.eia.gov/dnav/pet/hist_xls/{sid}w.xls"
KEEP_FROM = "2019-01-01"  # même profondeur que PortWatch, pour l'analyse passages contre prix
UA = {"User-Agent": "comtrack-collector (github.com/julesvntr/comtrack)"}


def load_series():
    return json.loads((DATA / "eia_series.json").read_text(encoding="utf-8"))["series"]


def fetch(url, timeout=60):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def parse_api(payload):
    """Réponse JSON de l'API v2 -> liste [(date ISO, valeur)] triée."""
    data = json.loads(payload)["response"]["data"]
    out = []
    for row in data:
        v = row.get("value")
        if v is None or v == "":
            continue
        out.append((str(row["period"])[:10], float(v)))
    return sorted(out)


def excel_date(serial):
    return (date(1899, 12, 30) + timedelta(days=int(serial))).isoformat()


def parse_rows(rows):
    """Lignes de la feuille 'Data 1' -> liste [(date ISO, valeur)].

    Les trois premières lignes sont des en-têtes ; on garde toute ligne dont la première cellule
    est une date Excel (nombre) et la seconde un nombre, ce qui résiste à un changement d'en-tête.
    """
    out = []
    for r in rows:
        if len(r) < 2:
            continue
        d, v = r[0], r[1]
        if isinstance(d, (int, float)) and isinstance(v, (int, float)) and d > 1000:
            out.append((excel_date(d), float(v)))
    return sorted(out)


def parse_xls(payload):
    import xlrd  # importé ici pour pouvoir tester le reste sans la dépendance

    book = xlrd.open_workbook(file_contents=payload)
    sheet = book.sheet_by_name("Data 1")
    return parse_rows([sheet.row_values(i) for i in range(sheet.nrows)])


def get_series(sid, key):
    if key:
        return parse_api(fetch(API_URL.format(sid=sid, key=key))), "api"
    return parse_xls(fetch(XLS_URL.format(sid=sid))), "xls"


def summarize(points):
    """Dernière valeur, variation sur une semaine et sur un an (52 semaines)."""
    if not points:
        return {}
    last_d, last_v = points[-1]
    s = {"last_date": last_d, "last": last_v}
    if len(points) >= 2:
        s["chg_1w"] = round(last_v - points[-2][1], 3)
    if len(points) >= 53:
        prev = points[-53][1]
        s["chg_52w"] = round(last_v - prev, 3)
        if prev:
            s["chg_52w_pct"] = round(100 * (last_v / prev - 1), 2)
    return s


def build(series, key, getter=get_series, previous=None):
    previous = previous or {}
    out = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "source": "U.S. Energy Information Administration (EIA), données publiques",
           "series": []}
    for s in series:
        entry = {k: s[k] for k in ("id", "sid", "label", "unit", "group")}
        try:
            points, mode = getter(s["sid"], key)
            if not points:
                raise ValueError("série vide")
            entry.update({"mode": mode, "summary": summarize(points),
                          "points": [[d, v] for d, v in points if d >= KEEP_FROM]})
        except Exception as e:  # une série en échec ne bloque pas les autres
            print(f"[eia] {s['sid']} en échec : {e}", file=sys.stderr)
            old = previous.get(s["id"])
            if old and old.get("points"):
                entry.update({k: old[k] for k in ("mode", "summary", "points") if k in old})
            entry["error"] = str(e)[:200]
        out["series"].append(entry)
    return out


def main():
    key = os.environ.get("EIA_API_KEY") or None
    target = DATA / "eia.json"
    previous = {}
    if target.exists():
        previous = {s["id"]: s for s in json.loads(target.read_text(encoding="utf-8")).get("series", [])}
    out = build(load_series(), key, previous=previous)
    target.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    ok = sum(1 for s in out["series"] if "error" not in s)
    print(f"[eia] {ok}/{len(out['series'])} séries à jour")
    if ok == 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
