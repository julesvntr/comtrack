"""What the weekly run and the pages do when IMF PortWatch stops publishing.

The case of early 2027: transits end on Sunday 3 January, the other sources go on, today is Monday 15 February.
Everything runs on temporary copies, with the date passed in or patched."""
import csv
import json
import os
import re
import shutil
import subprocess
from datetime import UTC, date, datetime, timedelta

import pytest

import backtest
import crude_flows
import dark_traffic
import data_status as ds
import og_image
import portwatch
import series
import stress_index
import weekly_brief as wb

SITE = series.DATA.parent
LAST, TODAY = date(2027, 1, 3), date(2027, 2, 15)
NOW = datetime(2027, 2, 15, 7, tzinfo=UTC)
OK = {s["id"]: {"outcome": "success"} for s in ds.STEPS["weekly"]}


def frozen(monkeypatch, last=LAST):
    monkeypatch.setattr(ds, "observe", lambda s: last.isoformat() if s["id"] == "portwatch" else "2027-02-12" if s["observed"] else None)


# ------------------------------------------------------------------ the rule

def test_rule_is_more_than_21_days():
    assert not series.transits_paused(LAST, LAST + timedelta(days=21))
    assert series.transits_paused(LAST.isoformat(), LAST + timedelta(days=22))
    assert not series.transits_paused(None, TODAY)


def test_committed_transits_are_not_paused_when_the_rule_is_added():
    assert not series.transits_paused("2026-12-13", date(2026, 12, 22))


def test_announced_window():
    assert series.pause_announced(LAST.isoformat()) and series.pause_announced("2026-12-13")
    assert not series.pause_announced("2026-12-06") and not series.pause_announced("2027-04-01")


# ------------------------------------------------------------------ collector and status

def test_collector_accepts_a_source_with_nothing_new(tmp_path, monkeypatch):
    shutil.copy(portwatch.DATA / "chokepoints.json", tmp_path / "chokepoints.json")
    body = "date,chokepoint,n_tanker,capacity_tanker,n_total\r\n2027-01-03,hormuz,2,5,4\r\n"
    (tmp_path / "portwatch.csv").write_text(body, newline="")
    monkeypatch.setattr(portwatch, "DATA", tmp_path)
    monkeypatch.setattr(portwatch, "fetch_all", lambda ids, since=None: [
        {"date": "2027-01-03", "portid": "chokepoint6", "n_tanker": 2, "capacity_tanker": 5, "n_total": 4}])
    portwatch.main()
    assert (tmp_path / "portwatch.csv").read_bytes().decode() == body


def test_status_is_late_and_names_the_announced_pause(monkeypatch):
    frozen(monkeypatch)
    doc = ds.build("weekly", OK, None, now=NOW)
    assert next(s for s in doc["steps"] if s["id"] == "portwatch")["status"] == "late"
    assert doc["transits"] == {"last_day": "2027-01-03", "pause_days": 21, "announced": True}
    assert ds.expected_failure(doc, TODAY) == ""
    assert "transits" not in ds.build("trade", None, None, now=NOW)


def test_cause_is_not_claimed_without_evidence(monkeypatch):
    frozen(monkeypatch)
    down = ds.build("weekly", OK | {"portwatch": {"outcome": "failure"}}, None, now=NOW)
    assert down["transits"]["announced"] is False            # no answer: the source may have resumed
    early = ds.build("weekly", OK, None, now=datetime(2027, 1, 18, 7, tzinfo=UTC))
    assert early["transits"]["announced"] is False           # one missed Tuesday is not a pause
    frozen(monkeypatch, date(2027, 6, 6))
    assert ds.build("weekly", OK, None, now=datetime(2027, 8, 2, 7, tzinfo=UTC))["transits"]["announced"] is False


def test_unreachable_source_is_expected_only_during_the_announced_pause(monkeypatch):
    ctx = OK | {"portwatch": {"outcome": "failure"}}
    frozen(monkeypatch)
    doc = ds.build("weekly", ctx, None, now=NOW)
    assert doc["last_run"]["failed"] == ["portwatch"] and ds.expected_failure(doc, TODAY) == "portwatch"
    assert ds.expected_failure(doc, LAST + timedelta(days=15)) == ""
    assert ds.expected_failure(doc, LAST + timedelta(days=180)) == "portwatch"
    assert ds.expected_failure(doc, LAST + timedelta(days=181)) == ""         # by then the address has probably changed
    frozen(monkeypatch, date(2027, 6, 6))
    assert ds.expected_failure(ds.build("weekly", ctx, None, now=datetime(2027, 8, 2, 7, tzinfo=UTC)), date(2027, 8, 2)) == ""


