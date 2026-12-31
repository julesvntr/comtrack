# Architecture

Comtrack is a batch pipeline with a static front end. Once a week a GitHub Actions job runs the
collectors, then the models, and commits every output to `docs/data/`. GitHub Pages serves `docs/`
as it is: the pages fetch the JSON and CSV files and draw the charts in the browser. There is no
server, no database and no paid service.

```mermaid
flowchart LR
  subgraph Sources["Free public sources"]
    PW[IMF PortWatch]
    EIA[U.S. EIA]
    FED[Federal Reserve Board H.10]
    GD[GDELT event files]
    OW[Open Waters AIS stream]
    S1[Sentinel-1 via Planetary Computer]
    GFW[Global Fishing Watch]
    GIE[GIE AGSI+]
    BACI[CEPII BACI trade matrix]
  end
  subgraph Collectors["collectors/"]
    portwatch & eia & refined & fed_h10 & prices_daily & gdelt & gdelt_daily & ais & sentinel1 & gfw_sar & lng & baci
  end
  subgraph Models["analysis/"]
    hormuz_brent & stress_index & risk_premium & refined_margins & backtest & dark_traffic & simulator & weekly_brief & og_image & site_data & open_data & crude_flows
  end
  Sources --> Collectors -->|CSV / JSON| D[(docs/data)]
  D --> Models --> D
  D --> Site[Static pages in docs/]
```

## Repository layout

| Path | Content |
|---|---|
| `collectors/` | One script per source. Each downloads, filters and writes its own files in `docs/data/`. |
| `collectors/common.py` | Shared paths, User-Agent, HTTP GET and the chokepoint list. |
| `analysis/` | Models and derived outputs. They read `docs/data/` only and never call the network. |
| `analysis/series.py` | Shared calendar, weekly transit aggregation and small statistics helpers. |
| `docs/` | The site (one HTML page per model, no build step) and its data. |
| `docs/assets/` | Shared look of the site: `comtrack.css` (design tokens, light and dark themes), `site.js` (header, footer, theme switch, chart helpers; add a page to its `NAV` list), `ledger.js` (the seven chokepoints and Brent on one clock, home page), `flows.js` (oil weights and status words of the chokepoints), self-hosted fonts (SIL OFL) and Leaflet (BSD-2). |
| `docs/data/` | Every input and output, committed: the history is the git log. |
| `docs/data/v1/` | Open data catalogue: stable CSV and JSON per dataset and `datapackage.json`, rebuilt by `analysis/open_data.py`; never edit by hand. Shown on `docs/data.html`. |
| `docs/data/sources.json` | Single register of sources: licence, credit line, redistribution level (open, attribution, non_commercial, link_only). |
| `tests/` | Unit tests per script, plus `test_pipeline.py`, which rebuilds every model from the committed data, and `test_consistency.py`, which fails when an output is older than its inputs. |
| `.github/workflows/` | `weekly.yml` (collection), `trade.yml` (monthly trade flows), `pages.yml` (deploys `docs/`, builds the commit log of the changelog page), `tests.yml` (lint and tests on every push). |
| `docs/data/status/` | Data status per workflow (`weekly.json`, `trade.json`): outcome, last success and freshness of every step, written by `analysis/data_status.py`, shown on `docs/status.html`. |
| `docs/data/changelog.json` | Curated changelog, shown on `docs/changelog.html` and rendered as `CHANGELOG.md` by `analysis/changelog.py --md`. |

## Weekly run (`weekly.yml`)

Monday 06:00 UTC, or by hand from the Actions tab. Every step has `continue-on-error`, so one
failing source never blocks the others: a collector that fails keeps its previous file. The order
matters only where a model reads another model's output.

