# Comtrack

Map of oil tanker flows through the strategic oil chokepoints (Hormuz, Bab el-Mandeb, Suez, Malacca, Bosporus, Panama, Cape of Good Hope) alongside oil market fundamentals, updated automatically every week. First module of a multi-commodity tool.

Site: https://julesvntr.github.io/comtrack/

## How it works
A GitHub Actions job runs every Monday, launches four independent collectors (one failing does not stop the others) and commits the results to `docs/data/`.
- **Chokepoint transits (main source)**: daily tanker counts from IMF PortWatch, since 2019, in `docs/data/portwatch.csv`. They cover all seven chokepoints, the Middle East included.
- **AIS sample**: a 15-minute capture of the free terrestrial AIS feed from Open Waters (AISHub aggregation, volunteer stations, Nordic feeds), counting tankers of AIS types 80 to 89 per chokepoint. Serves as an independent check where coverage allows.
- **EIA oil fundamentals** (Brent, WTI, US crude stocks, SPR, production, imports, exports), collected on every run into `docs/data/eia.json` (series defined in `docs/data/eia_series.json`).
- **Chokepoint incidents**: events extracted from world news by the GDELT Project (Events 2.0 files, published every 15 minutes). Kept are events geolocated precisely within the radius of a chokepoint whose article is about shipping or oil, classified as attack, seizure, coercion, disruption, military, sanctions or news. Each week: `docs/data/gdelt.json` (articles and map points) and `docs/data/gdelt_history.csv` (weekly counts, seeded over 8 weeks). An alert level compares the week with the previous 12. Settings in `docs/data/gdelt_config.json`.
- **Hormuz vs Brent analysis** ([page](https://julesvntr.github.io/comtrack/analyse.html)): `analysis/hormuz_brent.py` recomputes every week, after collection, weekly transits against Brent since 2019 (correlations of changes with lags, comparison of four disruption episodes, Brent-WTI spread, redistribution of traffic across chokepoints) into `docs/data/analysis.json`. Finding: no relationship in normal times, a price shock only when the route has no substitute (Hormuz 2026, versus the Red Sea in 2024, bypassed via the Cape), then a counter stuck near zero that no longer says anything about price.
- **Research note** ([HTML](https://julesvntr.github.io/comtrack/research/hormuz-note.html), [PDF](https://julesvntr.github.io/comtrack/research/hormuz-note.pdf)): short commodities-desk style note (2026-12-13): residual risk premium in Brent, Hormuz reopening scenarios to end Q1 2027 with probabilities, impact on Brent and the Brent-WTI spread, indicators to watch. Figures: `analysis/note_figures.py`.
- Static site (GitHub Pages) reading these files, with the trend per chokepoint and per series. No server, zero cost.

## Known limitations
- Terrestrial AIS sample: coverage depends on volunteer stations, it is not a census. First run (2026-12-13, 15 min): 473 tankers at Malacca/Singapore, 60 at Panama, 11 at the Bosporus, 10 at the Cape, but none at Hormuz, Bab el-Mandeb or Suez, where free terrestrial coverage is close to nil. Hence PortWatch for the counts.
- PortWatch: published with a lag of a few days; ships with AIS switched off (shadow fleet) escape every source.
- Incidents: automatic classification, false positives remain (a dispatch geolocated near a chokepoint without being about it). Radii and excluded words were tuned on 8 weeks of data: Suez limited to 100 km to leave out Cairo, Bab el-Mandeb to 280 km to leave out the land war in Yemen. GDELT has no article title: it is rebuilt from the URL. The richer GDELT DOC API is not used because it rejects (HTTP 429) most requests coming from GitHub Actions.
- Weekly updates, not real time: a design choice.
- Chokepoint boxes are approximate (`docs/data/chokepoints.json`).

## Getting started
1. No key needed for AIS: anonymous Open Waters access is enough (limit: 100 square degrees of area, the 7 chokepoints use about 10). A free non-commercial token is optional, in the `OPENWATERS_TOKEN` secret.
2. EIA: without a key, the collector reads the public EIA history files. With a free key (eia.gov/opendata) in the `EIA_API_KEY` secret, it uses the more stable API v2.
3. Settings > Pages: source "Deploy from a branch", branch `main`, folder `/docs`.
4. Actions tab > "Weekly collection" > Run workflow for the first run.

Tests: `pip install -r requirements.txt pytest && pytest -q` (also run by GitHub Actions on every push).

Local run: `pip install -r requirements.txt && python collectors/portwatch.py && python collectors/eia.py && python collectors/gdelt.py && LISTEN_SECONDS=60 python collectors/ais.py && python analysis/hormuz_brent.py`, then `python -m http.server -d docs`.

## Sources and licences
- **Aggregate counts only.** Since the site is static, every file it shows can be downloaded, hence redistributed. The terms of AISHub, the main source behind Open Waters, forbid redistributing positions and tracks but allow derived statistics. The AIS collector therefore keeps positions and identifiers in memory and writes only counts per chokepoint.
- Credits: Sources: UN Global Platform; IMF PortWatch (portwatch.imf.org). Data: AISHub contributors, via Open Waters (openwaters.io). Fintraffic / digitraffic.fi, CC BY 4.0 licence. Kystverket and BarentsWatch, NLOD 2.0. Volunteer receivers, ODbL database. U.S. Energy Information Administration. GDELT Project (gdeltproject.org), open data: only links to articles and counts are published.
- aisstream.io shuts down on 31 December 2026; Open Waters coverage after that date remains to be measured.

## Keeping scheduled jobs alive
GitHub disables scheduled workflows in a public repository after 60 days without activity. Here every run commits its data, so the repository stays active.

## Roadmap
Done: chokepoint transits (PortWatch), AIS sample, EIA fundamentals, incidents (GDELT), Hormuz vs Brent analysis. Next: incidents versus prices, volume estimates beyond AIS, then other commodities.
