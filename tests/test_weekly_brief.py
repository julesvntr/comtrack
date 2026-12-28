from datetime import date, timedelta

import weekly_brief as wb

W = date(2026, 11, 30)


def test_week_prices_uses_last_common_close():
    prices = [(date(2026, 11, 27), 99.91, 83.44), (date(2026, 12, 3), 99.52, 84.71),
              (date(2026, 12, 4), 96.89, 85.15), (date(2026, 12, 5), 97.0, None)]
    px = wb.week_prices(prices, W)
    assert px["date"] == "2026-12-04" and px["brent"] == 96.89
    assert px["brent_chg"] == -3.02 and px["spread"] == 11.74 and px["spread_prev"] == 16.47
    assert wb.week_prices(prices, W + timedelta(weeks=1)) is None    # no close in that week


def test_week_eia_changes_in_million_barrels():
    fri = W + timedelta(days=4)
    eia = {"us_crude_stocks": {fri: 424555.0, fri - timedelta(weeks=1): 422194.0, fri - timedelta(weeks=52): 425691.0},
           "us_spr": {fri: 267072.0, fri - timedelta(weeks=1): 270458.0}}
    e = wb.week_eia(eia, W)
    assert e["stocks"] == {"level_mb": 424.6, "chg_mb": 2.4, "yoy_mb": -1.1}
    assert e["spr"]["chg_mb"] == -3.4 and e["spr"]["yoy_mb"] is None
    assert "built 2.4 mb" in wb.stocks_bullet(e) and "released 3.4 mb" in wb.stocks_bullet(e)


def test_csi_bullet_wording():
    c = {"value": 41.0, "chg_1w": -4.1, "regime": "severe", "percentile": 96, "top": ["hormuz"], "top_share": 76}
    t = wb.csi_bullet(c)
    assert t.startswith("The Chokepoint Stress Index fell 4.1 points to 41.0 (severe)")
    assert "Hormuz accounts for 76%" in t
    c.update(chg_1w=0.2, percentile=20)
    assert "held at 41.0" in wb.csi_bullet(c) and "pre-2024 calm" in wb.csi_bullet(c)


def test_signed_never_prints_a_signed_zero():
    assert [wb.signed(v, 0, "%") for v in (-0.3, 0.3, 0.0, -0.6, 2)] == ["0%", "0%", "0%", "-1%", "+2%"]


def test_flow_bullet_rules():
    row = {"id": "hormuz", "transits": 3, "normal": 381, "vs_normal_pct": -99, "prev_vs_normal_pct": -99, "per_day": 0.4}
    assert "still shut" in wb.flow_bullet(row)
    row.update(vs_normal_pct=-60, prev_vs_normal_pct=-90, transits=150, per_day=21.4)
    assert "recovering" in wb.flow_bullet(row)


def test_radar_compares_same_track_with_prewar():
    radar = {"hormuz": [{"date": date(2026, 1, 10), "track": 57, "vessels": 100, "large": 40},
                        {"date": date(2026, 2, 10), "track": 57, "vessels": 120, "large": 40},
                        {"date": date(2026, 12, 2), "track": 57, "vessels": 77, "large": 30},
                        {"date": date(2026, 12, 3), "track": 9, "vessels": 50, "large": 30}]}
    radar["hormuz"] += [{"date": d, "track": 57, "vessels": 77, "large": 30} for d in (date(2026, 11, 4), date(2026, 11, 12), date(2026, 11, 20))]
    r = wb.week_radar(radar, W)["hormuz"]
    assert r["passes"] == 2 and r["window_passes"] == 4 and r["vs_prewar_pct"] == -30     # track 9 has no reference


def test_radar_gives_no_change_on_a_couple_of_passes():
    radar = {"bab_el_mandeb": [{"date": date(2026, 1, 10), "track": 12, "vessels": 12, "large": 8},
                               {"date": date(2026, 12, 2), "track": 12, "vessels": 31, "large": 20},
                               {"date": date(2026, 12, 3), "track": 12, "vessels": 28, "large": 20}]}
    r = wb.week_radar(radar, W)["bab_el_mandeb"]
    assert r["vessels_mean"] == 30 and r["vs_prewar_pct"] is None
    assert wb.radar_change({"passes": 2, "vs_prewar_pct": 136}) == ""     # a frozen brief with two passes
    assert wb.radar_change({"passes": 5, "vs_prewar_pct": -30}) == ", -30% vs pre-war"


def test_dark_new_only_the_week_the_month_completes():
    gfw = {"areas": {"hormuz": {"months": [{"month": "2026-09", "dark_share": 0.6, "unmatched": 1},
                                           {"month": "2026-10", "dark_share": 0.65, "unmatched": 1},
                                           {"month": "2026-11", "dark_share": 0.73, "unmatched": 2}]}}}
    assert wb.week_dark(gfw, W)["new"] is True and wb.week_dark(gfw, W)["month"] == "2026-11"
    assert wb.week_dark(gfw, W + timedelta(weeks=1))["new"] is False
    assert wb.week_dark(gfw, W - timedelta(weeks=1))["month"] == "2026-10"