@pytest.mark.skipif(shutil.which("jq") is None or shutil.which("bash") is None, reason="jq or bash not installed")
@pytest.mark.parametrize("failed,expected,code", [
    (["portwatch"], "portwatch", 0), (["portwatch"], "", 1), (["portwatch", "eia"], "portwatch", 1)])
def test_last_step_of_the_workflow(failed, expected, code):
    text = (SITE.parent / ".github" / "workflows" / "weekly.yml").read_text(encoding="utf-8")
    block = text.split("- name: Report a failed collector", 1)[1].split("run: |\n", 1)[1].split("\n\n", 1)[0]
    script = "\n".join(line[10:] for line in block.splitlines())
    steps = {k: {"outcome": "failure" if k in failed else "success"} for k in ("eia", "portwatch")}
    r = subprocess.run(["bash", "-e", "-c", script], env={"PATH": os.environ["PATH"], "STEPS": json.dumps(steps), "EXPECTED": expected},
                       capture_output=True, text=True)
    assert r.returncode == code, r.stdout + r.stderr
    assert ("eia" in r.stdout) == ("eia" in failed)


# ------------------------------------------------------------------ weekly brief

@pytest.fixture
def briefs(tmp_path, monkeypatch):
    """Brief outputs in a temporary folder, and main() run on a given day."""
    monkeypatch.setattr(wb, "OUT_JSON", tmp_path / "json")
    monkeypatch.setattr(wb, "OUT_HTML", tmp_path / "html")
    inp = wb.load_inputs()
    w = max(inp["csi"])
    monkeypatch.setattr(wb, "load_inputs", lambda: inp)

    def run(days_after_the_week, *args):
        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime(w.year, w.month, w.day, 7, tzinfo=UTC) + timedelta(days=6 + days_after_the_week)
        monkeypatch.setattr(wb, "datetime", Clock)
        assert wb.main(list(args)) == 0
        f = tmp_path / "json" / f"{w}.json"
        return f.read_text(encoding="utf-8") if f.exists() else None
    return run


def test_brief_is_not_rewritten_once_no_newer_week_comes(briefs):
    first = briefs(8)                       # the usual Monday, eight days after the week ends
    assert first and briefs(9) != first     # a second run the same week still completes it
    done = briefs(8)
    for late in (15, 22, 43):
        assert briefs(late) == done


def test_no_brief_on_a_week_older_than_the_rule(briefs):
    assert briefs(43) is None
    assert briefs(15) is not None           # late but within the rule: a run was missed
    assert briefs(43, "--backfill", "1")    # asked for by hand


def test_briefs_wait_for_the_new_counts_to_be_compared(briefs):
    inp = wb.load_inputs()
    assert wb.resumption_to_compare(inp["transits"]["hormuz"]) is None      # no gap in the published history
    weeks = sorted(inp["transits"]["hormuz"])
    for s in inp["transits"].values():
        for w in weeks[-7:-2]:
            s.pop(w, None)
    assert wb.resumption_to_compare(inp["transits"]["hormuz"]) == weeks[-2]
    assert wb.resumption_to_compare(inp["transits"]["hormuz"], (weeks[-2].isoformat(),)) is None
    assert briefs(8) is None                                                 # on time, but not compared yet
    assert briefs(8, "--backfill", "1")


def test_first_brief_after_a_gap_does_not_claim_a_steady_index():
    c = {"value": 41.0, "chg_1w": None, "regime": "severe", "percentile": 50, "top": [], "top_share": 0}
    assert wb.csi_bullet(c) == "The Chokepoint Stress Index stands at 41.0 (severe), with no reading the week before."
    assert wb.title_for(c, None, []) == "Stress index at 41.0"


def test_only_the_latest_brief_page_carries_the_notice():
    pages = {p.name: "data-pause" in p.read_text(encoding="utf-8") for p in (SITE / "brief").glob("*.html")}
    assert pages.pop("index.html") and not any(pages.values())


# ------------------------------------------------------------------ models

def test_index_change_is_empty_after_a_gap():
    cfg = stress_index.load_config()
    transits = stress_index.load_transits()
    weeks = sorted(transits["hormuz"])
    cut = {cp: {w: v for w, v in s.items() if not weeks[-5] < w < weeks[-1]} for cp, s in transits.items()}
    out = stress_index.build(cut, {}, stress_index.load_brent(), cfg)["latest"]
    assert out["chg_1w"] is None and out["chg_4w"] is not None


def test_dark_share_keeps_the_window_it_was_measured_on():
    def e(end, share):
        return {"kind": "transit estimate", "period_end": end, "implied_per_day": 9.0, "dark_share": share, "source": "x"}
    s = dark_traffic.summarize([e("2026-12-20", 0.9), e("2027-04-10", None)])
    assert s["window_end"] == "2027-04-10" and s["share_window_end"] == "2026-12-20"
    assert s["dark_share_min"] == s["dark_share_max"] == 0.9
    assert dark_traffic.summarize([e("2027-04-10", None)])["share_window_end"] is None


