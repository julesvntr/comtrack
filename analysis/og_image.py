"""Social preview card for the site (Open Graph / Twitter), redrawn from the data every week.

Writes docs/og.png, 1200x630: Hormuz tanker transits against Brent since 2025 and three
headline figures. Every input is optional: a missing file or field drops that element
instead of failing the weekly run.
"""
import csv
import json
from datetime import date, timedelta
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from series import transits_paused

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "docs" / "data"
OUT = ROOT / "docs" / "og.png"

W, H, S = 1200, 630, 2  # drawn at 2x, then downsampled for smooth lines
CRISIS = date(2026, 3, 1)
START = date(2025, 1, 1)

# Same colours as the site (docs/assets/comtrack.css): sea, ink, and magenta for the missing tankers
BG = (211, 228, 233)
PANEL = (255, 255, 255)
GRID = (219, 230, 234)
TEXT = (16, 38, 46)
MUTED = (63, 89, 98)
SIGNAL = (163, 21, 91)
SHADE = (247, 236, 242)

FONT_DIRS = ["/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/dejavu", "/Library/Fonts", "/System/Library/Fonts/Supplemental"]


def font(size, bold=False):
    names = ["DejaVuSans-Bold.ttf", "Arial Bold.ttf"] if bold else ["DejaVuSans.ttf", "Arial.ttf"]
    for d in FONT_DIRS:
        for n in names:
            p = Path(d) / n
            if p.exists():
                return ImageFont.truetype(str(p), size * S)
    return ImageFont.load_default(size * S)


def read_json(name):
    try:
        return json.loads((DATA / name).read_text())
    except (OSError, ValueError):
        return None


def read_csv(name):
    try:
        with open(DATA / name, newline="") as f:
            return list(csv.DictReader(f))
    except OSError:
        return []


def weekly(points):
    """Average (date, value) points by ISO week, keyed on the Monday."""
    acc = {}
    for d, v in points:
        k = d - timedelta(days=d.weekday())
        acc.setdefault(k, []).append(v)
    return sorted((k, sum(v) / len(v)) for k, v in acc.items())


def hormuz_series():
    pts = []
    for r in read_csv("portwatch.csv"):
        if r.get("chokepoint") != "hormuz":
            continue
        try:
            pts.append((date.fromisoformat(r["date"]), float(r["n_tanker"])))
        except (KeyError, ValueError):
            continue
    return pts


def brent_series():
    pts = []
    for r in read_csv("prices_daily.csv"):
        try:
            pts.append((date.fromisoformat(r["date"]), float(r["brent"])))
        except (KeyError, ValueError):
            continue
    return pts


def crisis_yoy(pts):
    """Visible transits since the closure against the same calendar days a year earlier, in %."""
    by_day = dict(pts)
    now = [v for d, v in pts if d >= CRISIS]
    before = [by_day[d.replace(year=d.year - 1)] for d, _ in pts
              if d >= CRISIS and not (d.month == 2 and d.day == 29) and d.replace(year=d.year - 1) in by_day]
    if not now or not before or sum(before) == 0:
        return None
    return 100 * (sum(now) / len(now) / (sum(before) / len(before)) - 1)


def fmt_day(d):
    return f"{d.day} {d.strftime('%b %Y')}"


def draw_panel(dr, box, series, color, label, unit_fmt, t0, t1):
    x0, y0, x1, y1 = box
    vals = [v for d, v in series if t0 <= d <= t1]
    if len(vals) < 2:
        return
    lo, hi = min(vals), max(vals)
    pad = (hi - lo) * 0.08 or 1
    lo, hi = max(0, lo - pad) if lo >= 0 else lo - pad, hi + pad
    span = (t1 - t0).days

    def X(d):
        return x0 + (d - t0).days / span * (x1 - x0)

    def Y(v):
        return y1 - (v - lo) / (hi - lo) * (y1 - y0)

    for frac in (0, 0.5, 1):
        yy = y0 + frac * (y1 - y0)
        dr.line([(x0, yy), (x1, yy)], fill=GRID, width=1 * S)
        v = hi - frac * (hi - lo)
        dr.text((x0 - 10 * S, yy), unit_fmt(v), fill=MUTED, font=font(13), anchor="rm")
    line = [(X(d), Y(v)) for d, v in series if t0 <= d <= t1]
    dr.line(line, fill=color, width=4 * S, joint="curve")
    lx, ly = line[-1]
    dr.ellipse([lx - 6 * S, ly - 6 * S, lx + 6 * S, ly + 6 * S], fill=color)
    dr.text((x0, y0 - 12 * S), label, fill=color, font=font(16, True), anchor="ls")


def headline():
    """Two lines from the latest week of transits, or a plain description when the file is missing."""
    tw = read_json("transits_weekly.json") or {}
    c = (tw.get("chokepoints") or {}).get("hormuz") or {}
    if c.get("transits") and c.get("normal") and c["normal"][-1] and tw.get("weeks"):
        week = date.fromisoformat(tw["weeks"][-1])
        return [f"AIS saw {c['transits'][-1]} tankers cross Hormuz", f"in the week of {week.day} {week.strftime('%B')}. Normal: {c['normal'][-1]:.0f}."]
    return ["Tankers through the world's", "oil chokepoints, week by week"]


