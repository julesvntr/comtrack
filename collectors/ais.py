"""Collecteur AIS hebdomadaire.

Écoute le flux Open Waters (v1, accès anonyme, sans clé) pendant N secondes sur les rectangles des goulets,
retient les pétroliers (type AIS 80 à 89) et écrit :
  - docs/data/ais_latest.json  : comptages du dernier instantané, lus par la carte
  - docs/data/history.csv      : une ligne par goulet et par exécution

Licence : seuls des comptages agrégés sont écrits. Les positions et identifiants (MMSI, nom, IMO)
restent en mémoire le temps du calcul ; les conditions d'AISHub, principale source d'Open Waters,
interdisent de redistribuer les positions brutes, mais autorisent les statistiques dérivées.

Variables d'environnement :
  OPENWATERS_TOKEN   jeton Open Waters, facultatif (l'accès anonyme suffit pour ces zones)
  LISTEN_SECONDS     durée d'écoute, 900 par défaut
"""
import asyncio
import csv
import json
import os
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "docs" / "data"
URL = "wss://ais.openwaters.io/v1/stream"


def load_chokepoints():
    return json.loads((DATA / "chokepoints.json").read_text(encoding="utf-8"))["chokepoints"]


def is_tanker(ship_type):
    return ship_type is not None and 80 <= int(ship_type) <= 89


def locate(lat, lon, chokepoints):
    """Renvoie l'id du goulet contenant le point, sinon None."""
    for c in chokepoints:
        (la1, lo1), (la2, lo2) = c["bbox"]
        if min(la1, la2) <= lat <= max(la1, la2) and min(lo1, lo2) <= lon <= max(lo1, lo2):
            return c["id"]
    return None


class Tracker:
    """Agrège les messages AIS en mémoire, sans rien écrire."""

    def __init__(self, chokepoints):
        self.chokepoints = chokepoints
        self.ships = {}  # mmsi -> dict

    def handle(self, msg):
        """Traite une trame d'événement Open Waters v1."""
        if msg.get("type") != "event":
            return
        kind = msg.get("msg_type")
        mmsi = msg.get("mmsi")
        if mmsi is None:
            return
        ship = self.ships.setdefault(mmsi, {"mmsi": mmsi, "type": None})
        body = msg.get("message", {})
        if kind == "ShipStaticData":
            ship["type"] = body.get("Type", ship["type"])
            ship["name"] = (body.get("Name") or "").strip()
            ship["imo"] = body.get("ImoNumber") or None
            ship["destination"] = (body.get("Destination") or "").strip()
        elif kind == "StaticDataReport":
            rb = body.get("ReportB") or {}
            if rb.get("Valid") and rb.get("ShipType") is not None:
                ship["type"] = rb["ShipType"]
            ra = body.get("ReportA") or {}
            if ra.get("Valid") and ra.get("Name"):
                ship["name"] = ra["Name"].strip()
        elif kind in ("PositionReport", "StandardClassBPositionReport"):
            lat, lon = msg.get("lat"), msg.get("lon")
            if lat is None or lon is None:
                return
            ship["lat"], ship["lon"] = lat, lon
            ship["sog"] = body.get("Sog")
            ship["cog"] = body.get("Cog")
            ship["seen"] = msg.get("time")
            ship.setdefault("name", "")

    def snapshot(self):
        """Comptages par goulet. Aucune donnée individuelle n'en sort."""
        per = {c["id"]: {"tankers": 0, "other": 0, "unknown": 0} for c in self.chokepoints}
        for s in self.ships.values():
            if "lat" not in s:
                continue
            zone = locate(s["lat"], s["lon"], self.chokepoints)
            if zone is None:
                continue
            if s["type"] is None:
                per[zone]["unknown"] += 1
            elif is_tanker(s["type"]):
                per[zone]["tankers"] += 1
            else:
                per[zone]["other"] += 1
        return per


async def listen(token, seconds, tracker):
    import websockets  # importé ici pour pouvoir tester le reste sans la dépendance

    url = URL + ("?key=" + token if token else "")
    # Open Waters v1 : boîtes au format [minLat, minLon, maxLat, maxLon]
    boxes = []
    for c in tracker.chokepoints:
        (la1, lo1), (la2, lo2) = c["bbox"]
        boxes.append([min(la1, la2), min(lo1, lo2), max(la1, la2), max(lo1, lo2)])
    async with websockets.connect(url, open_timeout=20, max_size=2**22) as ws:
        await ws.recv()  # trame "welcome"
        await ws.send(json.dumps({"type": "subscribe", "bbox": boxes, "snapshot": True}))
        loop = asyncio.get_running_loop()
        end = loop.time() + seconds
        while loop.time() < end:
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=max(1, end - loop.time()))
            except asyncio.TimeoutError:
                break
            try:
                tracker.handle(json.loads(raw))
            except (ValueError, TypeError):
                continue


def write_outputs(per, chokepoints, seconds, now):
    DATA.mkdir(parents=True, exist_ok=True)
    out = {
        "generated_at": now.isoformat(timespec="seconds"),
        "listen_seconds": seconds,
        "coverage_note": "AIS terrestre agrégé par Open Waters (AISHub, stations volontaires, flux nordiques) : échantillon, pas un recensement.",
        "sources": "Data: AISHub contributors, via Open Waters (openwaters.io). Comptages agrégés uniquement.",
        "chokepoints": [],
    }
    rows = []
    for c in chokepoints:
        z = per[c["id"]]
        out["chokepoints"].append({"id": c["id"], "name": c["name"], "center": c["center"],
                                   "bbox": c["bbox"], "why": c["why"],
                                   "tanker_count": z["tankers"],
                                   "other_count": z["other"], "unknown_type_count": z["unknown"]})
        rows.append([now.date().isoformat(), c["id"], z["tankers"], z["other"], z["unknown"], seconds])
    (DATA / "ais_latest.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    hist = DATA / "history.csv"
    new = not hist.exists()
    with hist.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["date", "chokepoint", "tankers", "other_ships", "unknown_type", "listen_seconds"])
        w.writerows(rows)


def main():
    token = os.environ.get("OPENWATERS_TOKEN") or None
    seconds = int(os.environ.get("LISTEN_SECONDS", "900"))
    chokepoints = load_chokepoints()
    tracker = Tracker(chokepoints)
    asyncio.run(listen(token, seconds, tracker))
    write_outputs(tracker.snapshot(), chokepoints, seconds, datetime.now(timezone.utc))


if __name__ == "__main__":
    main()
