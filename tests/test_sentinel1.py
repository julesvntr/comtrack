import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "collectors"))
import sentinel1 as s1


def sea_scene(shape=(400, 400), seed=0):
    rng = np.random.default_rng(seed)
    # speckled sea intensity, multi-looked as after reading at 1/4 resolution
    return rng.gamma(16.0, 1000.0 / 16.0, shape)


def test_detects_bright_ships_and_estimates_length():
    img = sea_scene()
    img[100:103, 100:108] = 2e5   # ~8 px long ship
    img[300:302, 250:252] = 2e5   # small ship
    sea = np.ones_like(img, dtype=bool)
    dets = s1.detect(img, sea, (40.0, 40.0))
    assert len(dets) == 2
    big = max(dets, key=lambda d: d["pixels"])
    assert abs(big["row"] - 101) < 1 and abs(big["col"] - 103.5) < 1
    assert 250 <= big["length_m"] <= 400
    assert min(d["length_m"] for d in dets) < 200


def test_no_detection_on_plain_sea():
    img = sea_scene(seed=3)
    assert s1.detect(img, np.ones_like(img, dtype=bool), (40.0, 40.0)) == []


def test_land_and_edges_are_masked():
    valid = np.ones((200, 200), dtype=bool)
    land = np.zeros_like(valid)
    land[:, :50] = True
    sea = s1.sea_mask(valid, land, buffer_px=10, edge_px=5)
    assert not sea[:, :60].any()
    assert sea[100, 100]
    assert not sea[2, 100] and not sea[100, 197]


def test_fixed_objects_are_flagged():
    def scene(date, pts):
        return {"date": date, "time": "02:00", "scene": "S1_" + date, "orbit": "descending", "sea_km2": 1000.0, "detections": [{"lat": a, "lon": b, "length_m": 250.0} for a, b in pts], "covers": lambda lat, lon: True}
    platform = (26.300, 56.500)
    scenes = [
        scene("2026-11-01", [platform, (26.10, 56.70)]),
        scene("2026-11-07", [(26.3003, 56.5004), (26.20, 56.90)]),
        scene("2026-11-13", [(26.2998, 56.4997)]),
        scene("2026-11-19", [(26.40, 56.60)]),
    ]
    out = s1.summarise("hormuz", scenes)
    assert [p["fixed_objects"] for p in out["passes"]] == [1, 1, 1, 0]
    assert [p["vessels"] for p in out["passes"]] == [1, 1, 0, 1]
    assert sum(c["detections"] for c in out["grid"]) == 3
    assert all(set(c) == {"lat", "lon", "detections"} for c in out["grid"])  # aggregates only


def test_group_passes_merges_slices():
    def item(i, platform, orbit, when):
        return {"id": i, "properties": {"platform": platform, "sat:absolute_orbit": orbit, "datetime": when}}
    items = [item("a", "SENTINEL-1A", 1, "2026-11-01T02:00:10Z"), item("b", "SENTINEL-1A", 1, "2026-11-01T02:00:35Z"),
             item("c", "SENTINEL-1C", 7, "2026-11-04T14:30:00Z")]
    groups = s1.group_passes(items)
    assert [[i["id"] for i in g] for g in groups] == [["a", "b"], ["c"]]


def test_history_merge_replaces_same_scene(tmp_path):
    path = tmp_path / "h.csv"
    row = {"date": "2026-11-01", "time_utc": "02:00", "chokepoint": "hormuz", "scene": "S1A_X", "orbit": "descending",
           "sea_km2": 100, "vessels": 3, "large_vessels": 1, "fixed_objects": 0}
    s1.merge_history(path, [row])
    merged = s1.merge_history(path, [dict(row, vessels=5)])
    assert len(merged) == 1 and str(merged[0]["vessels"]) == "5"


def test_read_window_uses_ground_control_points(tmp_path):
    rasterio = pytest.importorskip("rasterio")
    from rasterio.control import GroundControlPoint as G
    H, W = 600, 800
    # radar-like geometry: rows run north to south, 0.0002 deg per pixel
    def ll(r, c):
        return 26.6 - r * 0.0002, 56.0 + c * 0.0002
    gcps = [G(row=r, col=c, x=ll(r, c)[1], y=ll(r, c)[0]) for r in (0, H) for c in (0, W)]
    dn = np.full((H, W), 50, dtype="uint16")
    dn[300:304, 400:416] = 3000  # ship at lat 26.54, lon 56.08
    path = tmp_path / "grd.tif"
    with rasterio.open(path, "w", driver="GTiff", width=W, height=H, count=1, dtype="uint16") as ds:
        ds.write(dn, 1)
        ds.gcps = (gcps, rasterio.crs.CRS.from_epsg(4326))
    arr, lats, lons, valid = s1.read_window(str(path), [56.02, 26.52, 56.14, 26.58], 0.0004, decimate=1)
    i, j = np.unravel_index(np.argmax(arr), arr.shape)
    assert abs(lats[i] - 26.5396) < 0.001 and abs(lons[j] - 56.0815) < 0.002
    assert valid.all()


