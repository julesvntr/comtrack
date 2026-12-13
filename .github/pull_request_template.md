## What and why

<!-- One change per pull request. Link the issue it closes: Closes #... -->

## How it was checked

<!-- Tests added or updated, local run of the collector or model, screenshot of the page. -->

## Checklist

- [ ] `ruff check .` and `pytest -q` pass locally
- [ ] Any new data source is free, its licence allows redistribution, and it is credited in the README
- [ ] Only aggregates are written (no positions, names or identifiers of individual vessels)
- [ ] Generated files in `docs/data/` are not edited by hand (except curated inputs, with sources)
- [ ] ARCHITECTURE.md is updated if a file, step or convention changed
