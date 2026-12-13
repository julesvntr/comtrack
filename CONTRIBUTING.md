# Contributing to Comtrack

Comtrack aims to be a free, open reference on the physical flows behind commodity markets. Fixes,
new sources, new chokepoints and new models are welcome. Every pull request is reviewed by the
maintainer before it is merged.

## Before you start

- **Open an issue first** for anything larger than a fix (a new source, collector, model or page),
  using the matching template. It avoids work that cannot be merged.
- **Free data only, with a licence that allows redistribution.** Everything in `docs/data/` is
  public, so a source whose terms forbid republishing cannot be used, even if it is free to read.
  Say in the issue where the terms are.
- **Aggregates only.** No individual vessel positions, tracks, names or identifiers are ever written
  to disk: count, sum or average in memory, then write the aggregate (see `collectors/ais.py`).
- **No paid service and no key that the weekly run cannot get for free.** An optional free key is
  fine if the collector still runs, or skips cleanly, without it.

## How the code is organised

Read [ARCHITECTURE.md](ARCHITECTURE.md) first: data flow, file conventions and the weekly workflow.
In short, `collectors/` fetch and write `docs/data/`, `analysis/` read `docs/data/` and write
derived files, and the pages in `docs/` read those files in the browser.

## Adding a source or a collector

1. Create `collectors/<source>.py`, with a module docstring that says what the source is, its
   access (URL, key or not), its licence and citation, and which files it writes.
2. Reuse `collectors/common.py` (`DATA`, `http_get`, `load_chokepoints`). Use chokepoint ids from
   `docs/data/chokepoints.json`; add a chokepoint there rather than hard-coding one.
3. Keep the previous file when the source fails or answers partially, and exit with a non-zero
   code so the run shows the failure. Never shrink a history because of one bad answer.
4. Make network access injectable (a `fetch=` argument, as in `portwatch.fetch_all`) so tests can
   run offline, and add `tests/test_<source>.py`.
5. Add a step to `.github/workflows/weekly.yml` with `continue-on-error: true` and an `id`, a row
   in the ARCHITECTURE.md tables, and the credit line in the README data licences.

Models in `analysis/` follow the same rules, read only `docs/data/`, and reuse `analysis/series.py`.

## Conventions

- Python 3.12, standard library first; add a dependency only when it saves real code.
- English everywhere: code, keys, file content, commit messages.
- Machine keys are short English snake_case (`cape_good_hope`, `attack`, `week`).
- Commit messages: a short imperative subject, then why the change is needed.
- Generated data files are written by the weekly run: do not edit them by hand in a pull request,
  except hand-curated inputs (`chokepoints.json`, `*_config.json`, `eia_series.json`,
  `dark_estimates.csv`), with the source of every number.

## Checks

```bash
pip install -r requirements.txt pytest pytest-cov ruff
ruff check .
pytest -q
```

Both run on every pull request. Tests must not touch the network.

## Pull requests

Keep each pull request to one change, fill in the template, and explain how you checked the
result (tests, a local run of the collector, a screenshot of the page). The CI of a pull request
from a fork runs without any secret, so a collector that needs one is tested on fixtures.
