"""Social preview card for the site (Open Graph / Twitter), redrawn from the data every week.

Writes docs/og.png, 1200x630: the chart of the sea that opens the home page, with the tankers of the
latest week against a normal one. Same map, colours and fonts as docs/index.html. Every input is
optional: a missing file drops that element instead of failing the weekly run.
"""
import csv
import json
import math
import re
from datetime import date
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from series import transits_paused

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "docs" / "data"
ASSETS = ROOT / "docs" / "assets"
OUT = ROOT / "docs" / "og.png"

W, H, S = 1200, 630, 3  # drawn at 3x, then downsampled for smooth lines

# Same colours as the site (docs/assets/comtrack.css): magenta only for the missing tankers
SEA = (211, 228, 233)
SHOAL = (188, 214, 222)
LAND = (243, 246, 246)
COAST = (127, 154, 163)
LANE = (91, 125, 136)
WHITE = (255, 255, 255)
TEXT = (16, 38, 46)
MUTED = (63, 89, 98)
SIGNAL = (163, 21, 91)

# Frame of the map: north-west corner and pixels per degree (latitude stretched as on the home page)
LON0, LAT0, KX = -55.0, 46.6, 6.4
KY = KX * 1.13
PANEL = (32, 32, 468)  # left, top, right of the text, clear of every chokepoint

# Position, then label offset and anchor
POINTS = {
    "malacca": ("Malacca", 1.8, 102.6, -54, 34, "r"),
    "cape_good_hope": ("Cape of Good Hope", -35.4, 18.5, 32, -2, "l"),
    "bosporus": ("Bosporus", 41.1, 29.05, 34, -2, "l"),
    "suez": ("Suez Canal", 30.4, 32.5, 27, -20, "l"),
    "bab_el_mandeb": ("Bab el-Mandeb", 12.7, 43.4, -8, 47, "r"),
    "hormuz": ("Hormuz", 26.4, 56.3, 52, -28, "l"),
}

FALLBACK_DIRS = ["/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/dejavu", "/Library/Fonts", "/System/Library/Fonts/Supplemental"]


def font(size, weight=400, display=False):
    """The site's own fonts (variable woff2), or a system one if this build of Pillow cannot read them."""
    try:
        f = ImageFont.truetype(str(ASSETS / "fonts" / ("bricolage-grotesque-latin.woff2" if display else "inter-latin.woff2")), size * S)
        f.set_variation_by_axes([min(size, 96), weight] if display else [weight])
        return f
    except (OSError, NotImplementedError):
        pass
    for d in FALLBACK_DIRS:
        for n in ("DejaVuSans-Bold.ttf", "Arial Bold.ttf") if weight >= 600 else ("DejaVuSans.ttf", "Arial.ttf"):
            if (Path(d) / n).exists():
                return ImageFont.truetype(str(Path(d) / n), size * S)
    return ImageFont.load_default(size * S)


def read_json(name):
    try:
        return json.loads((DATA / name).read_text())
    except (OSError, ValueError):
        return None


def last_transit_day():
    try:
        with open(DATA / "portwatch.csv", newline="") as f:
            days = [r["date"] for r in csv.DictReader(f) if r.get("chokepoint") == "hormuz" and r.get("n_tanker")]
        return date.fromisoformat(max(days))
    except (OSError, KeyError, ValueError):
        return None


def latest_week():
    """The last week of transits and, for each chokepoint, (tankers seen, tankers in a normal week)."""
    tw = read_json("transits_weekly.json") or {}
    if not tw.get("weeks"):
        return None, {}
    counts = {k: (c["transits"][-1], c["normal"][-1]) for k, c in (tw.get("chokepoints") or {}).items()
              if c.get("transits") and c.get("normal") and c["normal"][-1]}
    return date.fromisoformat(tw["weeks"][-1]), counts


def whole(x):
    """Half goes up, as in the browser: the card and the home page print the same normal."""
    return f"{math.floor(x + 0.5):,}"


def headline():
    """The title of the home page, from the latest week, or a plain description when the file is missing."""
    week, counts = latest_week()
    if "hormuz" in counts:
        now, normal = counts["hormuz"]
        return f"AIS saw {now} tankers cross Hormuz in the week of {week.day} {week.strftime('%B')}. A normal week is {whole(normal)}."
    return "Tankers through Hormuz and the other oil chokepoints, week by week."


