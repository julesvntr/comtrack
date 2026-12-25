import json
import re
from pathlib import Path

from PIL import Image

import og_image

PAGE = Path(__file__).resolve().parents[1] / "docs" / "index.html"


def redirect(tmp_path, monkeypatch):
    monkeypatch.setattr(og_image, "DATA", tmp_path)
    monkeypatch.setattr(og_image, "OUT", tmp_path / "og.png")
    monkeypatch.setattr(og_image, "ROOT", tmp_path)


def test_normals_round_as_on_the_home_page():
    assert [og_image.whole(x) for x in (150.5, 64.5, 94.4, 1381)] == ["151", "65", "94", "1,381"]


def test_card_uses_the_fonts_of_the_site():
    names = {og_image.font(20).getname()[0], og_image.font(20, display=True).getname()[0]}
    assert any("Inter" in n for n in names) and any("Bricolage" in n for n in names)


def test_every_chokepoint_of_the_home_page_but_panama_is_on_the_card():
    page = PAGE.read_text(encoding="utf-8")
    at = re.search(r"const at = \{(.*?)\};", page)[1]
    home = {k: (float(a), float(b)) for k, a, b in re.findall(r"(\w+): \[(-?[\d.]+), (-?[\d.]+)\]", at)}
    assert {k: v[1:3] for k, v in og_image.POINTS.items()} == home


def test_longest_title_stays_on_the_card(tmp_path, monkeypatch):
    (tmp_path / "transits_weekly.json").write_text(json.dumps(
        {"weeks": ["2026-09-28"], "chokepoints": {"hormuz": {"transits": [1388], "normal": [1388.0]}}}))
    redirect(tmp_path, monkeypatch)
    f = og_image.font(43, display=True)
    lines = og_image.wrap(og_image.headline(), f, 384 * og_image.S, -0.035 * 43 * og_image.S)
    assert len(lines) <= 5
    og_image.main()


def test_card_is_drawn_even_without_data(tmp_path, monkeypatch):
    redirect(tmp_path, monkeypatch)
    monkeypatch.setattr(og_image, "ASSETS", tmp_path)
    og_image.main()
    assert Image.open(tmp_path / "og.png").size == (1200, 630)
