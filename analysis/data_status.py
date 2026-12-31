"""Data status: for every collector and model, did the last run work and how fresh is the data.

Runs as the last step before the data commit of each scheduled workflow (weekly.yml, trade.yml).
GitHub passes the outcome of every earlier step in STEPS (toJSON(steps)): each step has
continue-on-error, so a failed collector keeps last week's file and the run goes on. This script
turns those outcomes into a public record, docs/data/status/<workflow>.json, read by
docs/status.html:

  last run      outcome of the step in the latest run (success, failure, skipped)
  last success  when the step last worked; kept across runs, so a failure shows how old the data is
  observed      date of the latest observation in the step's output file, read from the data itself
  status        failed (last run failed, previous file kept), late (the latest observation is older
                than the source's normal publication lag allows) or ok

The freshness check catches what an outcome cannot: a collector that exits cleanly but gets nothing
new, because a source stopped updating or an optional key is missing. Thresholds (max_age_days) are
the source's usual publication lag plus one weekly cycle, so a page viewed the day before the next
run is not flagged by mistake.

The weekly file also carries "transits": the last day of tanker transits, the age beyond which they count as
paused (series.PAUSE_DAYS) and whether the source had announced it. Every page that shows transits reads it.
While an announced pause lasts, an unreachable PortWatch is still recorded as failed here but named in the
step output expected_failure, so that the workflow does not end red every Monday.

Without STEPS (a local run) outcomes are left as they were and only freshness is recomputed.
Reads docs/data/ and the environment, writes docs/data/status/. Standard library only.
"""
import csv
import json
import os
from calendar import monthrange
from datetime import UTC, date, datetime

from series import DATA, PAUSE_DAYS, pause_announced, transits_paused

OUT = DATA / "status"
SILENT_DAYS = 180   # an unreachable PortWatch is excused this long after its last day: past that, its address has probably changed
HISTORY = 12  # outcomes kept per step
RUNS = 26  # runs kept per workflow


def last_csv(name, column):
    with (DATA / name).open(newline="", encoding="utf-8") as f:
        vals = [r[column] for r in csv.DictReader(f) if r.get(column)]
    return max(vals) if vals else None


def load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def last_points(name):
    """The oldest of the last points: one series that stopped is not hidden by the others."""
    return min(s["points"][-1][0] for s in load(name)["series"] if s.get("points"))


def last_gfw():
    return max(m["month"] for a in load("gfw_sar.json")["areas"].values() for m in a["months"])


def generated(name, key="generated_at"):
    return load(name)[key][:10]


def end_of(observed):
    """Last calendar day covered by an observation label: 2024 -> 31 Dec, 2026-10 -> 31 Oct."""
    if observed is None:
        return None
    s = str(observed)
    if len(s) == 4:
        return date(int(s), 12, 31)
    if len(s) == 7:
        y, m = int(s[:4]), int(s[5:])
        return date(y, m, monthrange(y, m)[1])
    return date.fromisoformat(s[:10])


def week_label(monday):
    """GDELT daily history is keyed by the Monday of each week; the week runs to Sunday."""
    return None if monday is None else date.fromordinal(date.fromisoformat(monday).toordinal() + 6).isoformat()


