"""Monthly crude oil imports by origin from UN Comtrade (HS 2709), as declared by the importers.

BACI (collectors/baci.py) is complete and reconciled but annual and two years behind. Comtrade's
monthly declarations arrive within two to six months for the countries that report monthly
(Japan, India, the EU members, the United States, Turkey, Thailand...), which is enough to see 2025
and the 2026 Hormuz closure from the importers' side. Not every importer reports every month: the
coverage of each month is written with the data and shown on the page.

Needs the free API key in COMTRADE_API_KEY (comtrade.un.org, My API portal); without it the step
is skipped and the previous file kept. Free tier: 500 calls a day, 100,000 records a call; one call
per year and reporter group is enough.

Licence: UN Comtrade terms. Free visualisation tools may hold up to 100,000 original records with
the credit "Source: UN Comtrade"; the file keeps far fewer, converted to barrels a day by the model.

Writes docs/data/crude_trade_monthly.csv (period YYYY-MM, importer, exporter as ISO3, net weight in
kg, value in USD). On failure the previous file is kept.
"""
import csv
import functools
import json
import os
import sys
import time
from datetime import UTC, datetime

from common import DATA, http_get

URL = ("https://comtradeapi.un.org/data/v1/get/C/M/HS?period={periods}&cmdCode=2709&flowCode=M"
       "&partner2Code=0&customsCode=C00&motCode=0&includeDesc=true&maxRecords=100000")
FIRST_YEAR = 2023
OUT = DATA / "crude_trade_monthly.csv"
META = DATA / "crude_trade_monthly_meta.json"
ALIASES = {"S19": "TWN"}  # "Other Asia, nes" is Taiwan in the Comtrade convention


def periods(year, today=None):
    today = today or datetime.now(UTC).date()
    last = 12 if year < today.year else today.month
    return [f"{year}{m:02d}" for m in range(1, last + 1)]


single_try = functools.partial(http_get, waits=None)  # main() has its own tries


def fetch(year, key, get=single_try):
    """One year of monthly imports for every reporter -> raw records."""
    url = URL.format(periods=",".join(periods(year)))
    js = json.loads(get(url, timeout=180, headers={"Ocp-Apim-Subscription-Key": key}))
    if js.get("error"):
        raise RuntimeError(js["error"])
    return js.get("data") or []


def parse(records):
    """Raw records -> rows (period, importer, exporter, kg, usd); world totals and unknown partners dropped."""
    rows = []
    for r in records:
        if r.get("partnerCode") in (0, None) or r.get("partner2Code") not in (0, None) or r.get("motCode") not in (0, None):
            continue
        if r.get("customsCode") not in ("C00", None):
            continue
        imp, exp = ALIASES.get(r.get("reporterISO"), r.get("reporterISO")), ALIASES.get(r.get("partnerISO"), r.get("partnerISO"))
        if not imp or not exp or exp in ("W00", "_X") or imp == exp:
            continue
        kg = r.get("netWgt") or (r.get("qty") if r.get("qtyUnitCode") == 8 else None)
        p = str(r["period"])
        rows.append((f"{p[:4]}-{p[4:6]}", imp, exp, float(kg) if kg else None, float(r.get("primaryValue") or 0)))
    return rows


def write(rows, path=OUT):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["period", "importer", "exporter", "kg", "value_usd"])
        for p, i, e, kg, v in sorted(rows):
            w.writerow([p, i, e, "" if kg is None else f"{kg:.0f}", f"{v:.0f}"])


def main():
    key = os.environ.get("COMTRADE_API_KEY")
    if not key:
        print("[comtrade] no COMTRADE_API_KEY, step skipped")
        return
    rows = []
    for year in range(FIRST_YEAR, datetime.now(UTC).year + 1):
        for attempt in range(3):
            try:
                recs = fetch(year, key)
                break
            except Exception as e:
                print(f"[comtrade] {year} attempt {attempt + 1}: {e}")
                time.sleep(10 * (attempt + 1))
        else:
            print("[comtrade] failed, previous file kept")
            sys.exit(1)
        got = parse(recs)
        print(f"[comtrade] {year}: {len(recs)} records, {len(got)} flows, {len({r[1] for r in got})} reporters")
        rows += got
        time.sleep(2)
    if len(rows) < 1000:
        print(f"[comtrade] only {len(rows)} flows, previous file kept")
        sys.exit(1)
    write(rows)
    META.write_text(json.dumps({
        "source": "UN Comtrade, monthly imports, HS 2709 (crude petroleum oils), reported by the importing country",
        "url": "https://comtrade.un.org/",
        "licence": "UN Comtrade terms of use; credit: Source: UN Comtrade",
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "periods": sorted({r[0] for r in rows}),
        "reporters": sorted({r[1] for r in rows}),
    }, indent=1) + "\n", encoding="utf-8")
    print(f"[comtrade] {len(rows)} flows written")


if __name__ == "__main__":
    main()
