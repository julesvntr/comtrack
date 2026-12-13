import fed_h10

CSV = ('"Series Description","Broad Dollar Index -- Nominal, Daily","Major Dollar Index -- Nominal, Daily"\n'
       '"Unit:","Number","Number"\n"Multiplier:","1","1"\n"Currency:","NA","NA"\n'
       '"Unique Identifier:","H10/H10/JRXWTFB_N.B","H10/H10/JRXWTFN_N.B"\n'
       '"Time Period","JRXWTFB_N.B","JRXWTFN_N.B"\n'
       "2026-11-26,ND,ND\n2026-11-27,123.9881,116.7645\n2026-11-30,124.3334,117.3717\n2026-12-04,124.5892,117.4684\n")


def test_parse_csv_reads_the_broad_index_and_skips_no_data():
    assert fed_h10.parse_csv(CSV, "JRXWTFB_N.B") == [("2026-11-27", 123.9881), ("2026-11-30", 124.3334), ("2026-12-04", 124.5892)]


def test_package_id_is_the_token_before_the_label():
    html = ('<input value="' + "a" * 32 + '"><label>Other</label><input value="' + "0f" * 16 + '">'
            "<label>H.10 Statistical Release - Daily Indexes [csv]</label><input value=\"" + "b" * 32 + '">')
    assert fed_h10.package_id(html) == "0f" * 16


def test_weekly_mean_friday_weeks():
    pts = [("2026-11-30", 1.0), ("2026-12-04", 3.0), ("2026-12-07", 10.0)]
    assert fed_h10.weekly_mean(pts) == [("2026-12-04", 2.0), ("2026-12-11", 10.0)]


def test_build_keeps_previous_on_failure():
    def boom():
        raise RuntimeError("down")
    prev = {"usd_broad": {"points": [["2026-12-04", 124.45]]}}
    s = fed_h10.build(fed_h10.SERIES, text_getter=boom, previous=prev)["series"][0]
    assert s["points"] == [["2026-12-04", 124.45]] and "error" in s