def fmt_day(d):
    return f"{d.day} {d.strftime('%b %Y')}"


def project(lat, lon):
    return (lon - LON0) * KX * S, (LAT0 - lat) * KY * S


def coastlines():
    """Rings of assets/world.svg, drawn at 5 px a degree from 62 N, 100 W, in card pixels."""
    try:
        svg = (ASSETS / "world.svg").read_text()
    except OSError:
        return []
    rings = []
    for d in re.findall(r' d="([^"]+)"', svg):
        for part in d.split("M")[1:]:
            ring = [project(62 - float(y) / 5, float(x) / 5 - 100) for x, y in re.findall(r"(-?[\d.]+),(-?[\d.]+)", part)]
            if len(ring) > 2:
                rings.append(ring)
    return rings


def signed_area(ring):
    return sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1], strict=True)) / 2


def stroke(dr, pts, fill, width):
    """A line with round joints and ends, in card pixels."""
    w = max(1, round(width * S))
    dr.line(pts, fill=fill, width=w, joint="curve")
    if w > 3:
        for x, y in (pts[0], pts[-1]):
            dr.ellipse([x - w / 2, y - w / 2, x + w / 2, y + w / 2], fill=fill)


def draw_land(img):
    rings = coastlines()
    if not rings:
        return
    main_sign = signed_area(max(rings, key=lambda r: abs(signed_area(r)))) > 0
    dr = ImageDraw.Draw(img)
    halo = tuple(round(0.55 * a + 0.45 * b) for a, b in zip(SHOAL, SEA, strict=True))
    for color, width in ((halo, 16), (SHOAL, 8)):
        for r in rings:
            stroke(dr, r + r[:1], color, width)
    land = Image.new("L", img.size, 0)
    for r in sorted(rings, key=lambda r: (signed_area(r) > 0) != main_sign):  # a ring turning the other way is an inland sea, cut last
        ring = Image.new("L", img.size, 0)
        ImageDraw.Draw(ring).polygon(r, fill=255)
        land = ImageChops.lighter(land, ring) if (signed_area(r) > 0) == main_sign else ImageChops.subtract(land, ring)
    water = img.copy()
    img.paste(LAND, (0, 0), land)
    for r in rings:  # inland seas keep their shoals
        if (signed_area(r) > 0) != main_sign:
            hole = Image.new("L", img.size, 0)
            ImageDraw.Draw(hole).polygon(r, fill=255)
            img.paste(water, (0, 0), ImageChops.subtract(hole, land))
    for r in rings:
        stroke(dr, r + r[:1], COAST, 0.8)


def draw_lanes(img):
    """Seaborne crude of the latest trade year; hollow magenta for the barrels that came through Hormuz."""
    doc = read_json("sea_lanes.json") or {}
    lanes = []
    for total, hormuz, pts in doc.get("lanes") or []:
        parts, prev = [], None
        for lat, lon in pts:  # cut where a lane crosses the date line
            if prev is None or abs(lon - prev) >= 90:
                parts.append([])
            parts[-1].append(project(lat, lon))
            prev = lon
        lanes += [(total, hormuz, p) for p in parts if len(p) > 1]

    def width(v):
        return max(0.9, v / 13300 * 22)

    layer = Image.new("L", img.size, 0)
    dr = ImageDraw.Draw(layer)
    for total, hormuz, p in lanes:
        if total - hormuz > 40:
            stroke(dr, p, 191, width(total - hormuz))
    img.paste(LANE, (0, 0), layer)
    dr = ImageDraw.Draw(img)
    magenta = [(width(h), p) for _, h, p in lanes if h > 250]
    for w, p in magenta:
        stroke(dr, p, SIGNAL, w + 1.8)
    for w, p in magenta:
        if w > 1.4:
            stroke(dr, p, SEA, w - 1)
    return doc.get("year") if lanes else None


def gauge(dr, x, y, now, normal, scale=1.9):
    """Ring: a normal week. Disc: the latest week. Areas follow the counts."""
    color = SIGNAL if now < 0.5 * normal else TEXT

    def disc(n, **kw):
        r = math.sqrt(n) * scale * S
        dr.ellipse([x - r, y - r, x + r, y + r], **kw)

    disc(normal, fill=WHITE, outline=color, width=round(2.5 * S))
    disc(now, fill=color)
    if now > normal:
        disc(normal, outline=WHITE, width=2 * S)


