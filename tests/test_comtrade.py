import json
from datetime import date

import comtrade


def rec(**kw):
    base = {"period": "202606", "reporterISO": "JPN", "partnerISO": "SAU", "partnerCode": 682, "partner2Code": 0,
            "customsCode": "C00", "motCode": 0, "netWgt": 1000.0, "qty": 1000.0, "qtyUnitCode": 8, "primaryValue": 600.0}
    return {**base, **kw}


def test_periods_stop_at_current_month():
    assert comtrade.periods(2025, date(2026, 3, 1))[-1] == "202512"
    assert comtrade.periods(2026, date(2026, 3, 1)) == ["202601", "202602", "202603"]


def test_parse_keeps_bilateral_rows_only():
    rows = comtrade.parse([
        rec(),
        rec(partnerCode=0, partnerISO="W00"),           # world total
        rec(motCode=2100),                                # breakdown by transport mode
        rec(partnerISO="S19", partnerCode=490, netWgt=None, qty=5.0),
        rec(reporterISO="IND", partnerISO="RUS", partnerCode=643, netWgt=None, qty=7.0, qtyUnitCode=5),
    ])
    assert rows == [("2026-06", "JPN", "SAU", 1000.0, 600.0), ("2026-06", "JPN", "TWN", 5.0, 600.0), ("2026-06", "IND", "RUS", None, 600.0)]


def test_fetch_sends_key_and_raises_on_error():
    seen = {}

    def get(url, timeout, headers):
        seen.update(headers)
        return json.dumps({"data": [rec()], "error": ""}).encode()
    assert len(comtrade.fetch(2025, "k", get=get)) == 1 and seen["Ocp-Apim-Subscription-Key"] == "k"

    def bad(url, timeout, headers):
        return json.dumps({"data": [], "error": "quota"}).encode()
    try:
        comtrade.fetch(2025, "k", get=bad)
        raise AssertionError("no error raised")
    except RuntimeError as e:
        assert "quota" in str(e)


def test_main_skips_without_key(monkeypatch, capsys):
    monkeypatch.delenv("COMTRADE_API_KEY", raising=False)
    comtrade.main()
    assert "skipped" in capsys.readouterr().out