def test_retries_transient_errors(monkeypatch):
    monkeypatch.setattr(s1.time, "sleep", lambda s: None)

    class R:
        def __init__(self, code):
            self.status_code = code

        def raise_for_status(self):
            if self.status_code >= 400:
                raise s1.requests.HTTPError(str(self.status_code), response=self)

    codes = iter([502, 503, 200])
    assert s1.with_retries(lambda: R(next(codes))).status_code == 200
    with pytest.raises(s1.requests.HTTPError):
        s1.with_retries(lambda: R(502), tries=2)


def test_tiles_cover_grid_within_limit():
    ts = list(s1.tiles(4000, 3500, 2500))
    assert len(ts) == 4 and all(h <= 2500 and w <= 2500 for _, _, h, w in ts)
    assert sum(h * w for _, _, h, w in ts) == 4000 * 3500


def test_merge_slices_groups_one_pass():
    def f(i, platform, when):
        return {"id": i, "properties": {"platform": platform, "datetime": when, "sat:orbit_state": "descending"}}
    feats = [f("b", "sentinel-1a", "2026-11-01T02:00:35Z"), f("a", "sentinel-1a", "2026-11-01T02:00:10Z"),
             f("c", "sentinel-1c", "2026-11-04T14:30:00Z")]
    passes = s1.merge_slices(feats)
    assert [p["id"] for p in passes] == ["a", "c"] and passes[0]["orbit"] == "descending"


def test_cdse_read_assembles_tiles(monkeypatch):
    rasterio = pytest.importorskip("rasterio")
    from rasterio.io import MemoryFile
    import datetime as dt

    calls = []

    class Resp:
        status_code = 200

        def __init__(self, content):
            self.content = content

        def raise_for_status(self):
            pass

    class Sess:
        def post(self, url, json=None, headers=None, timeout=None):
            calls.append(json)
            h, w = json["output"]["height"], json["output"]["width"]
            arr = np.full((h, w), 2000, dtype="uint16")  # sqrt(sigma0) = 0.1 -> sigma0 = 0.01
            with MemoryFile() as mem:
                with mem.open(driver="GTiff", width=w, height=h, count=1, dtype="uint16") as ds:
                    ds.write(arr, 1)
                return Resp(mem.read())

    monkeypatch.setattr(s1, "CDSE_MAX_PX", 100)
    t = dt.datetime(2026, 11, 1, 2, 0, tzinfo=dt.timezone.utc)
    pas = {"start": t, "end": t, "id": "x", "orbit": "descending", "platform": "sentinel-1a"}
    inten, lats, lons, valid = s1.cdse_read(Sess(), pas, [56.0, 26.0, 56.1, 26.06], 0.0005)
    assert inten.shape == (120, 200) and len(calls) == 4
    assert valid.all() and np.allclose(inten, 0.01)
    assert calls[0]["input"]["data"][0]["processing"]["orthorectify"] is True
    assert abs(lats[0] - 26.05975) < 1e-6 and abs(lons[-1] - 56.09975) < 1e-6


def test_sas_token_per_container(monkeypatch):
    urls = []

    class R:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return {"token": "st=1"}

    monkeypatch.setattr(s1.requests, "get", lambda url, headers=None, timeout=None: urls.append(url) or R())
    s1._tokens.clear()
    href = "https://sentinel1euwest.blob.core.windows.net/s1-grd/GRD/2026/12/1/IW/DV/x/measurement/iw-vv.tiff"
    assert s1.sas_token(href) == "st=1" and s1.sas_token(href) == "st=1"
    assert urls == ["https://planetarycomputer.microsoft.com/api/sas/v1/token/sentinel1euwest/s1-grd"]


def test_backfill_updates_history_only(monkeypatch, tmp_path):
    import json, shutil
    shutil.copy(s1.DATA / "chokepoints.json", tmp_path / "chokepoints.json")
    monkeypatch.setattr(s1, "DATA", tmp_path)
    monkeypatch.setenv("SAR_START", "2026-01-01")
    monkeypatch.setenv("SAR_END", "2026-02-27")
    monkeypatch.delenv("CDSE_CLIENT_ID", raising=False)
    img = sea_scene((300, 300))
    img[100:103, 100:108] = 2e5
    lats = 26.5 - np.arange(300) * 0.0004
    lons = 56.5 + np.arange(300) * 0.0004

    def fake(cp_id, bbox, start, end, max_scenes, errors):
        assert (start.isoformat(), end.isoformat()) == ("2026-01-01", "2026-02-27")
        yield {"when": "2026-01-10T02:14:00", "scene": "S1A_" + cp_id, "orbit": "descending"}, (img, lats, lons, np.ones_like(img, dtype=bool))

    monkeypatch.setattr(s1, "pc_scenes", fake)
    monkeypatch.setattr(s1, "land_mask", lambda la, lo: np.zeros((len(la), len(lo)), dtype=bool))
    assert s1.main() == 0
    assert not (tmp_path / "sar.json").exists()
    text = (tmp_path / "sar_history.csv").read_text()
    assert "2026-01-10" in text and "S1A_hormuz" in text
