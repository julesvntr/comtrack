"""Static figures for the Hormuz research note (docs/research/).

Reads docs/data/analysis.json and writes two SVG files. The note is a dated
document, so the figures are frozen at the data cutoff given below.
Run: python analysis/note_figures.py
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "research"
CUTOFF = "2026-12-04"
START = "2025-01-01"

BRENT, FLOWS, SPREAD = "#257de0", "#f47230", "#0f8a6c"
TEXT, TEXT2, GRID = "#1c2430", "#5b6675", "#e6e9ee"
FONT = "font-family:system-ui,-apple-system,Segoe UI,Helvetica,Arial,sans-serif"


def _panel(rows, key, color, y0, h, x0, w, ymin, ymax, ticks, title, fmt, crisis_x):
    out = []
    sy = lambda v: y0 + h - (v - ymin) / (ymax - ymin) * h
    out.append(f'<text x="{x0}" y="{y0 - 8}" style="font-size:12px;font-weight:600;fill:{TEXT}">{title}</text>')
    for t in ticks:
        y = sy(t)
        out.append(f'<line x1="{x0}" x2="{x0 + w}" y1="{y:.1f}" y2="{y:.1f}" stroke="{GRID}"/>')
        out.append(f'<text x="{x0 - 6}" y="{y + 4:.1f}" text-anchor="end" style="font-size:10px;fill:{TEXT2}">{fmt(t)}</text>')
    out.append(f'<rect x="{crisis_x:.1f}" y="{y0}" width="{x0 + w - crisis_x:.1f}" height="{h}" fill="rgba(236,70,71,.07)"/>')
    pts, n = [], len(rows)
    for i, r in enumerate(rows):
        v = r[key]
        if v is None:
            continue
        pts.append(f"{x0 + i / (n - 1) * w:.1f},{sy(v):.1f}")
    out.append(f'<polyline points="{" ".join(pts)}" fill="none" stroke="{color}" stroke-width="2" stroke-linejoin="round"/>')
    return out


def market_figure(rows):
    W, x0, w = 720, 46, 660
    n = len(rows)
    xi = lambda d: x0 + next(i for i, r in enumerate(rows) if r["w"] >= d) / (n - 1) * w
    crisis_x = xi("2026-03-01")
    for r in rows:
        r["spread"] = round(r["brent"] - r["wti"], 2) if r["brent"] and r["wti"] else None
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} 470" style="{FONT}">',
             f'<rect width="{W}" height="470" fill="#fff"/>']
    parts += _panel(rows, "hormuz", FLOWS, 24, 100, x0, w, 0, 70, [0, 20, 40, 60],
                    "Hormuz: tankers visible on AIS per day (weekly average, IMF PortWatch)", lambda t: f"{t:g}", crisis_x)
    parts += _panel(rows, "brent", BRENT, 172, 130, x0, w, 50, 140, [60, 80, 100, 120, 140],
                    "Brent spot, USD/bbl (EIA, weekly)", lambda t: f"{t:g}", crisis_x)
    parts += _panel(rows, "spread", SPREAD, 350, 80, x0, w, -5, 35, [0, 10, 20, 30],
                    "Brent minus WTI, USD/bbl", lambda t: f"{t:g}", crisis_x)
    for lab, d in [("Jan 25", "2025-01-01"), ("Jul 25", "2025-07-01"), ("Jan 26", "2026-01-01"),
                   ("Mar 26: closure", "2026-03-01"), ("Jul 26", "2026-07-01"), ("Dec 26", "2026-12-01")]:
        x = xi(d)
        parts.append(f'<text x="{x:.1f}" y="450" text-anchor="middle" style="font-size:10px;fill:{TEXT2}">{lab}</text>')
    parts.append("</svg>")
    return "\n".join(parts)


SCEN = [  # label, prob, low, high, mid
    ("A. Negotiated reopening", 35, 68, 75, 72),
    ("B. Managed closure (status quo)", 45, 82, 95, 88),
    ("C. Escalation", 20, 105, 130, 118),
]
FUT, EV = 84.8, round(sum(p * m for _, p, _, _, m in SCEN) / 100, 1)


def scenario_figure():
    W, x0, w, lo, hi = 720, 230, 460, 60, 135
    sx = lambda v: x0 + (v - lo) / (hi - lo) * w
    p = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} 210" style="{FONT}">',
         f'<rect width="{W}" height="210" fill="#fff"/>']
    for t in range(60, 136, 10):
        p.append(f'<line x1="{sx(t):.1f}" x2="{sx(t):.1f}" y1="14" y2="160" stroke="{GRID}"/>')
        p.append(f'<text x="{sx(t):.1f}" y="176" text-anchor="middle" style="font-size:10px;fill:{TEXT2}">{t}</text>')
    p.append(f'<text x="{x0 + w / 2}" y="196" text-anchor="middle" style="font-size:10px;fill:{TEXT2}">Brent front-month, average 1Q27, USD/bbl</text>')
    for i, (lab, pr, a, b, m) in enumerate(SCEN):
        y = 34 + i * 44
        p.append(f'<text x="{x0 - 10}" y="{y + 4}" text-anchor="end" style="font-size:12px;fill:{TEXT};font-weight:600">{lab}</text>')
        p.append(f'<text x="{x0 - 10}" y="{y + 18}" text-anchor="end" style="font-size:11px;fill:{TEXT2}">probability {pr}%</text>')
        p.append(f'<rect x="{sx(a):.1f}" y="{y - 6}" width="{sx(b) - sx(a):.1f}" height="14" rx="4" fill="{BRENT}" fill-opacity="{0.35 + pr / 100:.2f}"/>')
        p.append(f'<circle cx="{sx(m):.1f}" cy="{y + 1}" r="4.5" fill="#fff" stroke="{TEXT}" stroke-width="2"/>')
        p.append(f'<text x="{sx(b) + 8:.1f}" y="{y + 5}" style="font-size:11px;fill:{TEXT}">{a} to {b}</text>')
    for v, lab, dash in [(FUT, f"Futures 11 Dec: {FUT}", "4 3"), (EV, f"Probability-weighted: {EV}", "")]:
        p.append(f'<line x1="{sx(v):.1f}" x2="{sx(v):.1f}" y1="10" y2="160" stroke="{TEXT}" stroke-width="1.5" stroke-dasharray="{dash}"/>')
    p.append(f'<text x="{sx(FUT) - 4:.1f}" y="10" text-anchor="end" style="font-size:10px;fill:{TEXT}">Futures 11 Dec: {FUT}</text>')
    p.append(f'<text x="{sx(EV) + 4:.1f}" y="10" style="font-size:10px;fill:{TEXT}">Probability-weighted: {EV}</text>')
    p.append("</svg>")
    return "\n".join(p)


def main():
    data = json.loads((ROOT / "docs" / "data" / "analysis.json").read_text())
    rows = [dict(r) for r in data["series"] if START <= r["w"] <= CUTOFF]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "fig-market.svg").write_text(market_figure(rows))
    (OUT / "fig-scenarios.svg").write_text(scenario_figure())
    print("expected value", EV)


if __name__ == "__main__":
    main()