def draw_points(dr, counts):
    for k, (name, lat, lon, dx, dy, side) in POINTS.items():
        if k not in counts:
            continue
        now, normal = counts[k]
        x, y = project(lat, lon)
        gauge(dr, x, y, now, normal)
        big = k == "hormuz"
        color = SIGNAL if now < 0.5 * normal else TEXT
        halo = dict(stroke_width=3 * S, stroke_fill=SEA)
        dr.text((x + dx * S, y + dy * S), name, fill=TEXT, font=font(26 if big else 20, 650), anchor=side + "s", **halo)
        dr.text((x + dx * S, y + (dy + (30 if big else 24)) * S), f"{now} of {whole(normal)}", fill=color,
                font=font(26 if big else 20, 500), anchor=side + "s", **halo)


def tracked(dr, xy, text, f, spacing=0.0):
    """Text set tighter than the font's own spacing, as the titles of the site; returns its width."""
    x, y = xy
    for i, c in enumerate(text):
        if dr:
            dr.text((x, y), c, fill=TEXT, font=f, anchor="ls")
        x += f.getlength(text[i:i + 2]) - f.getlength(text[i + 1:i + 2]) + spacing  # keeps the kerning of the pair
    return x - xy[0]


def wrap(text, f, width, spacing):
    lines = [""]
    for word in text.split():
        trial = f"{lines[-1]} {word}".strip()
        if tracked(None, (0, 0), trial, f, spacing) <= width:
            lines[-1] = trial
        else:
            lines.append(word)
    return lines


def draw_panel(img, week, lane_year):
    """The text of the card on a sheet of frosted sea, as on the home page."""
    last, notes = last_transit_day(), []
    if week:
        notes.append("Ring: a normal week. Disc: tankers seen on AIS.")
    if last:
        notes.append(f"IMF PortWatch transits stop on {fmt_day(last)}." if transits_paused(last) else f"Transits: IMF PortWatch, to {fmt_day(last)}.")
    if lane_year:
        notes += [f"Lanes: seaborne crude in {lane_year}, from CEPII BACI.", "Magenta lanes: crude that came through Hormuz."]

    x0, y0, x1 = (v * S for v in PANEL)
    left, title, tight = x0 + 28 * S, font(43, 400, display=True), -0.035 * 43 * S
    lines = wrap(headline(), title, x1 - left - 24 * S, tight)
    title_y = y0 + 112 * S
    notes_y = title_y + (len(lines) - 1) * 46 * S + 48 * S
    y1 = notes_y + (24 * (len(notes) - 1) + 28) * S if notes else notes_y - 12 * S

    shape = Image.new("L", img.size, 0)
    ImageDraw.Draw(shape).rounded_rectangle([x0, y0, x1, y1], radius=18 * S, fill=255)
    shadow = ImageChops.offset(shape, 0, 10 * S).filter(ImageFilter.GaussianBlur(15 * S)).point(lambda v: v * 0.16)
    img.paste((3, 10, 14), (0, 0), shadow)
    sheet = Image.blend(img.filter(ImageFilter.GaussianBlur(16 * S)), Image.new("RGB", img.size, SEA), 0.9)
    img.paste(sheet, (0, 0), shape)
    dr = ImageDraw.Draw(img)
    dr.rounded_rectangle([x0, y0, x1, y1], radius=18 * S, outline=COAST, width=S)

    tracked(dr, (left, y0 + 48 * S), "Comtrack", font(27, 500, display=True), -0.02 * 27 * S)
    for i, line in enumerate(lines):
        tracked(dr, (left, title_y + 46 * i * S), line, title, tight)
    for i, line in enumerate(notes):
        dr.text((left, notes_y + 24 * i * S), line, fill=MUTED, font=font(16), anchor="ls")


def main():
    week, counts = latest_week()
    img = Image.new("RGB", (W * S, H * S), SEA)
    draw_land(img)
    lane_year = draw_lanes(img)
    draw_points(ImageDraw.Draw(img), counts)
    draw_panel(img, week, lane_year)
    img.resize((W, H), Image.LANCZOS).quantize(192, dither=Image.Dither.NONE).save(OUT, optimize=True)
    print(f"wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size // 1024} KB), week {week or 'n/a'}, chokepoints: {len(counts)}")


if __name__ == "__main__":
    main()
