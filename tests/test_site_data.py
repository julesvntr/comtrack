import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "analysis"))
import site_data


def test_recent_rows_keeps_the_last_days_of_every_chokepoint():
    rows = [{"date": d, "chokepoint": c} for d in ("2025-01-01", "2025-12-01", "2026-01-10") for c in ("hormuz", "suez")]
    kept = site_data.recent_rows(rows, days=60)
    assert {(r["date"], r["chokepoint"]) for r in kept} == {(d, c) for d in ("2025-12-01", "2026-01-10") for c in ("hormuz", "suez")}


def test_recent_rows_handles_an_empty_file():
    assert site_data.recent_rows([]) == []