def test_brief_on_repository_data_is_complete_and_deterministic():
    inp = wb.load_inputs()
    w = max(inp["csi"])
    a, b = wb.build_brief(inp, w), wb.build_brief(inp, w)
    a.pop("generated_at"), b.pop("generated_at")
    assert a == b
    assert 3 <= len(a["bullets"]) <= 5
    assert a["bullets"][0]["kind"] == "csi"
    assert all(x["text"].endswith(".") for x in a["bullets"])
    assert "—" not in " ".join(x["text"] for x in a["bullets"])


def test_rss_is_valid_xml(tmp_path):
    import xml.dom.minidom
    brief = {"week": "2026-11-30", "week_end": "2026-12-06", "published": "2026-12-07", "title": "A & B",
             "bullets": [{"kind": "csi", "text": "x < y."}]}
    doc = xml.dom.minidom.parseString(wb.rss([brief]))
    assert doc.getElementsByTagName("guid")[0].firstChild.data.endswith("/brief/2026-11-30.html")


def test_pick_halves_an_item_told_last_week_unless_it_moved():
    cand = [(2.0, "flow:hormuz", "flow", "a.", 0.0), (1.5, "stocks", "stocks", "b.", 0.2),
            (1.2, "radar", "radar", "c.", 0.1), (0.9, "cape", "cape", "d.", 0.0)]
    assert [c for c, _, _ in wb.pick(cand)] == ["flow:hormuz", "stocks", "radar"]
    assert [c for c, _, _ in wb.pick(cand, {"flow:hormuz"})] == ["stocks", "radar", "flow:hormuz"]
    moved = [(2.0, "flow:hormuz", "flow", "a.", 1.5)] + cand[1:]
    assert wb.pick(moved, {"flow:hormuz"})[0][0] == "flow:hormuz"


def test_tidy_title_restores_names_and_possessives():
    assert wb.tidy_title("us strikes near strait of hormuz") == "US strikes near Strait of Hormuz"
    assert wb.tidy_title("airstrikes on irans chabahar port") == "Airstrikes on Iran's Chabahar port"
    assert wb.tidy_title("us f fighter jet goes down") == "US F fighter jet goes down"
    assert wb.tidy_title("tell us about the red sea") == "Tell us about the Red Sea"
    assert len(wb.tidy_title("word " * 40)) <= 113


def test_spark_svg_has_one_path_and_last_value():
    pts = [{"w": f"2026-11-{d:02d}", "csi": v, "brent": None} for d, v in ((2, 41.0), (9, 40.9), (16, 41.1))]
    svg = wb.spark_svg(pts, "csi", "Stress index", lambda v: f"{v:.1f}", "red")
    assert svg.count("<path") == 1 and ">41.1<" in svg
    assert wb.spark_svg(pts, "brent", "Brent", str, "red") == ""


def test_week_margins_reads_only_the_week_and_before():
    from datetime import date, timedelta

    import weekly_brief as wb
    w = date(2026, 11, 30)
    refined = {}
    for k in range(-14, 14):
        d = w + timedelta(days=k)
        refined[d] = {"brent": 84.0, "ulsd_nyh": (3.0 if k < 0 else 3.5) if k < 7 else 9.9, "jet_usgc": 2.5}
    refined[date(2020, 1, 2)] = {"brent": 60.0, "ulsd_nyh": 2.0, "jet_usgc": 1.8}
    m = wb.week_margins(refined, w)
    assert m["diesel"]["crack"] == round(3.5 * 42 - 84, 1)          # the following week's 9.9 is ignored
    assert m["diesel"]["chg"] == round(0.5 * 42, 1)
    assert m["diesel"]["avg_2019_2025"] == round(2.0 * 42 - 60, 1)
    assert "rose" in wb.margins_bullet(m)


def test_publication_date_is_the_first_day_online_and_never_moves(tmp_path, monkeypatch):
    monkeypatch.setattr(wb, "OUT_JSON", tmp_path)
    w = date(2026, 12, 14)
    assert wb.first_published(w, date(2026, 12, 28)) == "2026-12-28"
    wb.write_brief({"week": "2026-12-14", "published": "2026-12-28"})
    assert wb.first_published(w, date(2027, 1, 4)) == "2026-12-28"  # the same brief written again a week later


def test_brief_written_after_the_fact_has_no_publication_date(tmp_path, monkeypatch):
    monkeypatch.setattr(wb, "OUT_JSON", tmp_path)
    w = date(2026, 10, 12)
    assert wb.first_published(w, date(2026, 12, 13)) is None
    wb.write_brief({"week": "2026-10-12", "published": None})
    assert wb.first_published(w, date(2026, 10, 19)) is None
    brief = {"week": "2026-10-12", "week_end": "2026-10-18", "published": None, "title": "T", "bullets": []}
    assert "<pubDate>" not in wb.rss([brief])


def test_new_brief_keeps_the_date_of_the_one_on_disk(tmp_path, monkeypatch):
    inp = wb.load_inputs()
    w = max(inp["csi"])
    monkeypatch.setattr(wb, "OUT_JSON", tmp_path)
    wb.write_brief({**wb.build_brief(inp, w), "published": "2026-01-01"})
    assert wb.build_brief(inp, w)["published"] == "2026-01-01"
