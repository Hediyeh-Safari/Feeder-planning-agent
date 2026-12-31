"""Step 1: core, model checks, load flow, fixes, hosting capacity."""
import pytest

from fpa.engine import Feeder, StudyError
from fpa.studies.fixes import compare_fixes
from fpa.studies.hosting import hosting_capacity
from fpa.studies.loadflow import run_loadflow, validate_loadflow
from fpa.studies.model_qa import check_model


@pytest.mark.parametrize("net,tol,points", [("ieee13", 0.0015, 35), ("ieee123", 0.0006, 268)])
def test_matches_published_voltages(net, tol, points):
    r = validate_loadflow(net)
    assert r["points"] == points
    assert r["max_abs_error_pu"] <= tol
    assert r["source_kw"]["opendss"] == pytest.approx(r["source_kw"]["published"], rel=1e-3)
    assert r["losses_kw"]["opendss"] == pytest.approx(r["losses_kw"]["published"], rel=0.01)


def test_line_length_correction_is_what_closes_the_gap():
    assert validate_loadflow("ieee123", corrected=False)["max_abs_error_pu"] > 2 * validate_loadflow("ieee123")["max_abs_error_pu"]


@pytest.mark.parametrize("net", ["ieee13", "ieee123"])
def test_clean_models_pass_qa(net):
    assert check_model(net)["findings"] == []


@pytest.mark.parametrize("net,defect,check", [
    ("ieee13", "line.632633.enabled=no", "island"),
    ("ieee13", "load.645.bus1=645.1", "load_on_missing_phase"),
    ("ieee13", "load.675a.kv=4.8", "load_kv"),
    ("ieee13", "line.671680.length=100000", "line_length"),
    ("ieee13", "line.692675.bus2=675.2.1.3", "phase_swap"),
    ("ieee13", "new line.dup bus1=671 bus2=680 linecode=mtx601 length=1000 units=ft", "duplicate_branch"),
    ("ieee13", "new line.lp bus1=633 bus2=680 linecode=mtx601 length=1000 units=ft", "loop"),
    ("ieee13", "load.611.kvar=300", "load_pf"),
    ("ieee123", "line.sw7.enabled=yes", "loop"),
])
def test_qa_catches_injected_defects(net, defect, check):
    f = Feeder(net)
    f.cmd(defect)
    assert check in {x["check"] for x in check_model(net, f)["findings"]}


def test_missing_rating_is_reported_not_guessed():
    f = Feeder("ieee13")
    f.unrated.append("632633")
    r = check_model("ieee13", f)
    assert [x["check"] for x in r["findings"]] == ["missing_rating"]
    assert "632633" not in f.solve().loading


def test_load_scaling_keeps_power_factor():
    f = Feeder("ieee13")
    before = {x["id"]: x["pf"] for x in f.loads()}
    f.scale_load(1.3)
    after = {x["id"]: x["pf"] for x in f.loads()}
    assert after == pytest.approx(before, abs=1e-6)


def test_known_overloads():
    a = run_loadflow("ieee13")
    assert [v["element"] for v in a["violations"]] == ["xfm1"]
    b = run_loadflow("ieee123")
    assert {v["element"] for v in b["violations"]} == {"l115", "l3", "l7", "l10"}


def test_xfm1_overload_agrees_with_hand_calculation():
    # Phase A of XFM-1 carries 160 kW + j110 kvar at 0.994 pu on a 500/3 kVA unit
    kva = (160**2 + 110**2) ** 0.5
    assert run_loadflow("ieee13")["violations"][0]["value"] == pytest.approx(100 * kva / (500 / 3) / 0.994, rel=0.02)


def test_fixes_are_verified_by_resolving():
    r = compare_fixes("ieee123")
    pick = next(o for o in r["options"] if o["option"] == r["recommended"])
    assert pick["kind"] == "reconductor" and pick["clears_all"]
    assert pick["peak"]["losses_kw"] < r["options"][0]["peak"]["losses_kw"]


def test_no_false_recommendation_when_nothing_works():
    r = compare_fixes("ieee123", load_mult=1.3)
    assert r["recommended"] is None and "do not report this as solved" in r["note"]


def test_hosting_limit_is_the_edge():
    r = hosting_capacity("ieee13", ["675"])["rows"][0]
    limit = r["limit_by_criterion_kw"]["thermal"]
    from fpa.studies.hosting import _Case
    c = _Case("ieee13", "675", 0.35, 1.0, None)
    assert "thermal" not in c.breaks(limit - 15) and "thermal" in c.breaks(limit + 15)


def test_reverse_flow_limit_equals_minimum_load():
    s = Feeder("ieee13", 0.35).solve()
    r = hosting_capacity("ieee13", ["632"])["rows"][0]
    assert r["binding"] == "reverse_flow"
    assert r["hosting_kw"] == pytest.approx(s.source_kw, abs=30)


def test_displaced_feeder_refuses_to_answer():
    a = Feeder("ieee13")
    Feeder("ieee123")
    with pytest.raises(StudyError):
        a.solve()


@pytest.mark.parametrize("bad", [dict(network="ieee9"), dict(load_mult=0), dict(load_mult=9), dict(profile="nope")])
def test_bad_inputs_raise(bad):
    with pytest.raises(ValueError):
        run_loadflow(**bad)


def test_cli_prints_json_and_rejects_bad_bus(capsys):
    import json

    from fpa.cli import main
    assert main(["loadflow", "--network", "ieee123"]) == 0
    assert json.loads(capsys.readouterr().out)["violation_count"] == 4
    assert main(["hosting", "--buses", "634"]) == 2  # low-voltage bus


def test_hosting_on_123_bus_is_stronger_near_the_source():
    r = {x["bus"]: x["hosting_if_reverse_flow_allowed_kw"] for x in hosting_capacity("ieee123", ["149", "67", "66"])["rows"]}
    assert r["149"] > r["67"] > r["66"]


def test_every_medium_voltage_bus_can_be_studied():
    from fpa.studies.hosting import primary_buses
    assert len(primary_buses(Feeder("ieee13"))) == 13
    assert len(primary_buses(Feeder("ieee123"))) == 128


def test_single_phase_limit_agrees_with_hand_calculation():
    # Bus 2 is one 1/0 ACSR span (230 A) behind a stiff bus: about 230 A x 2.4 kV, plus its own 20 kW load at 35%
    r = hosting_capacity("ieee123", ["2"])["rows"][0]
    assert r["phases"] == "B" and r["limit_by_criterion_kw"]["thermal"] == pytest.approx(230 * 2.4, rel=0.06)
