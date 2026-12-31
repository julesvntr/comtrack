import json
import re
from datetime import UTC, date, datetime
from pathlib import Path

import data_status as ds

ROOT = Path(__file__).resolve().parent.parent
NOW = datetime(2026, 12, 14, 7, 0, tzinfo=UTC)


def workflow_ids(name):
    text = (ROOT / ".github" / "workflows" / f"{name}.yml").read_text(encoding="utf-8")
    return re.findall(r"^\s+id: (\w+)$", text, flags=re.M)


def test_every_workflow_step_is_registered():
    """A step added to a workflow without a status entry would fail silently on the status page."""
    for wf, steps in ds.STEPS.items():
        ids = {s["id"] for s in steps}
        in_file = set(workflow_ids(wf)) - {"status", "pack", "commit", "release"}
        assert ids == in_file, wf


def test_sources_and_outputs_exist():
    sources = json.loads((ds.DATA / "sources.json").read_text(encoding="utf-8"))["sources"]
    for steps in ds.STEPS.values():
        for s in steps:
            assert set(s["sources"]) <= set(sources), s["id"]
            assert (ds.DATA / s["output"]).exists(), s["output"]
            assert (ROOT / s["script"]).exists(), s["script"]
            if s["kind"] == "collector":
                assert s["max_age_days"] > 0 and s["observed"] is not None


def test_observed_dates_read_from_committed_data():
    for steps in ds.STEPS.values():
        for s in steps:
            if s["kind"] == "collector":
                assert ds.end_of(ds.observe(s)) is not None, s["id"]


def test_end_of_labels():
    assert ds.end_of("2024") == date(2024, 12, 31)
    assert ds.end_of("2026-02") == date(2026, 2, 28)
    assert ds.end_of("2026-12-04") == date(2026, 12, 4)
    assert ds.week_label("2026-11-30") == "2026-12-06"


def test_classify():
    today = date(2026, 12, 14)
    assert ds.classify("failure", today, 10, today) == "failed"
    assert ds.classify("success", date(2026, 11, 1), 10, today) == "late"
    assert ds.classify("success", date(2026, 12, 10), 10, today) == "ok"
    assert ds.classify(None, None, None, today) == "unknown"


def test_failure_keeps_last_success_and_counts_runs():
    ctx = {s["id"]: {"outcome": "success"} for s in ds.STEPS["weekly"]}
    first = ds.build("weekly", ctx, None, now=NOW, run_url="u1", event="schedule")
    assert first["summary"]["failed"] == 0
    later = datetime(2026, 12, 21, 7, 0, tzinfo=UTC)
    ctx["portwatch"] = {"outcome": "failure"}
    second = ds.build("weekly", ctx, first, now=later, run_url="u2", event="schedule")
    pw = next(s for s in second["steps"] if s["id"] == "portwatch")
    assert pw["status"] == "failed"
    assert pw["last_success"] == NOW.isoformat(timespec="seconds")
    assert pw["history"] == ["success", "failure"]
    assert second["runs"][-1]["failed"] == ["portwatch"]
    assert len(second["runs"]) == 2


def test_local_run_keeps_outcomes():
    ctx = {s["id"]: {"outcome": "failure"} for s in ds.STEPS["trade"]}
    first = ds.build("trade", ctx, None, now=NOW)
    again = ds.build("trade", None, first, now=NOW)
    assert all(s["last_outcome"] == "failure" for s in again["steps"])
    assert again["runs"] == first["runs"]


def test_unrun_step_in_context_is_left_alone():
    """trade.yml steps are absent from the weekly context and vice versa."""
    out = ds.build("weekly", {"eia": {"outcome": "success"}}, None, now=NOW)
    gfw = next(s for s in out["steps"] if s["id"] == "gfw")
    assert gfw["last_run"] is None and gfw["history"] == []


def test_a_series_that_stopped_is_not_hidden_by_the_others(monkeypatch):
    doc = {"series": [{"points": [["2026-12-18", 1]]}, {"points": [["2026-11-20", 1]]}, {"error": "timed out"}]}
    monkeypatch.setattr(ds, "load", lambda name: doc)
    assert ds.last_points("eia.json") == "2026-11-20"
