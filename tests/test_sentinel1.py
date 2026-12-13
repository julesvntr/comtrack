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
