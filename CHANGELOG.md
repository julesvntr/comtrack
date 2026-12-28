# Changelog

Modules added, method changes and corrections that move a published figure, newest first.
Also on the site: [https://julesvntr.github.io/comtrack/changelog.html](https://julesvntr.github.io/comtrack/changelog.html). Each weekly data run is listed on
[https://julesvntr.github.io/comtrack/status.html](https://julesvntr.github.io/comtrack/status.html).

<!-- Generated from docs/data/changelog.json by analysis/changelog.py --md. Edit the JSON, not this file. -->

## 28 December 2026

### Fixed

- **[Weekly brief: real publication dates](https://julesvntr.github.io/comtrack/brief/index.html)**. The brief and its RSS feed gave the day after the end of the week as the publication date, whatever the day it went online. They now give the first day online: 21 December for the week of 7 December and 28 December for the week of 14 December, and the date no longer moves when a brief is written again. The eight earlier briefs were written together on 13 December from the data then available, so they no longer carry a publication date. No other figure changes.

## 25 December 2026

### Improved

- **[Maps and charts easier to read on phones and small screens](https://julesvntr.github.io/comtrack/index.html)**. On screens between a phone and a laptop, the home page chart now fills the space beside or below the text and its labels keep a readable size. On phones, the trade flow map opens on the Gulf, Europe and Asia, map labels carry an outline and sit clear of the bubbles, and the dates under two charts no longer run into each other. The two axes of the scatter charts are set apart, and the small charts of the weekly brief use larger text. No published figure changes.
- **[Share card drawn from the home page map](https://julesvntr.github.io/comtrack/index.html)**. The image shown when a page is shared is now the chart of the sea that opens the home page: a ring for a normal week at each chokepoint, a disc for the tankers seen on AIS in the latest one, and the crude lanes. It replaces two small charts and three figures that were hard to read at the size of a link preview. It is still redrawn every Monday.

### Fixed

- **[Date of the crude trade data on the Methods page](https://julesvntr.github.io/comtrack/methodology.html)**. The entry on cross-border crude oil trade printed Invalid Date as its latest data, because the number of the BACI release was read as a date. It now gives the last year covered, 2024. No published figure changes.

## 23 December 2026

### Improved

- **[Ready for the pause of IMF PortWatch](https://julesvntr.github.io/comtrack/status.html)**. IMF PortWatch has announced that its updates will be suspended from early 2027 while it changes AIS provider. When the last transit count is more than 21 days old, the pages that show transits will say so and give the date where the counts stop, no weekly brief will be written, and the last brief will stay as published. When counts come back, briefs wait until the new counts have been compared with the old ones. Labels that said latest week now carry their date. The monthly crude flows keep the last known share of ships avoiding the Red Sea instead of assuming that they all came back. No published figure changes today.

### Fixed

- **[Research note: spread signal, strategic reserve and scenario anchors](https://julesvntr.github.io/comtrack/research/hormuz-note.html)**. The update box no longer says that the Brent-WTI signal has been met, nor that the long Brent-WTI idea is withdrawn: the daily spread was below 6 dollars on 11, 14 and 15 December, but the note tracks a weekly average, still 10.6 dollars in the week to 11 December, and the table now says so. The box also says why the signal is weak, that visible transits have not recovered, and how far the idea depends on the scenarios. The cross-check depends on the US strategic reserve: with the reserve held at its level before the closure, the February future of 11 December carries about 14.5 dollars of premium instead of 3. Three anchors of the scenarios, the unit of one percentage, the share of ships seen on AIS and the dates of the closure are corrected. Scenarios, probabilities and the weighted value are unchanged. The PDF is reprinted.
- **[Wording corrected after a second reading of the figures](https://julesvntr.github.io/comtrack/index.html)**. No published figure changes; sentences that said more than the data are corrected. The home page names the February future, which expires before the quarter it is compared with, and mentions the short truce of late June and early July. The flow map no longer says that most of the 2019 to 2024 fall in declared crude trade is Iranian: Russia, Kuwait and Saudi Arabia each fell by more, and part of the Iranian crude probably reappears as Malaysian. The risk premium page says that spot Brent was back level with the February future by 11 December. The estimates of Hormuz traffic differ by a factor of more than four, not four, and the pre-crisis level quoted by hormuz.now is credited to IMF PortWatch, its source. Averages since the closure state that they start with the first full week.

## 22 December 2026

### Improved

- **[Dark tankers: Kpler figures now come from its own briefings](https://julesvntr.github.io/comtrack/dark.html)**. The Kpler rows quoted through blogs, a tracker and Wikipedia are replaced by the seven-day averages printed in six Kpler media briefings, from late September to mid-November. The August figures of the IEA and Windward now link to the issuer. PortWatch misses 89 to over 99 % of the estimated traffic in the 60 days to 18 November, instead of 95 to 99 %. The two Vortexa figures still rest on a secondary source, and say so. The research note quotes the same figures.
- **[Risk premium: the reserve drawn by the closure is no longer read as a fundamental alone](https://julesvntr.github.io/comtrack/premium.html)**. The US strategic reserve was drawn because of the closure, and its fall lifts the model's fair value. The page now also shows the premium with the reserve held at its earlier level (22.6 dollars in the week to 11 December, against 10.6), the premium at the latest daily close, and the share of crisis weeks above the wider out-of-sample band. The simulator starts from the fair value with the reserve held: a full closure of Hormuz for 8 weeks now gives +46 dollars from 71 in the central case, instead of +54 from 83.
- **[New look, and a home page that shows the closure](https://julesvntr.github.io/comtrack/index.html)**. The home page opens on a chart of the sea where each chokepoint is a ring (tankers in a normal week) with a disc inside (tankers seen in the latest week), then sets the seven chokepoints and Brent on one clock since 2019, week by week. Lanes are drawn from the modelled crude volumes instead of by hand, here and on the flow map. Every page leads with its main chart, magenta is kept for missing tankers and for prices that break out of the noise band, the menus stay visible on phones, and each analysis lists its sources and licences beside the text. The home page no longer says that Brent trades above its fundamentals: the premium is back inside the noise band. No published figure changes.

### Fixed

- **[Method rules written out and small display errors](https://julesvntr.github.io/comtrack/stress.html)**. The stress index page states the windows of its validation episodes, the calm rule for incidents, and that GDELT has no data for the core of the twelve-day war of June 2025, so the low index there proves little. The flow map says that most of the 2019 to 2024 fall in declared crude trade is Iranian crude that no partner declares any more. The open data flag the month still running in the radar detections (new column month_complete, catalogue 1.3.0). The weekly brief and the refined products page no longer print minus zero, and the brief rounds its normals like the stress page.
- **[Research note: dated update and clearer comparisons](https://julesvntr.github.io/comtrack/research/hormuz-note.html)**. An update box says what the spot prices of 11 December changed: the premium of Dated Brent over the February future has closed and the Brent-WTI spread fell to 5.4 dollars, so two of the reopening signals of the note have been met. Figures now carry their dates, and the weighted value is compared with the February future rather than the strip. Scenarios and probabilities are unchanged. The PDF is reprinted.
- **[Corrections after an independent recalculation](https://julesvntr.github.io/comtrack/changelog.html)**. The published figures were recomputed from the raw data, without the site's own code. Crude trade: a declared quantity is now rebuilt from its value only when its price is more than four times off the median, instead of twice, which had erased 0.7 mb/d of the 2024 flow from Malaysia to China; world crude trade in 2024 moves from 45.0 to 45.4 mb/d. Shock tables: averages now cover 8 weeks, not 9 (Hormuz premium 41.9 dollars instead of 42.9). Weekly brief: the radar change against the pre-war level uses six weeks of passes on the same tracks, not the passes of one week. Dark tankers, Hormuz vs Brent, stress index and flow map: wording corrected where the text said more than the data.

## 21 December 2026

### Improved

- **[Charts and maps readable without colour, and by keyboard](https://julesvntr.github.io/comtrack/map.html)**. Every multi-series chart and map now tells its series apart by line pattern, marker shape or a direct label as well as by colour: incident categories on the flow map, lane states, crack spreads, backtest curves, radar passes, exporters and importers. Secondary text and form outlines are darker to meet WCAG contrast ratios, running text is kept to a readable line length, looping map animations stop after a few seconds, and a skip link, focusable rows and cards and a focus move into the method popovers make the site usable from the keyboard. No published figure changes.

## 13 December 2026

### New

- **[Data status page and changelog](https://julesvntr.github.io/comtrack/status.html)**. Every collector and model reports the outcome of its last run, the date of its latest observation and when it last worked. A failed source keeps its previous file and shows up as failed; a source that stops publishing shows up as late.
- **[Monthly layer of the crude flow map](https://julesvntr.github.io/comtrack/flows.html)**. Importer-reported UN Comtrade flows routed month by month since 2023, with the coverage of each month and a fixed panel of 25 importers for like-for-like comparisons (China stops reporting monthly in 2025).
- **[Crude oil trade flows since 2019](https://julesvntr.github.io/comtrack/flows.html)**. Animated world map of crude trade from the CEPII BACI matrix (HS 2709), routed over sea lanes and pipelines to give volumes per lane and per chokepoint; checked against the EIA 2023 chokepoint figures.
- **[Refined products and crack spreads](https://julesvntr.github.io/comtrack/refined.html)**. U.S. product spot prices since 2015, product stocks against their five-year range, and an inventory model of the diesel crack. Free European and Asian product prices do not exist under a licence that allows publication, so U.S. hubs only.
- **[Chokepoint closure simulator](https://julesvntr.github.io/comtrack/simulator.html)**. Pick a chokepoint, a cut and a duration: barrels lost after bypasses and stocks, extra sailing days, freight and a Brent range, every input sourced and editable. Checked against Hormuz in May 2026 and the Red Sea in 2024.
- **[Open data catalogue](https://julesvntr.github.io/comtrack/data.html)**. Stable CSV and JSON files with a documented schema, a Frictionless datapackage and a dated release after every weekly collection. Each dataset keeps the terms of its strictest source.
- **[Methodology register](https://julesvntr.github.io/comtrack/methodology.html)**. One entry per figure on the site: definition, source and licence, date of the latest data, method, uncertainty and limits, opened from the info button next to each number.
- **[Weekly brief](https://julesvntr.github.io/comtrack/brief/)**. A rules-based desk note every Monday from the latest data, with an archive and an RSS feed. No language model writes it: templates and thresholds only.
- **[Backtest of the stress index and the premium](https://julesvntr.github.io/comtrack/backtest.html)**. Out-of-sample tests, Granger tests and simple strategies with only the information available at the time. Result: no robust predictive power, reported as such.
- **[Radar view of Hormuz and Bab el-Mandeb](https://julesvntr.github.io/comtrack/radar.html)**. Ships detected on Copernicus Sentinel-1 scenes by comtrack's own detector, then Global Fishing Watch detections without AIS: in Hormuz, ships present fell by about a third while AIS transits fell by 96%.
- **[Dark tankers](https://julesvntr.github.io/comtrack/dark.html)**. AIS-visible transits set against published estimates of real traffic: during the closure most tankers crossed Hormuz without transmitting.
- **[Chokepoint Stress Index](https://julesvntr.github.io/comtrack/stress.html)**. Weekly index since 2019 combining transit shortfalls, weighted by the oil each chokepoint carries, and incident pressure from GDELT, calibrated on the 2019-2026 history.
- **[Geopolitical risk premium in Brent](https://julesvntr.github.io/comtrack/premium.html)**. Fundamentals fair value of Brent (stocks, SPR, production, dollar) calibrated on calm weeks; the residual is the premium, linked to chokepoint transits.
- **[Research note on Hormuz reopening scenarios](https://julesvntr.github.io/comtrack/research/hormuz-note.html)**. Three scenarios to the end of 1Q 2027 with probabilities and Brent ranges, set against futures, in HTML and PDF.
- **[Hormuz transits against Brent](https://julesvntr.github.io/comtrack/analyse.html)**. Weekly transits and Brent since 2019, before and after the closure, with cross-correlations for every chokepoint.
- **[World map of the seven oil chokepoints](https://julesvntr.github.io/comtrack/map.html)**. Daily tanker transits through Hormuz, Bab el-Mandeb, Suez, Malacca, Panama, the Bosporus and the Cape of Good Hope from IMF PortWatch since 2019, EIA market panel and GDELT incidents, rebuilt every Monday by GitHub Actions.

### Improved

- **[Refining margins linked to the chokepoints](https://julesvntr.github.io/comtrack/refined.html)**. Diesel crack residual set against chokepoint transits, propane as a share of WTI, and a refining margins line in the weekly brief.
- **[Simulator: route map and four sourced episodes](https://julesvntr.github.io/comtrack/simulator.html)**. Map of the usual lanes and their detours; one-click episodes for the Red Sea 2024, Hormuz 2Q 2026, the Panama drought and a Malacca closure.
- **[Open data 1.1](https://julesvntr.github.io/comtrack/data.html)**. Five datasets added: refined product prices and stocks, crack spreads, annual crude trade (CEPII BACI), monthly crude imports (UN Comtrade) and modelled crude volumes per chokepoint.
- **[Weekly brief: novelty rule and charts](https://julesvntr.github.io/comtrack/brief/)**. An item already published the week before loses half its weight if it has barely moved, so the brief leads with what changed. 12-week charts of the stress index and Brent.
- **[Redesign of the site](https://julesvntr.github.io/comtrack/index.html)**. One design system for every page, light and dark themes, mobile layout, self-hosted fonts and map library; the home page becomes the world flow map, with Hormuz as the case study.

### Fixed

- **[Dollar index from the Federal Reserve Board, no FRED file left](https://julesvntr.github.io/comtrack/premium.html)**. The broad dollar index of the risk premium model is read from the Federal Reserve Board's H.10 release (public domain) instead of FRED, whose terms forbid republishing; the values are the same series. It joins the open data catalogue. The FRED copies, the FRED fallback for daily Brent and WTI and the FRED gas prices of the paused LNG collector are gone.
- **[Figures aligned across pages](https://julesvntr.github.io/comtrack/simulator.html)**. Consistency review: simulator exposure and open data rebuilt on the revised flow map (rebuilt automatically from now on), observed Brent move of May 2026 rounded once (+38 USD), Hormuz bypass capacity stated the same way everywhere (about 9 mb/d on paper, about 4.7 usable per the EIA), weekly averages labelled as such in the research note.
- **[U.S. crude imports taken from the EIA in the flow map](https://julesvntr.github.io/comtrack/flows.html)**. Flows into the United States now use EIA imports by country of origin instead of partner-reported trade, annual and monthly. The 2020 fall in U.S. imports is restated after the EIA correction; Canada to the U.S. was under-reported in 2019 in the trade matrix.
- **[Daily Brent and WTI from public-domain EIA files](https://julesvntr.github.io/comtrack/methodology.html)**. FRED terms forbid republishing its series: daily closes now come from the EIA, with FRED kept only as a fallback. Only the dollar index still comes from FRED, as a model input that is not republished.
- **[Aggregate AIS counts only](https://julesvntr.github.io/comtrack/map.html)**. The AIS collector keeps counts per chokepoint and no vessel position or identity, in line with the AISHub terms that apply from 1 January 2027.
