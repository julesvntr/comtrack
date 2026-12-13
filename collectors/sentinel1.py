"""Ships seen by radar at Hormuz and Bab el-Mandeb, AIS or not.

Copernicus Sentinel-1 is a radar satellite: it images the sea day and night,
through cloud, and a steel hull shows up as a bright point whatever its AIS
transponder is doing. Free terrestrial AIS is blind in the Gulf and the Red Sea,
and satellite AIS (PortWatch) only counts ships that transmit, so radar is the
only free direct view of these straits.

For each strait and each Sentinel-1 pass of the last weeks, the collector:
1. finds the GRD scenes in the Microsoft Planetary Computer STAC catalogue
   (anonymous access, no key);
2. reads only the strait's rectangle from the cloud-optimised GeoTIFF, at
   reduced resolution, reprojected to a regular lat/lon grid;
3. masks land and a coastal buffer, estimates the local sea background and
   keeps the pixels much brighter than it (adaptive threshold, CFAR-like);
4. groups bright pixels into objects, estimates their length, and drops objects
   that come back at the same place on several dates (platforms, buoys,
   wrecks, moored structures).

Only aggregates are written: vessel counts per pass and a coarse density grid.
Positions are held in memory and never saved.
Output: docs/data/sar.json and docs/data/sar_history.csv.

Contains modified Copernicus Sentinel data, processed by comtrack.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import math
import os
import re
import sys
import time
from pathlib import Path

import numpy as np
import requests
from scipy import ndimage

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "docs" / "data"
STAC = "https://planetarycomputer.microsoft.com/api/stac/v1"
TOKEN_URL = "https://planetarycomputer.microsoft.com/api/sas/v1/token/sentinel-1-grd"
COLLECTION = "sentinel-1-grd"

# Copernicus Data Space Ecosystem (free account, OAuth client in the secrets
# CDSE_CLIENT_ID / CDSE_CLIENT_SECRET). Its Sentinel Hub API returns the box
# already calibrated and orthorectified on a lat/lon grid. Preferred when set:
# Planetary Computer's anonymous token is often refused from GitHub runners.
CDSE_TOKEN_URL = "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token"
CDSE_CATALOG = "https://sh.dataspace.copernicus.eu/api/v1/catalog/1.0.0/search"
CDSE_PROCESS = "https://sh.dataspace.copernicus.eu/api/v1/process"
CDSE_MAX_PX = 2500  # Sentinel Hub limit per request side
AMP_SCALE = 20000.0  # sqrt(sigma0) stored as UINT16: halves the processing-unit cost of float output
EVALSCRIPT = """//VERSION=3
function setup() {
  return {input: [{bands: ["VV", "dataMask"]}], output: {bands: 1, sampleType: "UINT16"}};
}
function evaluatePixel(s) {
  if (!s.dataMask) return [0];
  return [Math.max(1, Math.min(65535, Math.sqrt(s.VV) * %s))];
}
""" % AMP_SCALE

# Straits watched by radar. Suez is left out: the canal is narrower than the
# coastal buffer, so a land mask at this resolution hides it entirely.
TARGETS = ["hormuz", "bab_el_mandeb"]

PARAMS = {
    "pixel_deg": 0.0004,        # ~40 m output grid (GRD read at 1/4 resolution)
    "coast_buffer_km": 1.5,     # land mask is ~1 km: keep clear of the coast
    "background_px": 51,        # ~2 km window for the local sea level
    "guard_px": 9,              # ships are excluded from their own background
    "ratio_db": 8.0,            # pixel must be this much above the local sea
    "min_pixels": 2,            # ~3000 m2: drops small craft and speckle
    "large_m": 200.0,           # rough tanker-size cut on a blurred 40 m image (VLCC ~330 m, Aframax ~245 m)
    "fixed_radius_m": 150.0,    # same place on several dates = fixed object
    "fixed_min_dates": 3,
    "fixed_min_share": 0.5,
    "grid_deg": 0.1,            # density grid published on the map
}


def km_per_deg_lon(lat: float) -> float:
    return 111.32 * math.cos(math.radians(lat))


# ---------------------------------------------------------------- detection

def land_mask(lats: np.ndarray, lons: np.ndarray) -> np.ndarray:
    """Boolean land mask on the grid (GLOBE 30 arc-second mask, ~1 km)."""
    from global_land_mask import globe
    lon_g, lat_g = np.meshgrid(lons, lats)
    return globe.is_land(lat_g, lon_g)


def sea_mask(valid: np.ndarray, land: np.ndarray, buffer_px: float, edge_px: float = 0) -> np.ndarray:
    """Valid pixels farther than buffer_px from land and edge_px from the image edge or no-data."""
    far = ndimage.distance_transform_edt(~land) > buffer_px if land.any() else np.ones_like(land, dtype=bool)
    if edge_px:
        padded = np.pad(valid, 1, constant_values=False)
        inside = ndimage.distance_transform_edt(padded)[1:-1, 1:-1] > edge_px
    else:
        inside = valid
    return valid & far & inside


def local_background(intensity: np.ndarray, sea: np.ndarray, size: int, guard: int) -> np.ndarray:
    """Mean sea intensity in a ring around each pixel (window minus guard area).

    Normalised convolution: land and no-data pixels do not count.
    """
    x = np.where(sea, intensity, 0.0)
    w = sea.astype(float)
    big_x = ndimage.uniform_filter(x, size) * size * size
    big_w = ndimage.uniform_filter(w, size) * size * size
    small_x = ndimage.uniform_filter(x, guard) * guard * guard
    small_w = ndimage.uniform_filter(w, guard) * guard * guard
    num = big_x - small_x
    den = big_w - small_w
    with np.errstate(invalid="ignore", divide="ignore"):
        bg = np.where(den > size, num / den, np.nan)
    return bg


def detect(intensity: np.ndarray, sea: np.ndarray, pixel_m: tuple[float, float], p: dict = PARAMS) -> list[dict]:
    """Bright objects on the sea. Returns centroid (row, col), size and length.

    pixel_m: pixel size in metres (dy, dx).
    """
    bg = local_background(intensity, sea, p["background_px"], p["guard_px"])
    ratio = 10 ** (p["ratio_db"] / 10)
    # the background estimate is unreliable where the sea is far brighter
    # than usual (unmasked land, rain cells, very rough sea)
    sea_level = np.nanmedian(bg[sea]) if sea.any() else np.nan
    reliable = sea & np.isfinite(bg) & (bg < 4 * sea_level)
    hits = reliable & (intensity > ratio * bg)
    labels, n = ndimage.label(hits, structure=np.ones((3, 3)))
    if n == 0:
        return []
    idx = np.arange(1, n + 1)
    sizes = ndimage.sum(np.ones_like(intensity), labels, idx)
    objects = ndimage.find_objects(labels)
    dy, dx = pixel_m
    out = []
    for k, (sl, size) in enumerate(zip(objects, sizes), start=1):
        if size < p["min_pixels"]:
            continue
        rr, cc = np.nonzero(labels[sl] == k)
        y = rr * dy
        x = cc * dx
        if size >= 3:
            cov = np.cov(np.vstack([x, y]))
            lam = max(np.linalg.eigvalsh(cov).max(), 0.0)
            # a uniform segment of length L has variance L^2 / 12 along its axis
            length = math.sqrt(12 * lam)
        else:
            length = math.hypot((np.ptp(cc) + 1) * dx, (np.ptp(rr) + 1) * dy)
        out.append({
            "row": float(rr.mean() + sl[0].start),
            "col": float(cc.mean() + sl[1].start),
            "pixels": int(size),
            "length_m": round(length, 0),
        })
    return out


def flag_fixed(scenes: list[dict], p: dict = PARAMS) -> None:
    """Mark detections that recur at the same place on several dates.

    scenes: [{"date": "YYYY-MM-DD", "detections": [{"lat","lon",...}], "covers": callable(lat, lon) -> bool}]
    Sets det["fixed"] in place.
    """
    pts = [(si, di, d["lat"], d["lon"]) for si, s in enumerate(scenes) for di, d in enumerate(s["detections"])]
    if not pts:
        return
    lat0 = float(np.mean([q[2] for q in pts]))
    ky, kx = 111.32, km_per_deg_lon(lat0)
    r_km = p["fixed_radius_m"] / 1000
    coords = np.array([[q[2] * ky, q[3] * kx] for q in pts])
    from scipy.spatial import cKDTree
    tree = cKDTree(coords)
    for i, (si, di, lat, lon) in enumerate(pts):
        near = tree.query_ball_point(coords[i], r_km)
        dates = {scenes[pts[j][0]]["date"] for j in near}
        covering = {s["date"] for s in scenes if s["covers"](lat, lon)} or {scenes[si]["date"]}
        fixed = len(dates) >= p["fixed_min_dates"] and len(dates) / len(covering) >= p["fixed_min_share"]
        scenes[si]["detections"][di]["fixed"] = fixed


# ---------------------------------------------------------------- data access

def search_scenes(bbox_lonlat: list[float], start: dt.date, end: dt.date) -> list[dict]:
    items, body = [], {
        "collections": [COLLECTION],
        "bbox": bbox_lonlat,
        "datetime": f"{start.isoformat()}T00:00:00Z/{end.isoformat()}T23:59:59Z",
        "query": {"sar:instrument_mode": {"eq": "IW"}},
        "sortby": [{"field": "datetime", "direction": "asc"}],
        "limit": 100,
    }
    url = f"{STAC}/search"
    while url:
        js = with_retries(lambda: requests.post(url, json=body, timeout=60)).json()
        items += js.get("features", [])
        nxt = next((l for l in js.get("links", []) if l.get("rel") == "next"), None)
        if nxt and nxt.get("body"):
            url, body = nxt["href"], nxt["body"]
        else:
            url = None
    return items


def group_passes(items: list[dict]) -> list[list[dict]]:
    """Group the slices of one satellite pass (same platform, orbit, date)."""
    groups: dict[tuple, list[dict]] = {}
    for it in items:
        p = it["properties"]
        key = (p.get("platform", ""), p.get("sat:absolute_orbit", p.get("sat:relative_orbit", "")), p["datetime"][:10])
        groups.setdefault(key, []).append(it)
    return sorted(groups.values(), key=lambda g: g[0]["properties"]["datetime"])


def with_retries(call, tries: int = 6, wait: float = 15.0):
    """Planetary Computer answers 502/503 now and then: retry with backoff."""
    for attempt in range(tries):
        try:
            r = call()
            if r.status_code in (429, 500, 502, 503, 504) and attempt < tries - 1:
                raise requests.HTTPError(f"HTTP {r.status_code}", response=r)
            r.raise_for_status()
            return r
        except (requests.ConnectionError, requests.Timeout, requests.HTTPError) as exc:
            if attempt == tries - 1:
                raise
            print(f"  retry {attempt + 1}/{tries - 1} after: {exc}", flush=True)
            time.sleep(wait * (attempt + 1))


SAS_URL = "https://planetarycomputer.microsoft.com/api/sas/v1/token"
_tokens: dict[tuple[str, str], str] = {}


def sas_token(href: str | None = None) -> str:
    """Read-only SAS token for the blob container holding href.

    The per-collection endpoint (TOKEN_URL) answers 502 from GitHub's runners,
    while the storage account/container form works: use it whenever the asset
    URL names an Azure blob container. A free Planetary Computer key
    (PC_SDK_SUBSCRIPTION_KEY) raises the rate limits.
    """
    key = os.environ.get("PC_SDK_SUBSCRIPTION_KEY", "").strip()
    headers = {"Ocp-Apim-Subscription-Key": key} if key else {}
    m = re.match(r"https://([a-z0-9]+)\.blob\.core\.windows\.net/([^/?]+)/", href or "")
    if not m:
        return with_retries(lambda: requests.get(TOKEN_URL, headers=headers, timeout=30)).json()["token"]
    k = (m.group(1), m.group(2))
    if k not in _tokens:
        url = f"{SAS_URL}/{k[0]}/{k[1]}"
        _tokens[k] = with_retries(lambda: requests.get(url, headers=headers, timeout=30)).json()["token"]
    return _tokens[k]


# ---------------------------------------------------------------- Copernicus Data Space

def cdse_session(client_id: str, client_secret: str) -> requests.Session:
    r = with_retries(lambda: requests.post(CDSE_TOKEN_URL, data={
        "grant_type": "client_credentials", "client_id": client_id, "client_secret": client_secret}, timeout=30))
    sess = requests.Session()
    sess.headers["Authorization"] = "Bearer " + r.json()["access_token"]
    return sess


def cdse_passes(sess: requests.Session, bbox_lonlat: list[float], start: dt.date, end: dt.date) -> list[dict]:
    """Sentinel-1 IW passes over the box: one entry per platform and acquisition (slices merged)."""
    feats, body = [], {
        "collections": ["sentinel-1-grd"],
        "bbox": bbox_lonlat,
        "datetime": f"{start.isoformat()}T00:00:00Z/{end.isoformat()}T23:59:59Z",
        "limit": 100,
        "filter": "sar:instrument_mode = 'IW'",
        "filter-lang": "cql2-text",
    }
    while True:
        js = with_retries(lambda: sess.post(CDSE_CATALOG, json=body, timeout=60)).json()
        feats += js.get("features", [])
        nxt = js.get("context", {}).get("next")
        if not nxt:
            break
        body = dict(body, next=nxt)
    return merge_slices(feats)


def merge_slices(feats: list[dict], gap_s: int = 600) -> list[dict]:
    """Slices of one pass are seconds apart: group by platform within gap_s."""
    rows = sorted(((f["properties"]["datetime"], f["properties"].get("platform", ""), f["id"]) for f in feats))
    passes: list[dict] = []
    for when, platform, fid in rows:
        t = dt.datetime.fromisoformat(when.replace("Z", "+00:00"))
        last = passes[-1] if passes else None
        if last and last["platform"] == platform and (t - last["end"]).total_seconds() <= gap_s:
            last["end"] = t
            continue
        passes.append({"platform": platform, "start": t, "end": t, "id": fid,
                       "orbit": next((f["properties"].get("sat:orbit_state", "") for f in feats if f["id"] == fid), "")})
    return passes


def tiles(width: int, height: int, max_px: int = CDSE_MAX_PX):
    """Split the output grid into request tiles: (row0, col0, h, w)."""
    nr, nc = math.ceil(height / max_px), math.ceil(width / max_px)
    hs = [height // nr + (1 if i < height % nr else 0) for i in range(nr)]
    ws = [width // nc + (1 if j < width % nc else 0) for j in range(nc)]
    r0 = 0
    for h in hs:
        c0 = 0
        for w in ws:
            yield r0, c0, h, w
            c0 += w
        r0 += h


def cdse_read(sess: requests.Session, pas: dict, bbox_lonlat: list[float], pixel_deg: float):
    """Calibrated (sigma0), orthorectified VV over the box for one pass."""
    import rasterio
    from rasterio.io import MemoryFile

    w_, s_, e_, n_ = bbox_lonlat
    width = int(round((e_ - w_) / pixel_deg))
    height = int(round((n_ - s_) / pixel_deg))
    amp = np.zeros((height, width), dtype="float64")
    t0 = (pas["start"] - dt.timedelta(minutes=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    t1 = (pas["end"] + dt.timedelta(minutes=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    for r0, c0, h, w in tiles(width, height, CDSE_MAX_PX):
        tb = [w_ + c0 * pixel_deg, n_ - (r0 + h) * pixel_deg, w_ + (c0 + w) * pixel_deg, n_ - r0 * pixel_deg]
        req = {
            "input": {
                "bounds": {"bbox": tb, "properties": {"crs": "http://www.opengis.net/def/crs/OGC/1.3/CRS84"}},
                "data": [{
                    "type": "sentinel-1-grd",
                    "dataFilter": {"timeRange": {"from": t0, "to": t1}, "acquisitionMode": "IW", "resolution": "HIGH"},
                    "processing": {"backCoeff": "SIGMA0_ELLIPSOID", "orthorectify": True, "demInstance": "COPERNICUS_30"},
                }],
            },
            "output": {"width": w, "height": h, "responses": [{"identifier": "default", "format": {"type": "image/tiff"}}]},
            "evalscript": EVALSCRIPT,
        }
        r = with_retries(lambda: sess.post(CDSE_PROCESS, json=req, headers={"Accept": "image/tiff"}, timeout=180))
        with MemoryFile(r.content) as mem, mem.open() as ds:
            amp[r0:r0 + h, c0:c0 + w] = ds.read(1).astype("float64")
    valid = amp > 0
    intensity = (amp / AMP_SCALE) ** 2
    lats = n_ - (np.arange(height) + 0.5) * pixel_deg
    lons = w_ + (np.arange(width) + 0.5) * pixel_deg
    return intensity, lats, lons, valid


def read_window(href: str, bbox_lonlat: list[float], pixel_deg: float, decimate: int = 4):
    """Read the strait's rectangle from a GRD scene, reprojected to lat/lon.

    GRD images are in radar geometry, georeferenced by ground control points
    (GCPs). Only the source window that covers the rectangle is fetched, at
    1/decimate resolution (GDAL uses the file's overviews), then warped with
    the GCPs. Returns (intensity, lats, lons, valid), or None if the scene
    misses the rectangle.
    """
    import rasterio
    from rasterio.control import GroundControlPoint
    from rasterio.enums import Resampling
    from rasterio.transform import from_gcps, from_origin
    from rasterio.warp import reproject
    from rasterio.windows import Window

    w_, s_, e_, n_ = bbox_lonlat
    width = int(round((e_ - w_) / pixel_deg))
    height = int(round((n_ - s_) / pixel_deg))
    dst_transform = from_origin(w_, n_, pixel_deg, pixel_deg)
    dst = np.zeros((height, width), dtype="float32")
    env = dict(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MAX_RETRY="4", GDAL_HTTP_RETRY_DELAY="2")
    with rasterio.Env(**env), rasterio.open(href) as src:
        gcps, gcp_crs = src.gcps
        if not gcps:
            raise ValueError("scene has no ground control points")
        inv = ~from_gcps(gcps)
        cols, rows = zip(*[inv @ (x, y) for x in (w_, e_) for y in (s_, n_)])
        margin = 300
        c0 = max(int(min(cols)) - margin, 0)
        r0 = max(int(min(rows)) - margin, 0)
        c1 = min(int(max(cols)) + margin, src.width)
        r1 = min(int(max(rows)) + margin, src.height)
        if c1 - c0 < 50 or r1 - r0 < 50:
            return None
        h = max((r1 - r0) // decimate, 1)
        w = max((c1 - c0) // decimate, 1)
        data = src.read(1, window=Window(c0, r0, c1 - c0, r1 - r0), out_shape=(h, w), resampling=Resampling.average)
        fy, fx = (r1 - r0) / h, (c1 - c0) / w
        shifted = [GroundControlPoint(row=(g.row - r0) / fy, col=(g.col - c0) / fx, x=g.x, y=g.y) for g in gcps]
    reproject(data.astype("float32"), dst, src_crs=gcp_crs, gcps=shifted, dst_transform=dst_transform,
              dst_crs="EPSG:4326", resampling=Resampling.average, src_nodata=0, dst_nodata=0)
    dn = dst.astype("float64")
    valid = dn > 0
    intensity = dn * dn  # GRD digital numbers are amplitudes
    lats = n_ - (np.arange(height) + 0.5) * pixel_deg
    lons = w_ + (np.arange(width) + 0.5) * pixel_deg
    return intensity, lats, lons, valid


# ---------------------------------------------------------------- pipeline

def process_scene(intensity, lats, lons, valid, p: dict = PARAMS) -> dict:
    lat_c = float(lats.mean())
    pixel_m = (p["pixel_deg"] * 111320.0, p["pixel_deg"] * km_per_deg_lon(lat_c) * 1000)
    land = land_mask(lats, lons)
    buffer_px = p["coast_buffer_km"] * 1000 / min(pixel_m)
    sea = sea_mask(valid, land, buffer_px, edge_px=p["background_px"] / 2)
    dets = detect(intensity, sea, pixel_m, p)
    for d in dets:
        d["lat"] = float(np.interp(d["row"], np.arange(len(lats)), lats))
        d["lon"] = float(np.interp(d["col"], np.arange(len(lons)), lons))
    sea_km2 = float(sea.sum() * pixel_m[0] * pixel_m[1] / 1e6)
    # coarse coverage grid to tell later whether a point was imaged
    step = 30
    cov = valid[::step, ::step]

    def covers(lat, lon, cov=cov, lats=lats, lons=lons):
        i = int((lats[0] - lat) / (lats[0] - lats[-1]) * (len(lats) - 1)) // step
        j = int((lon - lons[0]) / (lons[-1] - lons[0]) * (len(lons) - 1)) // step
        return 0 <= i < cov.shape[0] and 0 <= j < cov.shape[1] and bool(cov[i, j])

    return {"detections": dets, "sea_km2": sea_km2, "covers": covers}


def summarise(cp_id: str, scenes: list[dict], p: dict = PARAMS) -> dict:
    flag_fixed(scenes, p)
    passes, cells = [], {}
    for s in scenes:
        moving = [d for d in s["detections"] if not d.get("fixed")]
        large = [d for d in moving if d["length_m"] >= p["large_m"]]
        passes.append({
            "date": s["date"],
            "time_utc": s["time"],
            "scene": s["scene"],
            "orbit": s["orbit"],
            "sea_km2": round(s["sea_km2"]),
            "vessels": len(moving),
            "large_vessels": len(large),
            "fixed_objects": len(s["detections"]) - len(moving),
        })
        for d in moving:
            key = (round(math.floor(d["lat"] / p["grid_deg"]) * p["grid_deg"], 4),
                   round(math.floor(d["lon"] / p["grid_deg"]) * p["grid_deg"], 4))
            cells[key] = cells.get(key, 0) + 1
    grid = [{"lat": k[0], "lon": k[1], "detections": v} for k, v in sorted(cells.items())]
    return {"passes": passes, "grid": grid}


def merge_history(path: Path, rows: list[dict]) -> list[dict]:
    fields = ["date", "time_utc", "chokepoint", "scene", "orbit", "sea_km2", "vessels", "large_vessels", "fixed_objects"]
    old = {}
    if path.exists():
        with path.open() as f:
            for r in csv.DictReader(f):
                old[(r["chokepoint"], r["scene"])] = r
    for r in rows:
        old[(r["chokepoint"], r["scene"])] = {k: r[k] for k in fields}
    merged = sorted(old.values(), key=lambda r: (r["date"], r["time_utc"], r["chokepoint"]))
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(merged)
    return merged


def pc_scenes(cp_id: str, bbox: list[float], start: dt.date, end: dt.date, max_scenes: int, errors: list):
    """Planetary Computer source: GRD slices warped with their GCPs, one result per pass."""
    items = search_scenes(bbox, start, end)
    print(f"{cp_id}: {len(items)} scenes {start}..{end} (Planetary Computer)", flush=True)
    for group in group_passes(items)[-max_scenes:]:
        first = group[0]
        props = first["properties"]
        arr = valid = None
        for it in group:
            asset = it["assets"].get("vv") or it["assets"].get("hh")
            if not asset:
                continue
            try:
                got = read_window(asset["href"] + "?" + sas_token(asset["href"]), bbox, PARAMS["pixel_deg"])
            except Exception as exc:  # one bad scene should not stop the run
                errors.append(f"{cp_id} {it['id']}: {exc}")
                print("  skip", it["id"], exc, flush=True)
                continue
            if got is None:
                continue
            a, lats, lons, v = got
            if arr is None:
                arr, valid = a, v
            else:  # mosaic adjacent slices of the same pass
                arr = np.where(v & ~valid, a, arr)
                valid = valid | v
        if arr is not None:
            yield {"when": props["datetime"][:19], "scene": first["id"][:32], "orbit": props.get("sat:orbit_state", "")}, (arr, lats, lons, valid)


def cdse_scenes(cp_id: str, bbox: list[float], start: dt.date, end: dt.date, max_scenes: int, errors: list, sess):
    passes = cdse_passes(sess, bbox, start, end)
    print(f"{cp_id}: {len(passes)} passes {start}..{end} (Copernicus Data Space)", flush=True)
    for pas in passes[-max_scenes:]:
        try:
            got = cdse_read(sess, pas, bbox, PARAMS["pixel_deg"])
        except Exception as exc:
            errors.append(f"{cp_id} {pas['id']}: {exc}")
            print("  skip", pas["id"], exc, flush=True)
            continue
        yield {"when": pas["start"].strftime("%Y-%m-%dT%H:%M:%S"), "scene": pas["id"][:32], "orbit": pas["orbit"]}, got


def main() -> int:
    cfg = json.loads((DATA / "chokepoints.json").read_text())
    cps = {c["id"]: c for c in cfg["chokepoints"]}
    # SAR_END set = backfill of a past window: only the pass history is updated,
    # the recent view (sar.json) is left as it is
    end_env = os.environ.get("SAR_END", "").strip()
    end = dt.date.fromisoformat(end_env) if end_env else dt.date.today()
    start_env = os.environ.get("SAR_START")
    start = dt.date.fromisoformat(start_env) if start_env else end - dt.timedelta(days=int(os.environ.get("SAR_LOOKBACK_DAYS", "42")))
    max_scenes = int(os.environ.get("SAR_MAX_SCENES", "40"))
    cid, csecret = os.environ.get("CDSE_CLIENT_ID", "").strip(), os.environ.get("CDSE_CLIENT_SECRET", "").strip()
    sess = cdse_session(cid, csecret) if cid and csecret else None
    via = "Copernicus Data Space Ecosystem" if sess else "Microsoft Planetary Computer"
    result, history_rows, errors = {}, [], []
    for cp_id in TARGETS:
        cp = cps[cp_id]
        (s_, w_), (n_, e_) = cp["bbox"]
        bbox = [w_, s_, e_, n_]
        source = cdse_scenes(cp_id, bbox, start, end, max_scenes, errors, sess) if sess else pc_scenes(cp_id, bbox, start, end, max_scenes, errors)
        scenes = []
        for meta, (arr, lats, lons, valid) in source:
            if valid.mean() < 0.05:
                continue
            res = process_scene(arr, lats, lons, valid)
            when = meta["when"]
            res.update(date=when[:10], time=when[11:16], scene=meta["scene"], orbit=meta["orbit"])
            print(f"  {when} {res['scene']} sea {res['sea_km2']:.0f} km2, {len(res['detections'])} objects", flush=True)
            scenes.append(res)
        summary = summarise(cp_id, scenes)
        for row in summary["passes"]:
            print(f"  {cp_id} {row['date']} {row['time_utc']}: {row['vessels']} ships ({row['large_vessels']} tanker-sized), {row['fixed_objects']} fixed objects dropped", flush=True)
        result[cp_id] = {"name": cp["name"], "bbox": cp["bbox"], **summary}
        history_rows += [{"chokepoint": cp_id, **row} for row in summary["passes"]]
    if not history_rows:
        print("No Sentinel-1 pass processed", errors, file=sys.stderr)
        return 1
    merge_history(DATA / "sar_history.csv", history_rows)
    if end_env:
        print(f"Backfill {start}..{end}: {len(history_rows)} passes added to the history", flush=True)
        return 0
    out = {
        "updated": dt.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "window": [start.isoformat(), end.isoformat()],
        "method": {k: PARAMS[k] for k in PARAMS},
        "credit": f"Contains modified Copernicus Sentinel data {end.year}, processed by comtrack. Scenes via {via}.",
        "chokepoints": result,
        "errors": errors[:20],
    }
    (DATA / "sar.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
