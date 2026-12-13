import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "collectors"))
import fred  # noqa: E402


def test_parse_csv_skips_missing():
    text = "observation_date,DTWEXBGS\n2026-12-01,124.1\n2026-12-02,.\n2026-12-03,\n2026-12-04,124.5\n"
    assert fred.parse_csv(text) == [("2026-12-01", 124.1), ("2026-12-04", 124.5)]


def test_weekly_mean_friday_weeks():
    pts = [("2026-11-30", 1.0), ("2026-12-04", 3.0), ("2026-12-07", 10.0)]
    assert fred.weekly_mean(pts) == [("2026-12-04", 2.0), ("2026-12-11", 10.0)]


def test_build_keeps_previous_on_failure():
    def boom(sid):
        raise RuntimeError("down")
    prev = {"usd_broad": {"points": [["2026-12-04", 124.5]]}}
    out = fred.build(fred.SERIES, getter=boom, previous=prev)
    s = out["series"][0]
    assert s["points"] == [["2026-12-04", 124.5]] and "error" in s
