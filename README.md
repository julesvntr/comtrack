# Comtrack

**Hormuz didn't stop in 2026. It went dark, and Brent priced it.** Comtrack is a weekly monitor of oil flows through the world's chokepoints, built only from free public data, that follows the story from counting ships to a probability-weighted price call.

Site: https://julesvntr.github.io/comtrack/

## The story in three numbers
Figures as of the collection of 13 December 2026; the site reads them live from `docs/data/` after every weekly run.

| | | |
|---|---|---|
| **-96%** | AIS-visible tanker transits through Hormuz since March 2026, against the same weeks a year earlier (IMF PortWatch) | Visible is not barrels: Kpler still counts about 9 crossings a day |
| **49% to 67%** | Share of Sentinel-1 radar vessel detections around Hormuz with no AIS match, 12 months before the war against Sep to Nov 2026 (Global Fishing Watch) | Our own radar detector sees 31% fewer ships per pass, not 96% |
| **+17 USD/bbl** | Geopolitical premium in Brent (99.13) over a fundamentals fair value (81.79), week of 4 December 2026 | Peak +57 USD in April 2026 |

Chokepoint Stress Index, the project's own weekly indicator: **41.0** (week of 30 November 2026, severe), against 3.8 in a typical week before November 2023.

## The argument
1. **Count the ships.** Daily tanker transits through seven chokepoints since 2019 ([map](https://julesvntr.github.io/comtrack/map.html), [Hormuz vs Brent](https://julesvntr.github.io/comtrack/analyse.html)).
2. **Question the count.** An AIS count is not a volume: published estimates and two independent radar sources show tankers still crossing with transponders off: far fewer than before the war, far more than the AIS count shows ([dark tankers](https://julesvntr.github.io/comtrack/dark.html), [radar view](https://julesvntr.github.io/comtrack/radar.html)).
3. **Price the risk.** A fundamentals fair value for Brent isolates the geopolitical premium ([risk premium](https://julesvntr.github.io/comtrack/premium.html)).
4. **Monitor and make a call.** A weekly stress index across six oil chokepoints ([index](https://julesvntr.github.io/comtrack/stress.html)) and a research note with reopening scenarios to end Q1 2027 and a probability-weighted Brent against the futures ([HTML](https://julesvntr.github.io/comtrack/research/hormuz-note.html), [PDF](https://julesvntr.github.io/comtrack/research/hormuz-note.pdf)).

Built by Jules Ventre.

## How it works
A GitHub Actions job runs every Monday, launches independent collectors (one failing does not stop the others) and commits the results to `docs/data/`.
- **Chokepoint transits (main source)**: daily tanker counts from IMF PortWatch, since 2019, in `docs/data/portwatch.csv`. They cover all seven chokepoints, the Middle East included.
- **AIS sample**: a 15-minute capture of the free terrestrial AIS feed from Open Waters (AISHub aggregation, volunteer stations, Nordic feeds), counting tankers of AIS types 80 to 89 per chokepoint. Serves as an independent check where coverage allows.
- **EIA oil fundamentals** (Brent, WTI, US crude stocks, SPR, production, imports, exports), collected on every run into `docs/data/eia.json` (series defined in `docs/data/eia_series.json`).
- **Chokepoint incidents**: events extracted from world news by the GDELT Project (Events 2.0 files, published every 15 minutes). Kept are events geolocated precisely within the radius of a chokepoint whose article is about shipping or oil, classified as attack, seizure, coercion, disruption, military, sanctions or news. Each week: `docs/data/gdelt.json` (articles and map points) and `docs/data/gdelt_history.csv` (weekly counts, seeded over 8 weeks). An alert level compares the week with the previous 12. Settings in `docs/data/gdelt_config.json`.
- **Chokepoint Stress Index** ([page](https://julesvntr.github.io/comtrack/stress.html)): the project's own weekly indicator, recomputed in the collection by `analysis/stress_index.py` (`docs/data/stress_index.json`, parameters in `docs/data/stress_config.json`). Per chokepoint: tanker transits against their calm-weeks normal (a baseline that does not reset during a crisis) and GDELT incidents weighted by severity against their own normal; aggregated with the oil that crosses each chokepoint as weights (EIA, 2023). No look-ahead: each week uses only what was known at the time. Incident history since 2019 from the GDELT daily files via `collectors/gdelt_daily.py` (`docs/data/gdelt_daily_history.csv`, same filters as the map). Validation on seven episodes, link with Brent and sensitivity to the design choices on the page. Finding: the index stood near 4 in a typical week before November 2023; the Red Sea attacks, together with the Panama drought, took it to 28 in December 2023 and the Hormuz closure above 40 from March 2026, while the weekly link with Brent stays weak because most stress is absorbed by rerouting.
- **Hormuz vs Brent analysis** ([page](https://julesvntr.github.io/comtrack/analyse.html)): `analysis/hormuz_brent.py` recomputes every week, after collection, weekly transits against Brent since 2019 (correlations of changes with lags, comparison of four disruption episodes, Brent-WTI spread, redistribution of traffic across chokepoints) into `docs/data/analysis.json`. Finding: no relationship in normal times, a price shock only when the route has no substitute (Hormuz 2026, versus the Red Sea in 2024, bypassed via the Cape), then a counter stuck near zero that no longer says anything about price.
- **Research note** ([HTML](https://julesvntr.github.io/comtrack/research/hormuz-note.html), [PDF](https://julesvntr.github.io/comtrack/research/hormuz-note.pdf)): short commodities-desk style note (2026-12-13): residual risk premium in Brent, Hormuz reopening scenarios to end Q1 2027 with probabilities, impact on Brent and the Brent-WTI spread, indicators to watch. Figures: `analysis/note_figures.py`.
- **Geopolitical risk premium** ([page](https://julesvntr.github.io/comtrack/premium.html)): `analysis/risk_premium.py` builds a weekly fair value for Brent from fundamentals (US commercial stocks, SPR, US production from EIA, broad dollar index from FRED via `collectors/fred.py`), calibrated on calm weeks only (Covid and known geopolitical shocks excluded). Premium = Brent minus fair value, with a ±1.96 sigma noise band, an event study (Abqaiq, Ukraine, Red Sea, 12-day war, Hormuz), robustness across specifications, an out-of-sample check and a regression of the premium on chokepoint transit gaps (Newey-West), in `docs/data/risk_premium.json`. Finding: the Hormuz closure opened a premium of up to 57 USD a barrel, above Ukraine 2022; the link with transits is a regime switch, not a slope.
- **Dark tankers** ([page](https://julesvntr.github.io/comtrack/dark.html)): `analysis/dark_traffic.py` sets PortWatch's AIS-visible tanker transits against every published estimate of real traffic (Kpler, Vortexa, IEA, EIA, Windward), hand-curated with sources in `docs/data/dark_estimates.csv`. Each estimate becomes a share of the source's own pre-war level, then PortWatch transits per day, so that visible and estimated traffic share one unit; output in `docs/data/dark_traffic.json`. Finding: since March 2026, 95% to 99% of tanker traffic through Hormuz is invisible to the AIS count (0.4 visible a day against about 9 crossings estimated by Kpler in mid-November); in the Red Sea traffic was rerouted round the Cape, not hidden. Independent check: `collectors/gfw_sar.py` counts Global Fishing Watch radar vessel detections (Sentinel-1) with and without an AIS match, month by month (`docs/data/gfw_sar.json`, free token in the `GFW_API_TOKEN` secret): detections with no AIS match around Hormuz doubled, from about 740 a month before the war to 1,440 (Sep to Nov 2026), while matched ones stayed level.
- **Radar view of Hormuz and Bab el-Mandeb** ([page](https://julesvntr.github.io/comtrack/radar.html)): `collectors/sentinel1.py` reads Copernicus Sentinel-1 radar scenes (Microsoft Planetary Computer catalogue, anonymous access, no key) over each strait's box, masks land and a 1.5 km coastal strip, keeps objects clearly brighter than the surrounding sea (adaptive 8 dB threshold), drops fixed objects seen at the same place on several dates, and counts ships per pass, AIS on or off. Only counts and a 0.1 degree density grid are published (`docs/data/sar.json`, `docs/data/sar_history.csv`). Free terrestrial AIS sees nothing in these straits; this is the only direct free view that needs no account.
- Static site (GitHub Pages) reading these files: a landing page (`docs/index.html`) whose headline figures are computed in the browser from the latest data, the chokepoint map with the trend per chokepoint and per series (`docs/map.html`), and one page per model. No server, zero cost.

## Known limitations
- Terrestrial AIS sample: coverage depends on volunteer stations, it is not a census. First run (2026-12-13, 15 min): 473 tankers at Malacca/Singapore, 60 at Panama, 11 at the Bosporus, 10 at the Cape, but none at Hormuz, Bab el-Mandeb or Suez, where free terrestrial coverage is close to nil. Hence PortWatch for the counts.
- PortWatch: published with a lag of a few days; ships with AIS switched off (shadow fleet) escape it. Their share is estimated on the dark tankers page from published estimates, whose methods are proprietary and whose scopes differ (crude only or crude and products, transfers counted or not).
- Incidents: automatic classification, false positives remain (a dispatch geolocated near a chokepoint without being about it). Radii and excluded words were tuned on 8 weeks of data: Suez limited to 100 km to leave out Cairo, Bab el-Mandeb to 280 km to leave out the land war in Yemen. GDELT has no article title: it is rebuilt from the URL. The richer GDELT DOC API is not used because it rejects (HTTP 429) most requests coming from GitHub Actions.
- Weekly updates, not real time: a design choice.
- Chokepoint boxes are approximate (`docs/data/chokepoints.json`).

## Getting started
1. No key needed for AIS: anonymous Open Waters access is enough (limit: 100 square degrees of area, the 7 chokepoints use about 10). A free non-commercial token is optional, in the `OPENWATERS_TOKEN` secret.
2. EIA: without a key, the collector reads the public EIA history files. With a free key (eia.gov/opendata) in the `EIA_API_KEY` secret, it uses the more stable API v2.
3. Settings > Pages: source "Deploy from a branch", branch `main`, folder `/docs`.
4. Radar view: no key needed (anonymous Microsoft Planetary Computer access). Backup only if that access fails: a free Copernicus Data Space account with an OAuth client, in the `CDSE_CLIENT_ID` and `CDSE_CLIENT_SECRET` secrets (about 1,000 of the 10,000 free monthly processing units per weekly run).
5. Optional: a free non-commercial Global Fishing Watch token (globalfishingwatch.org/our-apis/tokens) in the `GFW_API_TOKEN` secret, for radar detections.
6. Actions tab > "Weekly collection" > Run workflow for the first run. To backfill the radar history, give a start date (`sar_start`, e.g. 2025-12-01).

Tests: `pip install -r requirements.txt pytest && pytest -q` (also run by GitHub Actions on every push).

Local run: `pip install -r requirements.txt && python collectors/portwatch.py && python collectors/eia.py && python collectors/gdelt.py && LISTEN_SECONDS=60 python collectors/ais.py && python analysis/hormuz_brent.py && python analysis/dark_traffic.py && python analysis/stress_index.py`, then `python -m http.server -d docs`.

## Sources and licences
- **Aggregate counts only.** Since the site is static, every file it shows can be downloaded, hence redistributed. The terms of AISHub, the main source behind Open Waters, forbid redistributing positions and tracks but allow derived statistics. The AIS collector therefore keeps positions and identifiers in memory and writes only counts per chokepoint.
- Credits: Sources: UN Global Platform; IMF PortWatch (portwatch.imf.org). Data: AISHub contributors, via Open Waters (openwaters.io). Fintraffic / digitraffic.fi, CC BY 4.0 licence. Kystverket and BarentsWatch, NLOD 2.0. Volunteer receivers, ODbL database. U.S. Energy Information Administration. Federal Reserve Bank of St. Louis, FRED (broad dollar index, Federal Reserve Board H.10). GDELT Project (gdeltproject.org), open data: only links to articles and counts are published. Traffic estimates: Kpler, Vortexa, IEA, EIA, Windward, S&P Global Commodities at Sea, cited via the linked articles. Radar: Global Fishing Watch, Copernicus Sentinel-1, CC BY-NC 4.0 (monthly totals only). Contains modified Copernicus Sentinel data, processed by comtrack (free and open Copernicus licence; scenes via Microsoft Planetary Computer).
- aisstream.io shuts down on 31 December 2026; Open Waters coverage after that date remains to be measured.

## Keeping scheduled jobs alive
GitHub disables scheduled workflows in a public repository after 60 days without activity. Here every run commits its data, so the repository stays active.

## Roadmap
Done: chokepoint transits (PortWatch), AIS sample, EIA fundamentals, incidents (GDELT), Hormuz vs Brent analysis, Chokepoint Stress Index, research note, dark tankers (visible versus estimated). Next: incidents versus prices, then other commodities.