# One entry per workflow step, keyed by the step id in the workflow file. kind: collector (calls a
# source) or model (reads docs/data only). observed: latest observation in the output, None for
# models. max_age_days: usual lag of the source plus one weekly cycle.
STEPS = {
    "weekly": [
        dict(id="eia", kind="collector", label="Weekly prices, stocks, SPR and production", script="collectors/eia.py",
             sources=["eia"], output="eia.json", cadence="weekly (WPSR, Wednesday)", max_age_days=18,
             observed=lambda: last_points("eia.json")),
        dict(id="fed_h10", kind="collector", label="Broad dollar index", script="collectors/fed_h10.py",
             sources=["fed_h10"], output="usd_broad.json", cadence="daily, H.10 released weekly (Monday)", max_age_days=18,
             observed=lambda: last_points("usd_broad.json")),
        dict(id="prices", kind="collector", label="Daily Brent and WTI closes", script="collectors/prices_daily.py",
             sources=["eia"], output="prices_daily.csv", cadence="daily, published weekly", max_age_days=14,
             observed=lambda: last_csv("prices_daily.csv", "date")),
        dict(id="refined", kind="collector", label="Refined product prices, stocks and demand", script="collectors/refined.py",
             sources=["eia"], output="refined_daily.csv", cadence="daily prices, weekly stocks", max_age_days=14,
             observed=lambda: last_csv("refined_daily.csv", "date")),
        dict(id="portwatch", kind="collector", label="Daily tanker transits, seven chokepoints", script="collectors/portwatch.py",
             sources=["portwatch"], output="portwatch.csv", cadence="daily, published weekly (Tuesday)", max_age_days=18,
             observed=lambda: last_csv("portwatch.csv", "date")),
        dict(id="gdelt", kind="collector", label="Incidents and news near the chokepoints", script="collectors/gdelt.py",
             sources=["gdelt"], output="gdelt.json", cadence="every 15 minutes, read weekly", max_age_days=10,
             observed=lambda: load("gdelt.json")["period"]["end"]),
        dict(id="gdelt_daily", kind="collector", label="Incident history for the stress index", script="collectors/gdelt_daily.py",
             sources=["gdelt"], output="gdelt_daily_history.csv", cadence="daily files, read weekly", max_age_days=10,
             observed=lambda: week_label(last_csv("gdelt_daily_history.csv", "week"))),
        dict(id="ais", kind="collector", label="Terrestrial AIS sample (15-minute capture)", script="collectors/ais.py",
             sources=["openwaters_ais"], output="history.csv", cadence="live stream, sampled weekly", max_age_days=9,
             observed=lambda: last_csv("history.csv", "date")),
        dict(id="sar", kind="collector", label="Ships seen by radar, Hormuz and Bab el-Mandeb", script="collectors/sentinel1.py",
             sources=["sentinel1"], output="sar_history.csv", cadence="satellite pass every 6 to 12 days", max_age_days=21,
             observed=lambda: last_csv("sar_history.csv", "date")),
        dict(id="gfw", kind="collector", label="Radar detections without AIS", script="collectors/gfw_sar.py",
             sources=["gfw"], output="gfw_sar.json", cadence="monthly", max_age_days=50,
             observed=last_gfw),
        dict(id="analysis", kind="model", label="Hormuz transits against Brent", script="analysis/hormuz_brent.py",
             sources=[], output="analysis.json", cadence="weekly", observed=None),
        dict(id="stress", kind="model", label="Chokepoint Stress Index", script="analysis/stress_index.py",
             sources=[], output="stress_index.json", cadence="weekly", observed=None),
        dict(id="premium", kind="model", label="Geopolitical risk premium", script="analysis/risk_premium.py",
             sources=[], output="risk_premium.json", cadence="weekly", observed=None),
        dict(id="backtest", kind="model", label="Backtest of the index and the premium", script="analysis/backtest.py",
             sources=[], output="backtest.json", cadence="weekly", observed=None),
        dict(id="refined_margins", kind="model", label="Refining margins and inventory model", script="analysis/refined_margins.py",
             sources=[], output="refined.json", cadence="weekly", observed=None),
        dict(id="dark", kind="model", label="Visible against estimated traffic", script="analysis/dark_traffic.py",
             sources=[], output="dark_traffic.json", cadence="weekly", observed=None),
        dict(id="simulator", kind="model", label="Closure simulator baselines", script="analysis/simulator.py",
             sources=[], output="simulator.json", cadence="weekly", observed=None),
        dict(id="brief", kind="model", label="Weekly brief and RSS", script="analysis/weekly_brief.py",
             sources=[], output="briefs/index.json", cadence="weekly", observed=None),
        dict(id="og", kind="model", label="Social preview card", script="analysis/og_image.py",
             sources=[], output="../og.png", cadence="weekly", observed=None),
        dict(id="site_data", kind="model", label="Light files for the map pages", script="analysis/site_data.py",
             sources=[], output="portwatch_recent.csv", cadence="weekly", observed=None),
        dict(id="open_data", kind="model", label="Open data catalogue (v1)", script="analysis/open_data.py",
             sources=[], output="v1/datapackage.json", cadence="weekly", observed=None),
    ],
    "trade": [
        dict(id="baci", kind="collector", label="Country-to-country crude trade (annual)", script="collectors/baci.py",
             sources=["cepii_baci"], output="crude_trade.csv", cadence="yearly release (January), two-year lag", max_age_days=800,
             observed=lambda: last_csv("crude_trade.csv", "year")),
        dict(id="eia_imports", kind="collector", label="U.S. crude imports by origin (monthly)", script="collectors/eia_imports.py",
             sources=["eia"], output="us_crude_imports.csv", cadence="monthly, two to three-month lag", max_age_days=110,
             observed=lambda: last_csv("us_crude_imports.csv", "period")),
        dict(id="comtrade", kind="collector", label="Monthly crude imports by origin", script="collectors/comtrade.py",
             sources=["un_comtrade"], output="crude_trade_monthly.csv", cadence="monthly, reporters file late", max_age_days=120,
             observed=lambda: last_csv("crude_trade_monthly.csv", "period")),
        dict(id="flows", kind="model", label="Crude flow map (routes, chokepoint volumes)", script="analysis/crude_flows.py",
             sources=[], output="crude_flows.json", cadence="monthly", observed=None),
        dict(id="simulator", kind="model", label="Simulator exposure, rebuilt on the new flow map", script="analysis/simulator.py",
             sources=[], output="simulator.json", cadence="monthly", observed=None),
        dict(id="open_data", kind="model", label="Open data catalogue, rebuilt on the new flow map", script="analysis/open_data.py",
             sources=[], output="v1/datapackage.json", cadence="monthly", observed=None),
    ],
}
SCHEDULE = {"weekly": "Mondays 06:00 UTC", "trade": "3rd of each month, 07:00 UTC"}
OVERDUE_DAYS = {"weekly": 8, "trade": 33}  # the page flags a workflow that has not run for this long