| Order | Step | Reads | Writes |
|---|---|---|---|
| 1 | `collectors/eia.py` | EIA API v2 (if `EIA_API_KEY`) or public history files | `eia.json` |
| 2 | `collectors/fed_h10.py` | Federal Reserve Board, H.10 daily indexes (release XML, `FRB_h10_xml.zip`) | `usd_broad.json` |
| 3 | `collectors/prices_daily.py` | EIA daily Brent and WTI spot files | `prices_daily.csv` |
| 3b | `collectors/refined.py` | EIA daily product spot prices, weekly product stocks, demand and refinery runs (series in `refined_series.json`) | `refined_daily.csv`, `refined_weekly.csv` |
| 4 | `collectors/portwatch.py` | PortWatch ArcGIS API, last 90 days every run (Hub CSV export if the query quota is spent) | `portwatch.csv` |
| 5 | `collectors/lng.py` | PortWatch ports, GIE AGSI+ (paused with the gas module, not run weekly) | `lng_ports.csv`, `eu_gas_storage.csv` |
| 6 | `collectors/gdelt.py` | GDELT 2.0, 672 files for the last week | `gdelt.json`, `gdelt_history.csv` |
| 7 | `collectors/gdelt_daily.py` | GDELT 1.0 daily files, last 3 weeks | `gdelt_daily_history.csv` |
| 8 | `collectors/ais.py` | Open Waters stream, 15 minutes | `ais_latest.json`, `history.csv` |
| 9 | `collectors/sentinel1.py` | Sentinel-1 GRD scenes, last 6 weeks | `sar.json`, `sar_history.csv` |
| 10 | `collectors/gfw_sar.py` | GFW 4Wings API (if `GFW_API_TOKEN`) | `gfw_sar.json` |
| 11 | `analysis/hormuz_brent.py` | `portwatch.csv`, `eia.json` | `analysis.json` |
| 12 | `analysis/stress_index.py` | `portwatch.csv`, `gdelt_daily_history.csv`, `eia.json`, `stress_config.json` | `stress_index.json`, `transits_weekly.json` (weekly tankers and their normal, home page) |
| 13 | `analysis/risk_premium.py` | `eia.json`, `usd_broad.json`, `portwatch.csv`, `gdelt_daily_history.csv` | `risk_premium.json` |
| 13b | `analysis/refined_margins.py` | `refined_daily.csv`, `refined_weekly.csv` | `refined.json` |
| 14 | `analysis/backtest.py` | `prices_daily.csv`, `stress_index.json`, `eia.json`, `usd_broad.json` | `backtest.json` |
| 15 | `analysis/dark_traffic.py` | `portwatch.csv`, `dark_estimates.csv`, `gfw_sar.json` | `dark_traffic.json` |
| 15b | `analysis/simulator.py` | `simulator_config.json`, `portwatch.csv`, `prices_daily.csv`, `risk_premium.json` | `simulator.json` |
| 16 | `analysis/weekly_brief.py` | the model outputs above | `briefs/`, `docs/brief/` (pages and RSS) |
| 17 | `analysis/og_image.py` | `transits_weekly.json`, `sea_lanes.json`, `portwatch.csv` (date of the last count), map and fonts of `docs/assets` | `docs/og.png` |
| 18 | `analysis/site_data.py` | `portwatch.csv` | `portwatch_recent.csv` |
| 19 | `analysis/open_data.py` | the files above, `sources.json` | `v1/` (open data catalogue: CSV, JSON, `datapackage.json`) |
| 20 | `analysis/data_status.py` | outcome of every step above (`toJSON(steps)`), the data files | `status/weekly.json` (runs even if earlier steps failed) |