def test_red_sea_share_is_carried_forward():
    shares = {"2026-12": 0.47, "2026-11": 0.5}
    assert crude_flows.share_at(shares, "2026-11") == 0.5
    assert crude_flows.share_at(shares, "2027-03") == 0.47      # not 1.0, which would send every ship back
    assert crude_flows.share_at({}, "2027-03") == 1.0


def test_red_sea_share_ignores_a_month_barely_covered(tmp_path):
    with (tmp_path / "p.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "chokepoint", "n_tanker"])
        w.writerows([f"2022-06-{k:02d}", "bab_el_mandeb", 40] for k in range(1, 31))
        w.writerows([f"2026-12-{k:02d}", "bab_el_mandeb", 20] for k in range(1, 32))
        w.writerows([f"2027-01-{k:02d}", "bab_el_mandeb", 38] for k in range(1, 4))
    assert crude_flows.red_sea_share(tmp_path / "p.csv", monthly=True) == {"2022-06": 1.0, "2026-12": 0.5}


def test_backtest_compares_strategies_over_the_same_weeks():
    prices, csi = backtest.load_prices(), backtest.load_csi()
    cut = {w: v for w, v in csi.items() if w < max(csi) - timedelta(weeks=10)}
    rt, pub = backtest.realtime_premium()
    rows = backtest.build_panel(prices, cut, rt, pub)
    assert max(r["d"] for r in rows) > max(r["d"] for r in rows if r.get("csi") is not None)
    out = backtest.build(prices, cut, (rt, pub))
    assert len({(c[0][0], c[-1][0]) for c in out["curves"].values()}) == 1


def test_card_dates_its_week_and_says_when_transits_stop(tmp_path, monkeypatch):
    (tmp_path / "transits_weekly.json").write_text(json.dumps(
        {"weeks": ["2026-12-28"], "chokepoints": {"hormuz": {"transits": [12], "normal": [224.0]}}}))
    (tmp_path / "portwatch.csv").write_text("date,chokepoint,n_tanker\n2026-12-27,hormuz,1\n2027-01-03,hormuz,2\n")
    monkeypatch.setattr(og_image, "DATA", tmp_path)
    monkeypatch.setattr(og_image, "OUT", tmp_path / "og.png")
    monkeypatch.setattr(og_image, "ROOT", tmp_path)
    assert og_image.headline() == "AIS saw 12 tankers cross Hormuz in the week of 28 December. A normal week is 224."
    drawn = []
    text = og_image.ImageDraw.ImageDraw.text
    monkeypatch.setattr(og_image.ImageDraw.ImageDraw, "text", lambda self, xy, t, **k: drawn.append(t) or text(self, xy, t, **k))
    monkeypatch.setattr(og_image, "transits_paused", lambda last: series.transits_paused(last, TODAY))
    og_image.main()
    assert any("IMF PortWatch transits stop on 3 Jan 2027." in t for t in drawn)


# ------------------------------------------------------------------ pages

PAGES = ["index.html", "map.html", "stress.html", "dark.html", "analyse.html", "radar.html", "status.html", "brief/index.html"]


def test_pages_that_show_transits_carry_a_hidden_notice():
    for page in PAGES:
        tags = re.findall(r"<p [^>]*data-pause=[^>]*>", (SITE / page).read_text(encoding="utf-8"))
        assert len(tags) == 1 and tags[0].endswith(" hidden>"), page


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_notice_follows_the_rule_on_the_reader_s_date():
    js = (SITE / "assets" / "site.js").read_text(encoding="utf-8")
    func = re.search(r"^function transitPause\(.*?^}$", js, flags=re.S | re.M)[0]
    today = json.loads((SITE / "data" / "status" / "weekly.json").read_text(encoding="utf-8"))["transits"]
    assert today["pause_days"] == series.PAUSE_DAYS
    t = {"last_day": "2027-01-03", "pause_days": series.PAUSE_DAYS, "announced": True}
    cases = [(today | {"last_day": "2026-12-13"}, "2026-12-22T12:00:00Z"), (t, "2027-01-24T23:59:00Z"), (t, "2027-01-25T00:00:00Z"),
             (t | {"announced": False}, "2027-02-15T12:00:00Z"), (None, "2027-02-15T12:00:00Z")]
    script = f"{func}\nconsole.log(JSON.stringify({json.dumps(cases)}.map(([t, d]) => transitPause(t, Date.parse(d)))))"
    out = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)
    assert out[0] is out[1] is out[4] is None
    assert out[2] == "IMF PortWatch has suspended its updates while it changes AIS provider; transit counts stop on 3 January 2027."
    assert out[3] == "No new data has come from IMF PortWatch for more than 21 days; transit counts stop on 3 January 2027."