def observe(step):
    if step["observed"] is None:
        return None
    try:
        return step["observed"]()
    except (OSError, KeyError, ValueError, IndexError, TypeError):
        return None


def classify(outcome, observed_end, max_age, today):
    """failed beats late beats ok. A step never run yet with data in place is judged on freshness."""
    if outcome == "failure":
        return "failed"
    if observed_end is not None and max_age is not None and (today - observed_end).days > max_age:
        return "late"
    if outcome is None and observed_end is None:
        return "unknown"
    return "ok"


def transits_block(steps, today):
    """What the pages need to say that transits have stopped; announced only if the source answered with nothing new."""
    pw = next(s for s in steps if s["id"] == "portwatch")
    last = pw["observed_end"]
    return {"last_day": last, "pause_days": PAUSE_DAYS,
            "announced": pw["last_outcome"] == "success" and transits_paused(last, today) and pause_announced(last)}


def expected_failure(doc, today):
    """Id of a failed step that must not turn the run red: PortWatch, once its announced pause has begun."""
    last = (doc.get("transits") or {}).get("last_day")
    failed = (doc.get("last_run") or {}).get("failed") or []
    if "portwatch" not in failed or not transits_paused(last, today) or not pause_announced(last):
        return ""
    return "portwatch" if (today - date.fromisoformat(last)).days <= SILENT_DAYS else ""


def build(workflow, steps_ctx=None, previous=None, now=None, run_url=None, event=None):
    """steps_ctx: GitHub steps context ({id: {"outcome": ...}}) or None for a local run."""
    now = now or datetime.now(UTC)
    stamp = now.isoformat(timespec="seconds")
    prev = {s["id"]: s for s in (previous or {}).get("steps", [])}
    out_steps, failed = [], []
    for st in STEPS[workflow]:
        old = prev.get(st["id"], {})
        outcome = (steps_ctx or {}).get(st["id"], {}).get("outcome") if steps_ctx is not None else None
        history = list(old.get("history", []))
        last_run, last_outcome, last_success = old.get("last_run"), old.get("last_outcome"), old.get("last_success")
        if outcome:
            last_run, last_outcome = stamp, outcome
            history = (history + [outcome])[-HISTORY:]
            if outcome == "success":
                last_success = stamp
            elif outcome == "failure":
                failed.append(st["id"])
        observed = observe(st)
        end = end_of(observed)
        if end and end > now.date():  # a month or year still in progress
            end = now.date()
        max_age = st.get("max_age_days")
        out_steps.append({
            "id": st["id"], "kind": st["kind"], "label": st["label"], "script": st["script"], "sources": st["sources"],
            "output": st["output"], "cadence": st["cadence"], "max_age_days": max_age,
            "observed": observed, "observed_end": end.isoformat() if end else None,
            "age_days": (now.date() - end).days if end else None,
            "last_run": last_run, "last_outcome": last_outcome, "last_success": last_success, "history": history,
            "status": classify(last_outcome, end, max_age, now.date()),
        })
    runs = list((previous or {}).get("runs", []))
    if steps_ctx is not None:
        runs = (runs + [{"at": stamp, "url": run_url, "event": event, "failed": failed,
                         "steps": sum(1 for s in out_steps if s["last_run"] == stamp)}])[-RUNS:]
    doc = {
        "workflow": workflow, "schedule": SCHEDULE[workflow], "overdue_days": OVERDUE_DAYS[workflow],
        "generated_at": stamp, "last_run": runs[-1] if runs else None,
        "summary": {k: sum(1 for s in out_steps if s["status"] == k) for k in ("ok", "late", "failed", "unknown")},
        "steps": out_steps, "runs": runs,
    }
    if workflow == "weekly":
        doc["transits"] = transits_block(out_steps, now.date())
    return doc


def main():
    workflow = os.environ.get("STATUS_WORKFLOW", "weekly")
    raw = os.environ.get("STEPS")
    steps_ctx = json.loads(raw) if raw else None
    path = OUT / f"{workflow}.json"
    previous = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    doc = build(workflow, steps_ctx, previous, run_url=os.environ.get("RUN_URL"), event=os.environ.get("RUN_EVENT"))
    OUT.mkdir(exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for s in doc["steps"]:
        print(f"[data_status] {s['id']}: {s['status']}, last run {s['last_outcome']}, observed {s['observed']}")
    print(f"[data_status] {workflow}: {doc['summary']}")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write(f"expected_failure={expected_failure(doc, datetime.now(UTC).date())}\n")


if __name__ == "__main__":
    main()