def main():
    hz_daily, brent_daily = hormuz_series(), brent_series()
    hz, brent = weekly(hz_daily), weekly(brent_daily)
    yoy = crisis_yoy(hz_daily)
    stress = read_json("stress_index.json") or {}
    premium = ((read_json("risk_premium.json") or {}).get("summary") or {})

    img = Image.new("RGB", (W * S, H * S), BG)
    dr = ImageDraw.Draw(img)
    M = 56 * S

    dr.text((M, 54 * S), "Comtrack, weekly monitor of the oil chokepoints", fill=MUTED, font=font(19), anchor="ls")
    for i, line in enumerate(headline()):
        dr.text((M, (112 + 54 * i) * S), line, fill=TEXT, font=font(44, True), anchor="ls")

    # Chart: two stacked panels sharing a time axis, crisis shaded
    cx0, cx1 = M + 52 * S, 760 * S
    top, mid, bot = 236 * S, 386 * S, 536 * S
    ends = [s[-1][0] for s in (hz, brent) if s]
    t1 = max(ends) if ends else date.today()
    t0 = START
    span = (t1 - t0).days or 1
    dr.rectangle([cx0 - 10 * S, top - 40 * S, cx1 + 14 * S, bot + 30 * S], fill=PANEL)
    sx = cx0 + max(0, (CRISIS - t0).days) / span * (cx1 - cx0)
    dr.rectangle([sx, top - 6 * S, cx1, bot + 4 * S], fill=SHADE)
    dr.text((sx + 8 * S, bot - 6 * S), "Hormuz closed, 1 Mar 2026", fill=SIGNAL, font=font(13), anchor="ls")
    draw_panel(dr, (cx0, top, cx1, mid - 34 * S), hz, SIGNAL, "Hormuz: AIS-visible tankers per day (weekly)",
               lambda v: f"{v:.0f}", t0, t1)
    draw_panel(dr, (cx0, mid + 10 * S, cx1, bot), brent, TEXT, "Brent, USD per barrel (weekly)",
               lambda v: f"{v:.0f}", t0, t1)
    for y in range(t0.year, t1.year + 1):
        d = date(y, 1, 1)
        if t0 <= d <= t1:
            xx = cx0 + (d - t0).days / span * (cx1 - cx0)
            dr.text((xx, bot + 22 * S), str(y), fill=MUTED, font=font(13), anchor="ms")

    # Headline figures
    kx, ky = 810 * S, 236 * S
    figures = []
    if yoy is not None:
        figures.append((f"{yoy:+.0f}%".replace("-", "−"), "visible tankers at Hormuz", "since the closure, vs a year earlier", SIGNAL))
    if premium.get("premium_usd") is not None:
        p = premium["premium_usd"]
        lo, hi = premium.get("band_usd") or (None, None)
        inside = lo is not None and lo <= premium.get("brent", 0) <= hi
        figures.append((f"{p:+.0f} USD".replace("-", "−"), "Brent against its fair value", f"{'inside' if inside else 'outside'} the model's noise band", TEXT))
    latest = stress.get("latest") or {}
    if latest.get("csi") is not None:
        figures.append((f"{latest['csi']:.1f}", "chokepoint stress index", f"out of 100, {latest.get('regime') or ''}".rstrip(", "), TEXT))
    for i, (big, l1, l2, col) in enumerate(figures[:3]):
        y = ky + i * 112 * S
        dr.text((kx, y), big, fill=col, font=font(42, True), anchor="ls")
        dr.text((kx, y + 26 * S), l1, fill=TEXT, font=font(17), anchor="ls")
        dr.text((kx, y + 48 * S), l2, fill=MUTED, font=font(14), anchor="ls")

    last_days = [s[-1][0] for s in (hz_daily, brent_daily) if s]
    stamp = f"Data to {fmt_day(min(last_days))}" if last_days else ""
    if hz_daily and transits_paused(hz_daily[-1][0]):
        stamp = f"IMF PortWatch transits stop on {fmt_day(hz_daily[-1][0])}."
    dr.text((M, (H - 34) * S), "julesvntr.github.io/comtrack", fill=TEXT, font=font(17, True), anchor="ls")
    dr.text(((W - 56) * S, (H - 34) * S), f"Free public data, updated weekly. {stamp}".strip(),
            fill=MUTED, font=font(15), anchor="rs")

    # 192-colour palette: same look on a flat design, a third of the bytes
    img.resize((W, H), Image.LANCZOS).quantize(192, dither=Image.Dither.NONE).save(OUT, optimize=True)
    print(f"wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size // 1024} KB), {stamp or 'no data'}, figures: {len(figures)}")


if __name__ == "__main__":
    main()
