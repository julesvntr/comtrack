"""Country-to-country crude oil trade from CEPII BACI (HS 2709), annual, since 2019. No key.

BACI is the CEPII reconciliation of the UN Comtrade declarations: each bilateral flow is reported
twice (by the exporter and by the importer), and BACI merges the two into one value and one quantity,
so the matrix also covers countries that do not report, such as Iran or Venezuela, through their
partners' declarations. Released once a year (January), with data up to two years earlier.

Licence: Etalab Open Licence 2.0 (reuse allowed with attribution). Source: CEPII BACI, Gaulier and
Zignago (2010), https://www.cepii.fr/CEPII/en/bdd_modele/bdd_modele_item.asp?id=37

The HS17 archive (2017 onwards) is streamed to a temporary file, only the rows of product 270900
(crude petroleum oils) from FIRST_YEAR are kept. A run checks the version on the CEPII page first and
does nothing if docs/data already holds it, so the weekly job downloads the archive once a year.

Writes docs/data/crude_trade.csv (year, exporter, importer as ISO3, value in thousand USD, tonnes)
and docs/data/crude_trade_meta.json (version, countries, licence). On failure the files are kept.
"""
import csv
import io
import json
import os
import re
import sys
import tempfile
import urllib.request
import zipfile
from datetime import UTC, datetime

from common import DATA, UA, http_get, retrying

PAGE = "https://www.cepii.fr/CEPII/en/bdd_modele/bdd_modele_item.asp?id=37"
ZIP = "https://www.cepii.fr/DATA_DOWNLOAD/baci/data/BACI_HS17_V{version}.zip"
FALLBACK_VERSION = "202601"
PRODUCT = "270900"
FIRST_YEAR = 2019
OUT = DATA / "crude_trade.csv"
META = DATA / "crude_trade_meta.json"


def latest_version(html):
    """Highest BACI version (YYYYMM) linked from the CEPII page, or None."""
    found = re.findall(r"BACI_HS17_V(\d{6})\.zip", html)
    return max(found) if found else None


def num(s):
    """BACI cells are space-padded and use NA for unknown quantities."""
    s = (s or "").strip()
    if not s or s.upper() == "NA":
        return None
    return float(s)


def read_countries(f):
    """Country metadata file -> {BACI code: (iso3, name)}. Column names vary between releases."""
    out = {}
    for r in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig", errors="replace")):
        r = {k.strip().lower(): (v or "").strip() for k, v in r.items() if k}
        code = r.get("country_code") or r.get("i")
        iso3 = r.get("country_iso3") or r.get("iso_3digit_alpha") or ""
        name = r.get("country_name") or r.get("country_name_full") or r.get("country_name_abbreviation") or ""
        if code:
            out[code] = (iso3 if re.fullmatch(r"[A-Z]{3}", iso3) else f"X{code}", name)
    return out


def read_year(f, product=PRODUCT):
    """One yearly trade file -> rows (year, exporter code, importer code, value, tonnes) for the product."""
    rows = []
    for r in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8", errors="replace")):
        if r["k"].strip().zfill(6) != product:
            continue
        rows.append((int(r["t"]), r["i"].strip(), r["j"].strip(), num(r["v"]), num(r["q"])))
    return rows


def extract(zpath, first_year=FIRST_YEAR):
    """Archive -> (rows with ISO3 codes, {iso3: name})."""
    with zipfile.ZipFile(zpath) as z:
        names = z.namelist()
        cfile = next(n for n in names if re.search(r"country_codes.*\.csv$", n, re.I))
        with z.open(cfile) as f:
            countries = read_countries(f)
        raw = []
        for n in sorted(names):
            m = re.search(r"_Y(\d{4})_V\d+\.csv$", n)
            if m and int(m.group(1)) >= first_year:
                with z.open(n) as f:
                    raw += read_year(f)
                print(f"[baci] {n}: {len(raw)} rows so far")
    rows, used = [], {}
    for t, i, j, v, q in raw:
        (ei, en), (ii, iname) = countries.get(i, (f"X{i}", "")), countries.get(j, (f"X{j}", ""))
        used[ei], used[ii] = en, iname
        rows.append((t, ei, ii, v, q))
    rows.sort(key=lambda r: (r[0], r[1], r[2]))
    return rows, dict(sorted(used.items()))


def write(rows, path=OUT):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["year", "exporter", "importer", "value_kusd", "tonnes"])
        for t, e, i, v, q in rows:
            w.writerow([t, e, i, "" if v is None else f"{v:.3f}", "" if q is None else f"{q:.3f}"])


def download(url, dest):
    req = urllib.request.Request(url, headers=UA)

    def fetch():
        with urllib.request.urlopen(req, timeout=600) as r, open(dest, "wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)

    retrying(fetch, url)


def published_version(held, get=http_get):
    """Version to hold: the latest one on the CEPII page, never older than the one already collected.

    When the page cannot be read, say so on the run's page: a new release would go unseen."""
    known = max(held or "", FALLBACK_VERSION)
    try:
        found = latest_version(get(PAGE).decode("utf-8", "replace"))
        problem = None if found else "no HS17 archive linked from the page"
    except Exception as e:
        found, problem = None, e
    if problem:
        print(f"::warning title=CEPII version not checked::{problem}. A newer BACI release would not be seen, version {known} assumed")
    return max(found or "", known)


def main():
    prev = json.loads(META.read_text(encoding="utf-8")) if META.exists() else {}
    version = published_version(prev.get("version"))
    if prev.get("version") == version and OUT.exists() and not os.environ.get("BACI_FORCE"):
        print(f"[baci] version {version} already collected, nothing to do")
        return
    with tempfile.TemporaryDirectory() as tmp:
        zpath = os.path.join(tmp, "baci.zip")
        try:
            download(ZIP.format(version=version), zpath)
            rows, countries = extract(zpath)
        except Exception as e:
            print(f"[baci] failed: {e}, previous file kept")
            sys.exit(1)
    years = sorted({r[0] for r in rows})
    if len(rows) < 500 or not years:
        print(f"[baci] only {len(rows)} rows, previous file kept")
        sys.exit(1)
    write(rows)
    META.write_text(json.dumps({
        "source": "CEPII BACI, HS17 revision, product 270900 (crude petroleum oils)",
        "url": "https://www.cepii.fr/CEPII/en/bdd_modele/bdd_modele_item.asp?id=37",
        "licence": "Etalab Open Licence 2.0",
        "citation": "Gaulier, G. and Zignago, S. (2010), BACI: International Trade Database at the Product-Level, CEPII Working Paper 2010-23",
        "version": version, "years": years, "units": {"value_kusd": "thousand current USD", "tonnes": "metric tons"},
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "countries": countries,
    }, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"[baci] version {version}: {len(rows)} flows, years {years[0]}-{years[-1]}, {len(countries)} countries")


if __name__ == "__main__":
    main()
