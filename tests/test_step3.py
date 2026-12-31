"""Step 3: isolation, restoration, load transfer."""
import pytest

from fpa.studies.contingency import TRIPS, SwitchModel, load_sweep, plan_restoration, planned_transfer, switch_13


def test_sections_cover_the_whole_feeder_once():
    m = SwitchModel(1.0)
    assert sum(m.sections[s]["load_kw"] for s in TRIPS) == pytest.approx(3490)
    buses = [b for x in m.sections.values() for b in x["buses"]]
    assert len(buses) == len(set(buses))


@pytest.mark.parametrize("section", list(TRIPS))
@pytest.mark.parametrize("ext", [False, True])
def test_plan_never_feeds_the_fault_or_makes_a_loop(section, ext):
    m = SwitchModel(0.7, ext)
    r = plan_restoration(section, 0.7, ext, model=m)
    for x in r["sequence"][1:]:
        live, radial = m.live({k: k in x["closed"] for k in m.normal})
        assert radial and (section not in live or x["phase"] == "isolate" and x["energised_kw"] == 0)
    assert section not in r["sequence"][-1]["live"]
    assert not r["final_state"]["violations"]


def test_fault_in_s2_at_70_percent_is_fully_restored():
    r = plan_restoration("S2", 0.7)
    assert r["restored_fully"] and r["healthy_kw_restored"] == pytest.approx(997.5)
    assert r["sequence"][-1]["action"] == "Close SW7 (151-300)"


def test_power_balance_in_the_restored_state():
    # OpenDSS source power minus losses should be close to the load the section list says is served
    f = plan_restoration("S2", 0.7)["final_state"]
    assert f["source_kw"] - f["losses_kw"] == pytest.approx(f["energised_kw"], rel=0.02)


def test_peak_restoration_is_blocked_and_the_step1_rebuild_unblocks_it():
    r = plan_restoration("S2", 1.0)
    assert not r["restored_fully"] and r["healthy_kw_restored"] == pytest.approx(320)
    assert "l115" in {v["element"] for v in r["rejected_for_violations"][0]["violations"]}
    assert plan_restoration("S2", 1.0, rebuild=True)["restored_fully"]


def test_recloser_setting_becomes_too_low_between_70_and_80_percent():
    a, b = load_sweep("S2", (0.7, 0.8))
    assert a["protection_trips"] == [] and b["protection_trips"] == ["recloser 18-135"]


def test_transfer_without_outage():
    ok, peak = planned_transfer(0.7), planned_transfer(1.0)
    assert ok["acceptable"] and all(x["unserved_kw"] == 0 for x in ok["sequence"])
    assert ok["sequence"][1]["radial"] is False and not peak["acceptable"]


def test_13_bus_can_only_isolate():
    r = switch_13()
    assert r["total_kw"] == pytest.approx(3466) and r["rows"][1]["unserved_kw"] == pytest.approx(1013)


def test_unknown_section_is_rejected():
    with pytest.raises(ValueError):
        plan_restoration("S9")
