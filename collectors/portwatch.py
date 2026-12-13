"""Collecteur des comptages quotidiens de passages aux goulets publiés par IMF PortWatch.

PortWatch (FMI, à partir des données AIS satellitaires et terrestres de la UN Global Platform) publie,
pour 28 goulets et depuis 2019, le nombre de navires par type et leur capacité estimée. On en garde
les pétroliers et le total pour les goulets définis dans docs/data/chokepoints.json (champ
portwatch_id). C'est la source principale des comptages : elle couvre Ormuz, Bab el-Mandeb et Suez,
où l'AIS terrestre gratuit ne voit presque rien.

Accès : API ArcGIS publique, sans clé. Licence : réutilisation et redistribution autorisées avec
attribution (conditions du FMI). Citation : "Sources: UN Global Platform; IMF PortWatch (portwatch.imf.org)".

Écrit docs/data/portwatch.csv : date, chokepoint, n_tanker, capacity_tanker, n_total.
L'historique complet est relu à chaque exécution, ce qui intègre les révisions de PortWatch.
"""
import csv
import json
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "docs" / "data"
URL = ("https://services9.arcgis.com/weJ1QsnbMYJlCHdG/ArcGIS/rest/services/"
       "Daily_Chokepoints_Data/FeatureServer/0/query")
FIELDS = ["date", "portid", "n_tanker", "capacity_tanker", "n_total"]
PAGE = 2000
UA = {"User-Agent": "comtrack-collector (github.com/julesvntr/comtrack)"}


def load_chokepoints():
    return json.loads((DATA / "chokepoints.json").read_text(encoding="utf-8"))["chokepoints"]


def fetch_json(params):
    url = URL + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        data = json.loads(r.read())
    if "error" in data:
        raise RuntimeError(f"ArcGIS : {data['error']}")
    return data


def fetch_all(portids, fetch=fetch_json):
    """Toutes les lignes des goulets demandés, en paginant (resultOffset)."""
    where = "portid IN (" + ",".join("'" + p + "'" for p in portids) + ")"
    rows, offset = [], 0
    while True:
        data = fetch({"where": where, "outFields": ",".join(FIELDS), "orderByFields": "date ASC,portid ASC",
                      "resultOffset": offset, "resultRecordCount": PAGE, "returnGeometry": "false", "f": "json"})
        feats = data.get("features", [])
        rows.extend(f["attributes"] for f in feats)
        if not feats or not data.get("exceededTransferLimit"):
            return rows
        offset += len(feats)


def to_records(rows, id_map):
    """Lignes ArcGIS -> [(date, goulet, n_tanker, capacity_tanker, n_total)] triées, sans doublon."""
    seen = {}
    for r in rows:
        cp = id_map.get(r.get("portid"))
        d = r.get("date")
        if cp is None or not d:
            continue
        if isinstance(d, (int, float)):  # certaines couches renvoient des millisecondes epoch
            d = datetime.fromtimestamp(d / 1000, tz=timezone.utc).date().isoformat()
        seen[(str(d)[:10], cp)] = (r.get("n_tanker"), r.get("capacity_tanker"), r.get("n_total"))
    return [(d, cp, *v) for (d, cp), v in sorted(seen.items())]


def main():
    cps = [c for c in load_chokepoints() if c.get("portwatch_id")]
    id_map = {c["portwatch_id"]: c["id"] for c in cps}
    records = to_records(fetch_all(list(id_map)), id_map)
    if not records:
        print("[portwatch] aucune ligne reçue", file=sys.stderr)
        sys.exit(1)
    with (DATA / "portwatch.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["date", "chokepoint", "n_tanker", "capacity_tanker", "n_total"])
        w.writerows(records)
    print(f"[portwatch] {len(records)} lignes, dernière date {records[-1][0]}")


if __name__ == "__main__":
    main()
