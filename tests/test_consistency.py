"""Committed outputs agree with the inputs committed next to them.

Two workflows write docs/data (weekly collection, monthly trade flows). A model whose input was
rebuilt by the other workflow would otherwise show stale figures until its own next run.
"""
import json

import open_data
import simulator
from series import DATA


def test_simulator_exposure_matches_flow_map():
    flows = json.loads((DATA / "crude_flows.json").read_text(encoding="utf-8"))
    sim = json.loads((DATA / "simulator.json").read_text(encoding="utf-8"))
    assert sim["crude_exposure"] == simulator.exposure(flows)


def test_open_data_matches_its_inputs(tmp_path):
    out = tmp_path / "v1"
    open_data.build(out=out)
    for f in sorted(out.glob("*.csv")):
        committed = (DATA / "v1" / f.name).read_text(encoding="utf-8")
        assert f.read_text(encoding="utf-8") == committed, f"docs/data/v1/{f.name} is stale: run analysis/open_data.py"
