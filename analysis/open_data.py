"""Open data catalogue: stable, documented CSV and JSON files under docs/data/v1/.

The site's working files in docs/data/ change shape whenever a page needs it. This script copies
what may be republished into a frozen layout that anyone can script against:

  docs/data/v1/<dataset>.csv     one header row, ISO dates, '.' decimals, empty cell = no value
  docs/data/v1/<dataset>.json    {"dataset", "version", "title", "last_observation", "credit",
                                  "terms", "fields", "data": [records]}
  docs/data/v1/datapackage.json  catalogue in the Frictionless Data Package format: every field
                                 with its type, unit and meaning, sources, terms, coverage

Licences decide what goes in. Each dataset lists the sources whose values it contains; their
redistribution terms come from docs/data/sources.json, the single register shared with the
methodology pages. A dataset that contains a link_only source (quoted commercial estimates, cited parameters)
is never written: the catalogue lists it under "not_published" with the reason and a link to the
source. A model output names the sources it only used as inputs separately, because it does not
republish them. The strictest source of a dataset sets its terms (open, attribution,
non_commercial). Comtrack's own derived values are offered under CC BY 4.0 within those terms.

Version policy: v1 never loses a column or changes a meaning or a unit. Columns may be added at
the end and rows are revised when a source revises its history (PortWatch, EIA). A breaking change
would go to v2, with v1 kept alongside. Point-in-time copies: every weekly collection is
published as a GitHub release (tag data-YYYY-MM-DD) holding a zip of docs/data/v1/.

Reads docs/data/ only, writes docs/data/v1/. Standard library only.
"""
import csv
import json
import shutil
from datetime import UTC, datetime

from series import DATA

OUT = DATA / "v1"
VERSION = "1.3.0"  # minor: datasets or columns added; v2 only for a breaking change
SITE = "https://julesvntr.github.io/comtrack/data/v1/"
REPO = "https://github.com/julesvntr/comtrack"
RANK = {"open": 0, "attribution": 1, "non_commercial": 2, "link_only": 3}
OWN_LICENCE = {"name": "CC-BY-4.0", "title": "Creative Commons Attribution 4.0 (comtrack's own derived values)",
               "path": "https://creativecommons.org/licenses/by/4.0/"}
OWN_CREDIT = "comtrack (Jules Ventre), github.com/julesvntr/comtrack"
TERMS_TEXT = {
    "open": "Free reuse, including commercial, with the credit line.",
    "attribution": "Reuse allowed with the credit line.",
    "non_commercial": "Non-commercial reuse only, with the credit line. Commercial use needs the consent of the source named in the credit.",
}


def F(name, type_, description, unit=None):
    f = {"name": name, "type": type_, "description": description}
    if unit:
        f["unit"] = unit
    return f


CP = F("chokepoint", "string", "Chokepoint id, see chokepoints.csv")


# --- readers: one per dataset, each returns a list of dicts keyed by the field names ----------


