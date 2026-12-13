import refined


def fake_points(n=60, start=2020):
    return [(f"{start}-{1 + i // 28:02d}-{1 + i % 28:02d}", 1.0 + i) for i in range(n)]


def test_config_ids_are_unique():
    cfg = refined.load_series()
    ids = [s["id"] for k in ("daily", "weekly") for s in cfg[k]]
    assert len(ids) == len(set(ids))
    assert {"brent", "wti", "ulsd_nyh", "gasoline_nyh", "jet_usgc"} <= set(ids)


def test_collect_keeps_previous_column_on_failure():
    series = [{"id": "a", "sid": "A"}, {"id": "b", "sid": "B"}, {"id": "c", "sid": "C"}]

    def getter(sid, freq, key):
        assert freq == "D"
        if sid == "B":
            raise RuntimeError("HTTP 500")
        if sid == "C":
            return [("2020-01-01", 1.0)]  # too short: rejected
        return fake_points()

    cols, failed = refined.collect(series, "D", None, {"b": {"2019-06-01": 9.0}}, getter=getter)
    assert failed == ["b", "c"]
    assert cols["b"] == {"2019-06-01": 9.0}
    assert "c" not in cols and len(cols["a"]) == 60


def test_table_round_trip(tmp_path):
    p = tmp_path / "t.csv"
    cols = {"a": {"2018-12-31": 5.0, "2019-01-02": 1.5}, "b": {"2019-01-03": 2.0}}
    assert refined.write_table(p, ["a", "b"], cols, "2019-01-01") == 2  # 2018 dropped
    assert p.read_text().splitlines() == ["date,a,b", "2019-01-02,1.5,", "2019-01-03,,2"]
    assert refined.read_table(p) == {"a": {"2019-01-02": 1.5}, "b": {"2019-01-03": 2.0}}