The collection job has read-only access to the repository: it packs its changes to `docs/data`,
`docs/brief` and `docs/og.png` into a binary patch and hands it over as an artifact. A second job,
the only one with write access, runs no third-party code: it applies the patch to the same commit,
commits as `comtrack-bot`, rebases on the latest `main` (this run's data wins a conflict) with three
retries, and pushes. Trade flows works the same way. A final step of the collection fails the run and
lists the failed steps if any step failed (PortWatch excepted during its announced pause), so a broken source shows up as a red run and an email.
Before that, a source that is slow or down (timeout, lost connection, 5xx) gets three tries, 20 then 60 seconds apart
(`collectors/common.py`); a refusal (401, 403, 404, 429) is final. If it still fails, its last file stays, with its own date on `status.html`.
When the data commit lands on `main`, a GitHub release tagged `data-YYYY-MM-DD` stores a zip of
`docs/data/v1/`: the dated snapshots of the open data.

Inputs of the workflow: `sar_start` (radar window start) and `sar_end` (radar backfill: when set,
only `sar_history.csv` is extended and the recent view is left as it is).

## Trade flows run (`trade.yml`)

Third of each month, 07:00 UTC, or by hand (input `force` downloads BACI again). Country-to-country
trade comes from yearly releases, so it has its own workflow and its own concurrency group.

| Order | Step | Reads | Writes |
|---|---|---|---|
| 1 | `collectors/baci.py` | CEPII page (version check), then the BACI HS17 archive (about 1 GB) only for a new release | `crude_trade.csv`, `crude_trade_meta.json` |
| 2 | `collectors/comtrade.py` | UN Comtrade API, monthly imports by origin since 2023 (if `COMTRADE_API_KEY`) | `crude_trade_monthly.csv`, `crude_trade_monthly_meta.json` |
| 3 | `analysis/crude_flows.py` | `crude_trade.csv`, `crude_trade_monthly.csv`, `crude_terminals.json`, `portwatch.csv` | `crude_flows.json`, `crude_flows_monthly.json`, `sea_lanes.json` (volumes per stretch of lane, home page and flow map) (about 30 s with `searoute`) |
| 4 | `analysis/simulator.py`, `analysis/open_data.py` | `crude_flows.json` and the files above | `simulator.json` (crude exposure per chokepoint), `v1/` |

`crude_flows.json` keeps each route's geometry once: segments shared by the same set of routes are
merged into chains, routes list their chains, flows list their routes with the volume on each, and
`docs/flows.html` rebuilds the line widths for any year or country in the browser.

## Data conventions

- **Chokepoint ids** come from `docs/data/chokepoints.json` and are the same everywhere:
  `hormuz`, `bab_el_mandeb`, `suez`, `malacca`, `bosporus`, `panama`, `cape_good_hope`.
- **Weeks.** EIA weeks end on Friday; the models that compare with prices use Friday-ending weeks
  (`series.week_end`). The stress index and GDELT use Monday-starting weeks (`series.monday`).
  A week counts only if all seven days of transits are present.
- **Transits that stop.** One rule, `series.PAUSE_DAYS`: past 21 days without a new day, PortWatch counts as paused.
  `data_status.py` writes the last day, the threshold and whether the pause was announced (`series.ANNOUNCED_PAUSE`)
  to `status/weekly.json`; `site.js` applies the rule to the reader's date and fills the hidden
  `<p data-pause="...">` of each page that shows transits. No brief is written then, the last one stays as published,
  and labels of transit figures carry their week. During the announced pause an unreachable PortWatch is still shown
  as failed on the status page but no longer turns the weekly run red.
- **No look-ahead** where it matters: the stress index uses expanding windows, the backtest
  refits the premium on past data only and respects publication lags.
- **GDELT categories:** attack, seizure, coercion, disruption, military, protest, sanctions, news.
  Alert levels: high, rising, normal, n/a. Severity weights in `stress_config.json`.
- **Aggregates only.** AIS positions, ship identities and radar detections stay in memory; only
  counts per chokepoint and a coarse density grid are written (licence terms of AISHub, GFW).
- **Open data, v1.** Columns of `docs/data/v1/` are never removed or renamed and units never change;
  new columns go at the end. A dataset is published only if none of the sources whose values it
  contains is `link_only` in `sources.json`; its terms are those of its strictest source.
- **Hand-curated inputs:** `crude_terminals.json` (crude terminals per country, pipelines, canal shares and the EIA benchmark of the flow map), `chokepoints.json`, `eia_series.json`, `refined_series.json`, `gdelt_config.json`,
  `stress_config.json`, `dark_estimates.csv` (one row per published estimate, with its source),
  `simulator_config.json` (chokepoint flows, bypasses, elasticities and shipping inputs, each with its
  source; its `lanes` block is written by the offline tool `analysis/simulator_routes.py`, which needs `searoute`).
- **Methodology registers.** `sources.json` lists every source once (licence, credit line,
  redistribution: open, attribution, non_commercial or link_only); the open data catalogue and
  `metrics.json` refer to its ids. `metrics.json` has one entry per figure shown on the site
  (definition, sources, method, uncertainty, limits, code), read by `docs/methodology.html` and by
  the info buttons that `site.js` adds next to any element with `data-metric="<id>"`. The latest
  data date of each entry is read from the data files in the browser, and `{{file:path|format}}`
  templates in the text are filled from the current data. `tests/test_metrics.py` fails when a
  page shows an id with no entry, when an entry's page list does not match the pages, or when a
  file, source, date path or template does not resolve. A new figure needs an entry and a
  `data-metric` attribute.

## Secrets

All optional: the pipeline runs without any of them.

| Secret | Used by | Without it |
|---|---|---|
| `EIA_API_KEY` | `eia.py`, `refined.py` | public EIA history files |
| `OPENWATERS_TOKEN` | `ais.py` | anonymous access, enough for the seven boxes |
| `GFW_API_TOKEN` | `gfw_sar.py` | step skipped, previous file kept |
| `CDSE_CLIENT_ID`, `CDSE_CLIENT_SECRET` | `sentinel1.py` | anonymous Planetary Computer access |
| `PC_SDK_SUBSCRIPTION_KEY` | `sentinel1.py` | anonymous rate limits |
| `AGSI_API_KEY` | `lng.py` | anonymous AGSI+ access |
| `COMTRADE_API_KEY` | `comtrade.py` | step skipped, no monthly view on the trade flows page |

## Quality

- `ruff check .` (settings in `pyproject.toml`) and `pytest` run on every push (`tests.yml`), with
  the coverage table in the run summary.
- Tests never touch the network: collectors are tested on fixtures and fake fetchers, models on
  synthetic series and on the committed data (`tests/test_pipeline.py`).
- Dependencies: the standard library for most scripts; numpy and scipy for the econometrics and the
  radar detector, rasterio and global-land-mask for the radar, requests for the radar APIs,
  websockets for AIS, xlrd for the EIA history files, Pillow for the preview card.

## Running locally

```bash
pip install --require-hashes -r requirements-dev.txt   # pinned, hash-checked lock (source: requirements.in)
ruff check . && pytest -q
python collectors/portwatch.py && python collectors/eia.py   # any collector, in any order
python analysis/stress_index.py                               # models read docs/data only
python -m http.server -d docs                                 # then open http://localhost:8000
```
