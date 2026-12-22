import csv
import json

import pytest

import open_data as od

PRICES = next(d for d in od.DATASETS if d["name"] == "oil_prices_daily")
FORBIDDEN = {"mmsi", "imo", "ship_name", "vessel_name", "callsign", "track"}


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("data") / "v1"
    return out, od.build(out)


def test_every_dataset_is_written_with_its_schema(built):
    out, pkg = built
    assert [r["name"] for r in pkg["resources"]] == [d["name"] for d in od.DATASETS]
    for r in pkg["resources"]:
        names = [f["name"] for f in r["schema"]["fields"]]
        with open(out / r["path"], newline="") as f:
            rows = list(csv.reader(f))
        assert rows[0] == names
        assert len(rows) - 1 == r["rows"] > 0
        doc = json.loads((out / r["json"]).read_text())
        assert [f["name"] for f in doc["fields"]] == names and len(doc["data"]) == r["rows"]
        assert doc["last_observation"] == r["last_observation"]


def test_primary_keys_are_unique(built):
    out, pkg = built
    for r in pkg["resources"]:
        with open(out / r["path"], newline="") as f:
            keys = [tuple(row[k] for k in r["schema"]["primaryKey"]) for row in csv.DictReader(f)]
        assert len(keys) == len(set(keys)), r["name"]


def test_no_vessel_identity_or_position_is_published(built):
    _, pkg = built
    for r in pkg["resources"]:
        names = {f["name"] for f in r["schema"]["fields"]}
        assert not names & FORBIDDEN, r["name"]
        if r["name"] != "chokepoints":
            assert not names & {"lat", "lon", "latitude", "longitude"}, r["name"]


def test_terms_follow_the_strictest_source(built):
    _, pkg = built
    by = {r["name"]: r for r in pkg["resources"]}
    assert by["oil_prices_daily"]["redistribution"] == "open"
    assert by["chokepoint_transits_daily"]["redistribution"] == "non_commercial"
    assert by["chokepoint_stress_index_weekly"]["redistribution"] == "non_commercial"
    assert all(r["redistribution"] != "link_only" for r in pkg["resources"])
    assert by["us_dollar_index_weekly"]["redistribution"] == "open"  # Federal Reserve Board, public domain
    assert "published_traffic_estimates" in {n["name"] for n in pkg["not_published"]}


def test_every_source_id_is_in_the_register():
    sources = od.load_sources()
    for d in od.DATASETS + od.NOT_PUBLISHED:
        assert set(d["sources"]) | set(d.get("inputs", [])) <= set(sources), d["name"]


def test_a_link_only_source_cannot_be_published(tmp_path, monkeypatch):
    sources = od.load_sources()
    bad = {**PRICES, "sources": ["baltic_exchange"]}
    monkeypatch.setattr(od, "DATASETS", [bad])
    with pytest.raises(ValueError, match="link_only"):
        od.build(tmp_path / "v1", sources)


def test_a_failed_input_keeps_last_weeks_file(tmp_path, monkeypatch):
    out = tmp_path / "v1"
    out.mkdir()
    (out / "oil_prices_daily.csv").write_text("date,brent,wti\n2020-01-02,66.25,61.17\n")

    def broken():
        raise OSError("missing file")

    monkeypatch.setattr(od, "DATASETS", [{**PRICES, "read": broken}])
    pkg = od.build(out)
    assert pkg["resources"] == []
    assert (out / "oil_prices_daily.csv").read_text().startswith("date,brent,wti\n2020-01-02")


def test_cells_are_plain_text():
    assert [od.cell(v) for v in (None, True, 1.50, 3, "x")] == ["", "true", "1.5", "3", "x"]


def test_committed_catalogue_matches_the_datasets():
    if not (od.OUT / "datapackage.json").exists():
        pytest.skip("catalogue not built yet")
    pkg = json.loads((od.OUT / "datapackage.json").read_text())
    assert {r["name"] for r in pkg["resources"]} == {d["name"] for d in od.DATASETS}


def test_running_month_of_radar_detections_is_flagged(monkeypatch):
    m = {"matched": 1, "unmatched": 1, "dark_share": 0.5}
    monkeypatch.setattr(od, "read_json", lambda _: {"generated_at": "2026-12-21T06:00:00Z", "areas": {"hormuz": {"months": [{"month": "2026-11", **m}, {"month": "2026-12", **m}]}}})
    assert [r["month_complete"] for r in od.rows_gfw()] == [True, False]
