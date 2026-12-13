import sys
from datetime import date
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "analysis"))
import og_image


def test_crisis_yoy_compares_same_days_a_year_apart():
    pts = [(date(2025, 3, 1), 40.0), (date(2025, 3, 2), 60.0), (date(2026, 3, 1), 1.0), (date(2026, 3, 2), 4.0)]
    assert round(og_image.crisis_yoy(pts), 6) == -95.0


def test_weekly_groups_on_mondays():
    pts = [(date(2026, 12, 7), 1.0), (date(2026, 12, 9), 3.0), (date(2026, 12, 14), 5.0)]
    assert og_image.weekly(pts) == [(date(2026, 12, 7), 2.0), (date(2026, 12, 14), 5.0)]


def test_card_is_drawn_even_without_data(tmp_path, monkeypatch):
    monkeypatch.setattr(og_image, "DATA", tmp_path)
    monkeypatch.setattr(og_image, "OUT", tmp_path / "og.png")
    monkeypatch.setattr(og_image, "ROOT", tmp_path)
    og_image.main()
    assert Image.open(tmp_path / "og.png").size == (1200, 630)