def read_csv(name):
    with open(DATA / name, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def read_json(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def num(x):
    """'' or None -> None, otherwise int if whole, else float."""
    if x is None or x == "":
        return None
    v = float(x)
    return int(v) if v.is_integer() and "." not in str(x) else v


def rows_chokepoints():
    weights = read_json("stress_config.json")["weights_mbd"]
    out = []
    for c in read_json("chokepoints.json")["chokepoints"]:
        (s, w), (n, e) = c["bbox"]
        out.append({"chokepoint": c["id"], "name": c["name"], "portwatch_id": c["portwatch_id"],
                    "lat": c["center"][0], "lon": c["center"][1], "box_south": s, "box_west": w,
                    "box_north": n, "box_east": e, "oil_mbd_2023": weights.get(c["id"]),
                    "why": c["why"], "why_source": c.get("source")})
    return out


def rows_transits():
    return [{"date": r["date"], "chokepoint": r["chokepoint"], "tankers": num(r["n_tanker"]),
             "tanker_capacity_t": num(r["capacity_tanker"]), "all_vessels": num(r["n_total"])}
            for r in read_csv("portwatch.csv")]


def rows_prices_daily():
    return [{"date": r["date"], "brent": num(r["brent"]), "wti": num(r["wti"])} for r in read_csv("prices_daily.csv")]


EIA_WEEKLY = ["brent", "wti", "us_crude_stocks", "us_spr", "us_production", "us_imports", "us_exports"]


def rows_fundamentals():
    by_week = {}
    for s in read_json("eia.json")["series"]:
        if s["id"] in EIA_WEEKLY:
            for d, v in s.get("points", []):
                by_week.setdefault(d, {})[s["id"]] = v
    return [{"week_ending": w, **{k: by_week[w].get(k) for k in EIA_WEEKLY}} for w in sorted(by_week)]


STRESS_CP = ["hormuz", "malacca", "bab_el_mandeb", "suez", "bosporus", "panama"]


def rows_stress():
    return [{"week_start": r["w"], "csi": r["csi"], **{f"stress_{c}": r.get(c) for c in STRESS_CP},
             "cape_traffic_vs_normal_pct": r.get("cape")} for r in read_json("stress_index.json")["series"]]


def rows_dollar():
    s = next(x for x in read_json("usd_broad.json")["series"] if x["id"] == "usd_broad")
    return [{"week_ending": d, "usd_broad": v} for d, v in s["points"]]


def rows_premium():
    return [{"week_ending": r["w"], "brent": r["brent"], "fair_value": r["fair"], "band_low": r["lo"],
             "band_high": r["hi"], "premium_usd": r["prem_usd"], "premium_pct": r["prem_pct"],
             "calibration_week": r["calib"]} for r in read_json("risk_premium.json")["series"]]


INCIDENT_COLS = ["attack", "seizure", "coercion", "disruption", "military", "protest", "sanctions"]


def rows_incidents():
    return [{"week_start": r["week"], "chokepoint": r["chokepoint"], "days": num(r["days"]),
             "articles": num(r["articles"]), "incidents": num(r["incidents"]),
             **{k: num(r[k]) for k in INCIDENT_COLS}} for r in read_csv("gdelt_daily_history.csv")]


def rows_radar():
    return [{"date": r["date"], "time_utc": r["time_utc"], "chokepoint": r["chokepoint"], "scene": r["scene"],
             "orbit": r["orbit"], "sea_km2": num(r["sea_km2"]), "vessels": num(r["vessels"]),
             "large_vessels": num(r["large_vessels"]), "fixed_objects": num(r["fixed_objects"])}
            for r in read_csv("sar_history.csv")]


def rows_gfw():
    out = []
    gfw = read_json("gfw_sar.json")
    for cp, area in gfw["areas"].items():
        for m in area["months"]:
            out.append({"month": m["month"], "chokepoint": cp, "detections_with_ais": m["matched"],
                        "detections_without_ais": m["unmatched"], "share_without_ais": m["dark_share"],
                        "month_complete": m["month"] < gfw["generated_at"][:7]})
    return sorted(out, key=lambda r: (r["month"], r["chokepoint"]))


def rows_ais():
    """One snapshot per day and chokepoint: if several runs happened the same day, the last one wins."""
    last = {}
    for r in read_csv("history.csv"):
        last[(r["date"], r["chokepoint"])] = r
    return [{"date": r["date"], "chokepoint": r["chokepoint"], "tankers": num(r["tankers"]),
             "other_ships": num(r["other_ships"]), "unknown_type": num(r["unknown_type"]),
             "listen_seconds": num(r["listen_seconds"])} for r in last.values()]


def refined_series():
    return read_json("refined_series.json")


def rows_product_prices():
    ids = [x["id"] for x in refined_series()["daily"] if x["id"] not in ("brent", "wti")]
    rows = [{"date": r["date"], **{k: num(r.get(k)) for k in ids}} for r in read_csv("refined_daily.csv")]
    return [r for r in rows if any(r[k] is not None for k in ids)]


def rows_product_weekly():
    ids = [x["id"] for x in refined_series()["weekly"]]
    return [{"week_ending": r["date"], **{k: num(r.get(k)) for k in ids}} for r in read_csv("refined_weekly.csv")]


CRACK_IDS = ["c321_usgc", "c321_nyh", "diesel_nyh", "jet_usgc", "gasoline_nyh", "regrade_usgc"]


def rows_cracks():
    return [{"week_ending": r["w"], "days": r["days"], **{k: r.get(k) for k in CRACK_IDS}} for r in read_json("refined.json")["weekly"]]


def rows_crude_trade():
    return [{"year": num(r["year"]), "exporter": r["exporter"], "importer": r["importer"],
             "value_kusd": num(r["value_kusd"]), "tonnes": num(r["tonnes"])} for r in read_csv("crude_trade.csv")]


def rows_crude_imports_monthly():
    return [{"month": r["period"], "importer": r["importer"], "exporter": r["exporter"], "kg": num(r["kg"]),
             "value_usd": num(r["value_usd"])} for r in read_csv("crude_trade_monthly.csv")]


FLOW_CP = ["hormuz", "malacca", "bab_el_mandeb", "suez", "bosporus", "panama", "cape_good_hope"]


def rows_crude_flows():
    f = read_json("crude_flows.json")
    out = []
    for y in f["years"]:
        cp, t = f["chokepoints"].get(str(y), {}), f["totals"].get(str(y), {})
        out.append({"year": y, **{f"{c}_kbd": cp.get(c) for c in FLOW_CP}, "seaborne_kbd": t.get("seaborne_kbd"),
                    "pipeline_kbd": t.get("pipeline_kbd"), "traded_kbd": t.get("traded_kbd")})
    return out


# --- catalogue ---------------------------------------------------------------------------------


def product_fields(kind):
    try:
        series = refined_series()[kind]
    except OSError:
        return []
    sid = "PET.{}.D" if kind == "daily" else "PET.{}.W"
    return [F(x["id"], "number", f"{x['label']} (EIA {sid.format(x['sid'])})", x["unit"].replace("/", " per "))
            for x in series if x["id"] not in ("brent", "wti")]


CRACK_TEXT = {
    "c321_usgc": "3-2-1 crack, US Gulf Coast: (2 x gasoline + 1 x ULSD) / 3 minus WTI",
    "c321_nyh": "3-2-1 crack, New York Harbor: (2 x gasoline + 1 x ULSD) / 3 minus Brent",
    "diesel_nyh": "Diesel crack: New York Harbor ULSD minus Brent",
    "jet_usgc": "Jet fuel crack: US Gulf Coast jet minus Brent",
    "gasoline_nyh": "Gasoline crack: New York Harbor conventional gasoline minus Brent",
    "regrade_usgc": "Regrade: US Gulf Coast jet minus ULSD",
}

DATASETS = [
    {"name": "chokepoints", "title": "Chokepoints: ids, boxes and oil volumes",
     "description": "Reference table of the seven chokepoints: the id used in every other file, the IMF PortWatch id, the box used for AIS and radar counts, and the oil that crossed each in 2023 (weights of the stress index).",
     "frequency": "reference, edited by hand", "date_field": None, "key": ["chokepoint"],
     "sources": ["eia"], "inputs": [], "read": rows_chokepoints,
     "fields": [CP, F("name", "string", "Name"), F("portwatch_id", "string", "Chokepoint id in IMF PortWatch Daily Chokepoints Data"),
                F("lat", "number", "Centre latitude", "degrees"), F("lon", "number", "Centre longitude", "degrees"),
                F("box_south", "number", "Box, southern edge", "degrees"), F("box_west", "number", "Box, western edge", "degrees"),
                F("box_north", "number", "Box, northern edge", "degrees"), F("box_east", "number", "Box, eastern edge", "degrees"),
                F("oil_mbd_2023", "number", "Crude and petroleum products through the chokepoint in 2023 (EIA, World Oil Transit Chokepoints); empty for the Cape of Good Hope, a bypass route", "million barrels per day"),
                F("why", "string", "Why it matters, one sentence"), F("why_source", "string", "Source of that sentence")]},
    {"name": "chokepoint_transits_daily", "title": "Daily tanker transits through seven chokepoints",
     "description": "Ships crossing each chokepoint per day, as counted by IMF PortWatch from satellite and terrestrial AIS. AIS counts what transmits: during the 2026 Hormuz closure most tankers crossed with transponders off, so read Hormuz as visible traffic, not barrels.",
     "frequency": "daily, collected weekly, full history re-read every run (PortWatch revises)", "date_field": "date",
     "key": ["date", "chokepoint"], "sources": ["portwatch"], "inputs": [], "read": rows_transits,
     "fields": [F("date", "date", "Day (UTC)"), CP, F("tankers", "integer", "Tanker transits", "ships per day"),
                F("tanker_capacity_t", "number", "Estimated deadweight capacity of those tankers (PortWatch capacity_tanker)", "metric tons"),
                F("all_vessels", "integer", "Transits of all vessel types", "ships per day")]},
    {"name": "oil_prices_daily", "title": "Daily Brent and WTI spot prices",
     "description": "Daily spot closes: Brent (Europe, FOB) and WTI (Cushing, Oklahoma), as published by the EIA. Holidays are empty cells.",
     "frequency": "daily, collected weekly", "date_field": "date", "key": ["date"],
     "sources": ["eia"], "inputs": [], "read": rows_prices_daily,
     "fields": [F("date", "date", "Trading day"), F("brent", "number", "Brent spot price, FOB (EIA RBRTE)", "USD per barrel"),
                F("wti", "number", "WTI spot price, Cushing (EIA RWTC)", "USD per barrel")]},
    {"name": "us_dollar_index_weekly", "title": "Broad US dollar index, weekly (Federal Reserve Board H.10)",
     "description": "Nominal broad dollar index of the Federal Reserve Board (H.10, series JRXWTFB_N.B), weekly mean of daily values, weeks ending Friday. A control of the risk premium model.",
     "frequency": "weekly, weeks ending Friday", "date_field": "week_ending", "key": ["week_ending"],
     "sources": ["fed_h10"], "inputs": [], "read": rows_dollar,
     "fields": [F("week_ending", "date", "Friday closing the week"),
                F("usd_broad", "number", "Nominal broad US dollar index, weekly mean of daily values", "index, January 2006 = 100")]},
    {"name": "oil_fundamentals_weekly", "title": "Weekly US oil fundamentals and spot prices (EIA)",
     "description": "EIA weekly series used by the models: Brent and WTI weekly average spot prices, US commercial crude stocks, Strategic Petroleum Reserve, crude production, imports and exports.",
     "frequency": "weekly, weeks ending Friday", "date_field": "week_ending", "key": ["week_ending"],
     "sources": ["eia"], "inputs": [], "read": rows_fundamentals,
     "fields": [F("week_ending", "date", "Last day of the EIA week (Friday)"),
                F("brent", "number", "Brent spot price, weekly average (EIA RBRTE)", "USD per barrel"),
                F("wti", "number", "WTI spot price, weekly average (EIA RWTC)", "USD per barrel"),
                F("us_crude_stocks", "number", "US commercial crude stocks, excluding SPR (EIA WCESTUS1)", "thousand barrels"),
                F("us_spr", "number", "US Strategic Petroleum Reserve (EIA WCSSTUS1)", "thousand barrels"),
                F("us_production", "number", "US crude production (EIA WCRFPUS2)", "thousand barrels per day"),
                F("us_imports", "number", "US crude imports (EIA WCRIMUS2)", "thousand barrels per day"),
                F("us_exports", "number", "US crude exports (EIA WCREXUS2)", "thousand barrels per day")]},
    {"name": "chokepoint_stress_index_weekly", "title": "Chokepoint Stress Index, weekly",
     "description": "One number from 0 to 100 for how strained seaborne oil supply is, and the score of each chokepoint: two thirds tanker flow gap against a calm baseline, one third severity-weighted incidents, weighted by the oil each chokepoint carries. Built with expanding windows only, so each week shows what the index said at the time. Method: stress.html.",
     "frequency": "weekly, weeks starting Monday", "date_field": "week_start", "key": ["week_start"],
     "sources": ["portwatch", "gdelt"], "inputs": ["eia"], "read": rows_stress,
     "fields": [F("week_start", "date", "Monday of the week"), F("csi", "number", "Chokepoint Stress Index", "points, 0 to 100")]
     + [F(f"stress_{c}", "number", f"Stress score of {c}", "points, 0 to 100") for c in STRESS_CP]
     + [F("cape_traffic_vs_normal_pct", "number", "Cape of Good Hope tanker transits against their calm baseline (diversion gauge, not part of the index)", "percent")]},
    {"name": "risk_premium_weekly", "title": "Brent geopolitical risk premium, weekly",
     "description": "Brent against a fair value fitted on fundamentals (US stocks, SPR, US production, broad dollar) over calm weeks only; the premium is the gap. The band is +/-1.96 standard deviations of calibration residuals. Method: premium.html.",
     "frequency": "weekly, weeks ending Friday", "date_field": "week_ending", "key": ["week_ending"],
     "sources": ["eia"], "inputs": ["fed_h10"], "read": rows_premium,
     "fields": [F("week_ending", "date", "Last day of the EIA week (Friday)"),
                F("brent", "number", "Brent spot price, weekly average (EIA)", "USD per barrel"),
                F("fair_value", "number", "Fundamentals fair value of Brent (model)", "USD per barrel"),
                F("band_low", "number", "Lower edge of the normal-noise band", "USD per barrel"),
                F("band_high", "number", "Upper edge of the normal-noise band", "USD per barrel"),
                F("premium_usd", "number", "Brent minus fair value", "USD per barrel"),
                F("premium_pct", "number", "Premium in log points", "percent"),
                F("calibration_week", "boolean", "True if the week was used to fit the model (calm week)")]},
    {"name": "chokepoint_incidents_weekly", "title": "Maritime incidents near chokepoints, weekly (GDELT)",
     "description": "News events geolocated within a radius of each chokepoint and filtered on maritime words, from the GDELT 1.0 daily event files, by category. Counts of articles and events only; no article text.",
     "frequency": "weekly, weeks starting Monday", "date_field": "week_start", "key": ["week_start", "chokepoint"],
     "sources": ["gdelt"], "inputs": [], "read": rows_incidents,
     "fields": [F("week_start", "date", "Monday of the week"), CP, F("days", "integer", "Days of GDELT files available in the week", "days"),
                F("articles", "integer", "Articles matched", "count"), F("incidents", "integer", "Distinct events matched", "count")]
     + [F(k, "integer", f"Events classified as {k}", "count") for k in INCIDENT_COLS]},
    {"name": "radar_ship_counts", "title": "Ships seen by satellite radar at Hormuz and Bab el-Mandeb",
     "description": "Ships detected by comtrack's own detector on each Copernicus Sentinel-1 radar pass over the chokepoint box. Radar sees ships whether or not they transmit AIS. Counts per pass only, no detection position. Method: radar.html.",
     "frequency": "per satellite pass, a few per week", "date_field": "date", "key": ["scene", "chokepoint"],
     "sources": ["sentinel1"], "inputs": [], "read": rows_radar,
     "fields": [F("date", "date", "Acquisition day (UTC)"), F("time_utc", "string", "Acquisition time, HH:MM UTC"), CP,
                F("scene", "string", "Sentinel-1 scene id"), F("orbit", "string", "ascending or descending"),
                F("sea_km2", "number", "Sea area of the box covered by the scene", "km2"),
                F("vessels", "integer", "Vessels detected", "count"), F("large_vessels", "integer", "Vessels longer than about 200 m", "count"),
                F("fixed_objects", "integer", "Fixed objects (platforms, anchored structures) removed from the count", "count")]},
    {"name": "radar_detections_without_ais_monthly", "title": "Radar detections with and without AIS, monthly (Global Fishing Watch)",
     "description": "Monthly totals of vessels detected on Sentinel-1 radar by Global Fishing Watch in each box, split by whether a matching AIS signal was found. A high share without AIS means dark traffic. The last month is partial while it is running: see month_complete.",
     "frequency": "monthly", "date_field": "month", "key": ["month", "chokepoint"],
     "sources": ["gfw"], "inputs": [], "read": rows_gfw,
     "fields": [F("month", "string", "Month, YYYY-MM"), CP, F("detections_with_ais", "integer", "Detections matched to an AIS signal", "count"),
                F("detections_without_ais", "integer", "Detections with no AIS match", "count"),
                F("share_without_ais", "number", "detections_without_ais / all detections", "fraction"),
                F("month_complete", "boolean", "False if the month was still running when the data were collected")]},
    {"name": "refined_product_prices_daily", "title": "Daily US refined product spot prices (EIA)",
     "description": "Daily spot prices of gasoline, diesel, heating oil, jet fuel and propane at the main US hubs (New York Harbor, US Gulf Coast, Los Angeles, Mont Belvieu), as published by the EIA. Holidays and retired series are empty cells.",
     "frequency": "daily, collected weekly", "date_field": "date", "key": ["date"],
     "sources": ["eia"], "inputs": [], "read": rows_product_prices,
     "fields": [F("date", "date", "Trading day")] + product_fields("daily")},
    {"name": "refined_products_weekly", "title": "Weekly US refined product stocks, demand and refinery runs (EIA)",
     "description": "Weekly Petroleum Status Report series: US gasoline, distillate and jet stocks, product supplied (implied demand), distillate exports, refinery utilization and crude runs.",
     "frequency": "weekly, weeks ending Friday", "date_field": "week_ending", "key": ["week_ending"],
     "sources": ["eia"], "inputs": [], "read": rows_product_weekly,
     "fields": [F("week_ending", "date", "Last day of the EIA week (Friday)")] + product_fields("weekly")},
    {"name": "crack_spreads_weekly", "title": "Refining margins: crack spreads, weekly",
     "description": "Weekly averages of daily crack spreads computed from EIA spot prices (products converted at 42 gallons per barrel). The last week can be partial: see days. Method: refined.html.",
     "frequency": "weekly, weeks ending Friday", "date_field": "week_ending", "key": ["week_ending"],
     "sources": ["eia"], "inputs": [], "read": rows_cracks,
     "fields": [F("week_ending", "date", "Friday of the week"), F("days", "integer", "Trading days averaged", "days")]
     + [F(k, "number", CRACK_TEXT[k], "USD per barrel") for k in CRACK_IDS]},
    {"name": "crude_trade_annual", "title": "Crude oil trade between countries, annual (CEPII BACI)",
     "description": "Bilateral trade in crude petroleum oils (HS 2709) from CEPII BACI, which reconciles exporter and importer declarations of UN Comtrade. Rows republished unchanged from 2019. Countries are ISO 3166 alpha-3 codes.",
     "frequency": "annual, about 18 months behind", "date_field": "year", "key": ["year", "exporter", "importer"],
     "sources": ["cepii_baci"], "inputs": [], "read": rows_crude_trade,
     "fields": [F("year", "integer", "Year"), F("exporter", "string", "Exporting country, ISO alpha-3"),
                F("importer", "string", "Importing country, ISO alpha-3"),
                F("value_kusd", "number", "Trade value, FOB", "thousand current USD"),
                F("tonnes", "number", "Quantity; empty where BACI has none", "metric tons")]},
    {"name": "crude_imports_monthly", "title": "Monthly crude oil imports by origin (UN Comtrade)",
     "description": "Crude petroleum oils (HS 2709) imported each month, by importing and partner country, as reported by importers to UN Comtrade since 2023. Coverage varies by month: not every country reports, nor on time. Fewer than 100,000 original records, republished under UN Comtrade's small-data terms; a reuser redistributing them in bulk is bound by those terms.",
     "frequency": "monthly, reporters publish with a lag of 2 to 6 months", "date_field": "month", "key": ["month", "importer", "exporter"],
     "sources": ["un_comtrade"], "inputs": [], "read": rows_crude_imports_monthly,
     "fields": [F("month", "string", "Month, YYYY-MM"), F("importer", "string", "Reporting (importing) country, ISO alpha-3"),
                F("exporter", "string", "Partner (origin) country, ISO alpha-3"),
                F("kg", "number", "Net weight", "kilograms"), F("value_usd", "number", "Import value, CIF", "current USD")]},
    {"name": "crude_flows_by_chokepoint_annual", "title": "Crude oil through each chokepoint, annual (model)",
     "description": "Comtrack's routing of the BACI trade matrix over sea lanes and pipelines: crude crossing each chokepoint per year, plus seaborne, pipeline and total traded volumes. Tonnes converted at 7.33 barrels per tonne (Energy Institute average); the share of Suez-bound crude that keeps the Red Sea route is scaled on PortWatch tanker transits at Bab el-Mandeb. Checked against EIA 2023 chokepoint volumes on flows.html. A model estimate, not a measurement.",
     "frequency": "annual", "date_field": "year", "key": ["year"],
     "sources": ["cepii_baci", "portwatch"], "inputs": ["marnet"], "read": rows_crude_flows,
     "fields": [F("year", "integer", "Year")]
     + [F(f"{c}_kbd", "number", f"Crude through {c} (model)", "thousand barrels per day") for c in FLOW_CP]
     + [F("seaborne_kbd", "number", "Crude traded by sea", "thousand barrels per day"),
        F("pipeline_kbd", "number", "Crude traded by pipeline", "thousand barrels per day"),
        F("traded_kbd", "number", "All crude traded between countries", "thousand barrels per day")]},
    {"name": "ais_sample_counts", "title": "Terrestrial AIS sample counts (Open Waters)",
     "description": "Ships heard in each chokepoint box during a 15-minute listen to the free terrestrial AIS stream at each weekly run (the last run of the day if there were several). A sample, not a census: terrestrial receivers are blind at Hormuz, Bab el-Mandeb and Suez.",
     "frequency": "one snapshot per weekly run", "date_field": "date", "key": ["date", "chokepoint"],
     "sources": ["openwaters_ais"], "inputs": [], "read": rows_ais,
     "fields": [F("date", "date", "Day of the snapshot (UTC)"), CP, F("tankers", "integer", "Tankers heard", "count"),
                F("other_ships", "integer", "Other ships heard", "count"), F("unknown_type", "integer", "Ships with no type reported", "count"),
                F("listen_seconds", "integer", "Length of the listen", "seconds")]},
]

ORDER = ["chokepoints", "chokepoint_transits_daily", "crude_flows_by_chokepoint_annual", "crude_trade_annual",
         "crude_imports_monthly", "oil_prices_daily", "oil_fundamentals_weekly", "us_dollar_index_weekly", "refined_product_prices_daily",
         "refined_products_weekly", "crack_spreads_weekly", "chokepoint_stress_index_weekly", "risk_premium_weekly",
         "chokepoint_incidents_weekly", "radar_ship_counts", "radar_detections_without_ais_monthly", "ais_sample_counts"]
DATASETS.sort(key=lambda d: ORDER.index(d["name"]))  # catalogue order: flows, prices, models, monitoring

NOT_PUBLISHED = [
    {"name": "published_traffic_estimates", "file": "dark_estimates.csv", "sources": ["published_estimates"],
     "reason": "Headline figures quoted from Kpler, Vortexa, IEA, EIA, Windward and S&P Global articles. They belong to their publishers: the dark tankers page cites each one with a link to the article, but they are not offered as a dataset.",
     "link": "https://julesvntr.github.io/comtrack/dark.html"},
    {"name": "ship_positions", "file": None, "sources": ["openwaters_ais", "gfw"],
     "reason": "Never stored. AIS and radar positions and vessel identities stay in memory during a run; only counts per chokepoint are written (AISHub and GFW terms).",
     "link": "https://github.com/julesvntr/comtrack/blob/main/ARCHITECTURE.md#data-conventions"},
]


def load_sources():
    return read_json("sources.json")["sources"]


def terms_of(ds, sources):
    """Strictest redistribution level among the sources whose values the dataset contains."""
    levels = [sources[s]["redistribution"] for s in ds["sources"]]
    return max(levels, key=RANK.__getitem__)


def check_rows(ds, rows):
    names = [f["name"] for f in ds["fields"]]
    for r in rows:
        if list(r) != names:
            raise ValueError(f"{ds['name']}: columns {list(r)} differ from the schema {names}")


def cell(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    return v if isinstance(v, str) else f"{v:g}" if isinstance(v, float) else str(v)


def dump_records(doc):
    """JSON with one record per line, so that a weekly update shows as a few changed lines in git."""
    head = json.dumps({k: v for k, v in doc.items() if k != "data"}, ensure_ascii=False, indent=1)
    body = ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in doc["data"])
    return head[:-2] + ',\n "data": [\n' + body + "\n ]\n}\n"


def coverage(ds, rows):
    f = ds["date_field"]
    dates = sorted(str(r[f]) for r in rows if f and r.get(f) is not None)
    return (dates[0], dates[-1]) if dates else (None, None)


def credit(ds, sources):
    lines = [sources[s]["attribution"] for s in ds["sources"]]
    return "; ".join(lines + [f"Compiled by {OWN_CREDIT}"])


def write_dataset(ds, rows, sources, out):
    level = terms_of(ds, sources)
    first, last = coverage(ds, rows)
    with open(out / f"{ds['name']}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow([x["name"] for x in ds["fields"]])
        w.writerows([[cell(v) for v in r.values()] for r in rows])
    doc = {"dataset": ds["name"], "version": VERSION, "title": ds["title"], "first_observation": first,
           "last_observation": last, "credit": credit(ds, sources), "terms": TERMS_TEXT[level],
           "catalogue": SITE + "datapackage.json", "fields": ds["fields"], "data": rows}
    (out / f"{ds['name']}.json").write_text(dump_records(doc), encoding="utf-8")
    licences = [{"title": f"{sources[s]['licence']} ({sources[s]['name']})", "path": sources[s]["licence_url"]} for s in ds["sources"]]
    return {
        "name": ds["name"], "title": ds["title"], "description": ds["description"],
        "path": f"{ds['name']}.csv", "format": "csv", "mediatype": "text/csv", "encoding": "utf-8",
        "json": f"{ds['name']}.json",
        "url_csv": SITE + f"{ds['name']}.csv", "url_json": SITE + f"{ds['name']}.json",
        "frequency": ds["frequency"], "rows": len(rows), "first_observation": first, "last_observation": last,
        "bytes_csv": (out / f"{ds['name']}.csv").stat().st_size,
        "redistribution": level, "terms": TERMS_TEXT[level], "credit": credit(ds, sources),
        "sources": [{"id": s, "title": sources[s]["name"], "path": sources[s]["url"]} for s in ds["sources"]],
        "model_inputs": ds["inputs"],
        "licenses": licences + [OWN_LICENCE],
        "schema": {"fields": ds["fields"], "primaryKey": ds["key"], "missingValues": [""]},
    }


def build(out=OUT, sources=None):
    sources = sources or load_sources()
    tmp = out.with_name(out.name + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    resources, skipped = [], []
    for ds in DATASETS:
        if terms_of(ds, sources) == "link_only":
            raise ValueError(f"{ds['name']} contains a link_only source: move it to NOT_PUBLISHED")
        try:
            rows = ds["read"]()
        except (OSError, KeyError, ValueError) as e:  # a missing input file must not empty the catalogue
            print(f"[open_data] {ds['name']} skipped: {e}")
            skipped.append(ds["name"])
            continue
        check_rows(ds, rows)
        resources.append(write_dataset(ds, rows, sources, tmp))
    for ds in skipped:  # keep last week's file rather than drop a dataset
        for ext in ("csv", "json"):
            if (out / f"{ds}.{ext}").exists():
                shutil.copy2(out / f"{ds}.{ext}", tmp / f"{ds}.{ext}")
    package = {
        "profile": "data-package", "name": "comtrack-oil-chokepoints", "version": VERSION,
        "title": "Comtrack open data: seaborne oil chokepoints, prices and risk",
        "description": "Free, weekly-updated datasets behind julesvntr.github.io/comtrack: tanker transits through seven oil chokepoints, oil prices and US fundamentals, a chokepoint stress index, a Brent risk premium, incidents, satellite radar counts. Aggregates only: no vessel position or identity.",
        "homepage": "https://julesvntr.github.io/comtrack/data.html", "repository": REPO,
        "created": datetime.now(UTC).isoformat(timespec="seconds"),
        "contributors": [{"title": "Jules Ventre", "role": "author", "path": "https://github.com/julesvntr"}],
        "version_policy": "v1 never removes or renames a column and never changes a unit or a meaning. New columns may be appended. Rows are revised when a source revises its history. A breaking change goes to /data/v2/ with v1 kept alongside.",
        "snapshots": f"{REPO}/releases (one release per weekly collection, tag data-YYYY-MM-DD, zip of this folder)",
        "licenses": [OWN_LICENCE],
        "terms_levels": TERMS_TEXT,
        "resources": resources,
        "not_published": [{**n, "sources": [{"id": s, "title": sources[s]["name"], "redistribution": sources[s]["redistribution"]} for s in n["sources"]]}
                          for n in NOT_PUBLISHED],
    }
    (tmp / "datapackage.json").write_text(json.dumps(package, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    shutil.rmtree(out, ignore_errors=True)
    tmp.rename(out)
    return package


def main():
    p = build()
    for r in p["resources"]:
        print(f"[open_data] {r['name']}: {r['rows']} rows, {r['first_observation']} to {r['last_observation']}, {r['redistribution']}")


if __name__ == "__main__":
    main()
