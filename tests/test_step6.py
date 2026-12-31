"""Step 6: event reconstruction on synthetic records."""
import datetime as dt
import json
import shutil

import pytest

from fpa.config import ROOT
from fpa.events import rebuild as R
from fpa.events.circuit import FaultBench, state
from fpa.events.synth import FOLDER, make_records
from fpa.studies.faults import fault_table
from fpa.studies.loadflow import run_loadflow


@pytest.fixture(scope="module", params=["ieee13", "ieee123"])
def run(request):
    r = R.rebuild(request.param, FOLDER)
    return request.param, r, R.compare(request.param, r, FOLDER)


def test_records_are_labelled_synthetic_and_repeatable(tmp_path):
    truth = make_records("ieee13", tmp_path)
    assert "SYNTHETIC" in truth["note"]
    for f in (tmp_path / "ieee13").iterdir():
        assert f.read_text() == (FOLDER / "ieee13" / f.name).read_text()


def test_rebuild_works_without_the_truth_file(tmp_path, run):
    net, r, _ = run
    shutil.copytree(FOLDER / net, tmp_path / net, ignore=shutil.ignore_patterns("truth.json"))
    assert R.rebuild(net, tmp_path) == r


def test_planted_data_problems_are_counted_exactly(run):
    rows = {x["item"]: (x["planted"], x["found"]) for x in run[2]["rows"]}
    for k in ("Repeated rows", "Missing seconds", "Frozen voltage, seconds", "Trips stored in kA", "Silent meters", "Meters at a wrong bus", "Fault type", "Fault at bus", "Dial in the field"):
        assert rows[k][0] == rows[k][1], k


def test_clock_is_right_within_its_own_uncertainty(run):
    net, r, _ = run
    true = json.loads((FOLDER / net / "truth.json").read_text())["clock_offset_s"]
    assert abs(r["clock"]["offset_s"] - true) <= r["clock"]["plus_minus_s"]


def test_timeline_is_in_order_and_true_bus_is_listed(run):
    t = [x["time"] for x in run[1]["timeline"]]
    assert t == sorted(t)
    assert run[2]["true_bus_on_list"]


def test_clean_scada_finds_repeats_gap_and_frozen_value():
    t = dt.datetime(2026, 1, 1)
    rows = [{"time": str(t + dt.timedelta(seconds=k)), "ia_a": "1", "ib_a": "1", "ic_a": "1", "kw": "5", "v_pu": "1.0" if k < 30 else str(1 + k / 1e4)} for k in range(60) if not 40 <= k < 45]
    out, found = R.clean_scada(rows[:3] + rows[2:])
    assert len(out) == 55
    assert {x["check"]: x["count"] for x in found} == {"Repeated rows": 1, "Missing data": 5, "Frozen reading": 30}


def test_bench_matches_the_fault_study():
    """Bolted fault next to the device: line current at the device equals the fault current of step 2."""
    b = FaultBench("ieee13", "650632", "rg60")
    i, _ = b.fault("671", "LLL", (1, 2, 3), 0)
    assert max(map(abs, i.values())) == pytest.approx(fault_table("ieee13", ["671"])["rows"][0]["lll_max_a"], rel=0.01)


def test_state_matches_load_flow_and_loses_the_right_load():
    assert state("ieee123", 0.7)["kw"] == pytest.approx(run_loadflow("ieee123", 0.7)["results"]["source_kw"], abs=0.5)
    s = state("ieee123", 0.7, ("sw4",))
    assert s["lost_kw"] > 0 and "76" not in s["live"] and "54" in s["live"]


def test_report_says_synthetic_and_matches_the_run(run):
    net, r, c = run
    md, page = (ROOT / "reports/events.md").read_text(), (ROOT / "docs/events.html").read_text()
    assert "synthetic" in md.lower() and "synthetic" in page.lower()
    assert f"| {r['fault']['candidates'][0]['bus']} | {r['fault']['candidates'][0]['ohm']} ohm |" in md
    assert f"off by {c['fault_start_error_s']} s" in md
