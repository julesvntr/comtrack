"""U.S. crude oil imports by country of origin, monthly, from the EIA (public domain). No key.

The United States is the second largest crude importer, and its own import statistics are better
than the customs quantities in the trade matrices: BACI puts Canada to the United States at 2.8 mb/d
in 2019 where the EIA counts 3.8. analysis/crude_flows.py replaces every flow into the United
States, annual and monthly, with these figures.

Source: one EIA spreadsheet, "U.S. Imports by Country of Origin, Crude Oil, Thousand Barrels per
Day, monthly", every country in columns. Writes docs/data/us_crude_imports.csv (period YYYY-MM,
exporter ISO3, kb/d), from January 2019. On failure the previous file is kept.
"""
import csv
import re
import sys

from common import DATA, http_get
from eia import excel_date

URL = "https://www.eia.gov/dnav/pet/xls/PET_MOVE_IMPCUS_A2_NUS_EPC0_IM0_MBBLPD_M.xls"
FIRST = "2019-01"
OUT = DATA / "us_crude_imports.csv"

# EIA country names -> ISO3. Aggregates (All Countries, OPEC, Persian Gulf...) are left out on purpose.
ISO = {
    "Albania": "ALB", "Algeria": "DZA", "Angola": "AGO", "Argentina": "ARG", "Australia": "AUS", "Azerbaijan": "AZE",
    "Bahamas": "BHS", "Bahrain": "BHR", "Barbados": "BRB", "Belarus": "BLR", "Belize": "BLZ", "Benin": "BEN",
    "Bolivia": "BOL", "Brazil": "BRA", "Brunei": "BRN", "Cameroon": "CMR", "Canada": "CAN", "Chad": "TCD",
    "Chile": "CHL", "China": "CHN", "Colombia": "COL", "Congo (Brazzaville)": "COG", "Congo (Kinshasa)": "COD",
    "Denmark": "DNK", "Ecuador": "ECU", "Egypt": "EGY", "Equatorial Guinea": "GNQ", "Estonia": "EST", "Gabon": "GAB",
    "Georgia, Republic of": "GEO", "Germany": "DEU", "Ghana": "GHA", "Guatemala": "GTM", "Guinea": "GIN", "Guyana": "GUY",
    "India": "IND", "Indonesia": "IDN", "Iran": "IRN", "Iraq": "IRQ", "Italy": "ITA", "Ivory Coast": "CIV",
    "Kazakhstan": "KAZ", "Kuwait": "KWT", "Kyrgyzstan": "KGZ", "Libya": "LBY", "Malaysia": "MYS", "Mauritania": "MRT",
    "Mexico": "MEX", "Netherlands": "NLD", "Netherlands Antilles": "CUW", "New Zealand": "NZL", "Niger": "NER",
    "Nigeria": "NGA", "Norway": "NOR", "Oman": "OMN", "Panama": "PAN", "Papua New Guinea": "PNG", "Peru": "PER",
    "Puerto Rico": "PRI", "Qatar": "QAT", "Russia": "RUS", "Saudi Arabia": "SAU", "Senegal": "SEN", "Singapore": "SGP",
    "South Africa": "ZAF", "South Sudan": "SSD", "Spain": "ESP", "Sudan": "SDN", "Sweden": "SWE", "Syria": "SYR",
    "Thailand": "THA", "Trinidad and Tobago": "TTO", "Tunisia": "TUN", "Turkey": "TUR", "Turkiye": "TUR",
    "United Arab Emirates": "ARE", "United Kingdom": "GBR", "Venezuela": "VEN", "Vietnam": "VNM",
    "Virgin Islands (U.S.)": "VIR", "Yemen": "YEM", "Cyprus": "CYP", "France": "FRA", "Greece": "GRC", "Japan": "JPN",
    "Korea, South": "KOR", "South Korea": "KOR", "Lithuania": "LTU", "Malta": "MLT", "Mongolia": "MNG", "Philippines": "PHL",
    "Poland": "POL", "Portugal": "PRT", "Romania": "ROU", "Taiwan": "TWN", "Uruguay": "URY", "Belgium": "BEL",
    "Finland": "FIN", "Latvia": "LVA", "Morocco": "MAR", "Israel": "ISR", "Jamaica": "JAM", "Cuba": "CUB",
    "Dominican Republic": "DOM", "Aruba": "ABW", "Costa Rica": "CRI", "El Salvador": "SLV", "Honduras": "HND",
    "Nicaragua": "NIC", "Suriname": "SUR", "Ukraine": "UKR", "Bahama Islands": "BHS", "Georgia": "GEO", "Ivory Coast (Cote d'Ivore)": "CIV", "Virgin Islands": "VIR", "Turkmenistan": "TKM", "Uzbekistan": "UZB",
}
HEADER = re.compile(r"Imports from (.+?) of Crude Oil", re.I)


def parse_sheets(sheets):
    """Sheets as lists of rows -> ({(period, iso3): kb/d}, [unknown names]).

    In each 'Data' sheet, the row holding the series names gives the country of each column; any row
    whose first cell is an Excel date is a month."""
    out, unknown = {}, set()
    for rows in sheets:
        cols = {}
        for r in rows[:4]:
            for k, cell in enumerate(r):
                m = HEADER.search(str(cell))
                if m:
                    name = m.group(1).strip()
                    if name in ISO:
                        cols[k] = ISO[name]
                    elif not re.search(r"countries|opec|persian gulf|total", name, re.I):
                        unknown.add(name)
        for r in rows:
            if not r or not isinstance(r[0], (int, float)) or r[0] < 1000:
                continue
            period = excel_date(r[0])[:7]
            if period < FIRST:
                continue
            for k, iso in cols.items():
                v = r[k] if k < len(r) else ""
                if isinstance(v, (int, float)) and v > 0:
                    out[(period, iso)] = out.get((period, iso), 0.0) + float(v)
    return out, sorted(unknown)


def read_xls(payload):
    import xlrd  # imported here so the parser can be tested without the dependency

    book = xlrd.open_workbook(file_contents=payload)
    return [[s.row_values(i) for i in range(s.nrows)] for s in book.sheets() if s.name.lower().startswith("data")]


def write(data, path=OUT):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["period", "exporter", "kbd"])
        for (p, iso), v in sorted(data.items()):
            w.writerow([p, iso, f"{v:.1f}"])


def main():
    try:
        data, unknown = parse_sheets(read_xls(http_get(URL, timeout=120)))
    except Exception as e:
        print(f"[eia_imports] failed: {e}, previous file kept")
        sys.exit(1)
    if unknown:
        print(f"[eia_imports] names without an ISO code (left out): {unknown}")
    if len(data) < 500:
        print(f"[eia_imports] only {len(data)} values, previous file kept")
        sys.exit(1)
    write(data)
    periods = sorted({p for p, _ in data})
    print(f"[eia_imports] {len(data)} values, {periods[0]} to {periods[-1]}, {len({i for _, i in data})} origins")


if __name__ == "__main__":
    main()
