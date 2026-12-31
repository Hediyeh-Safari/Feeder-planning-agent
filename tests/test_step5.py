"""Step 5: Ontario connection assessment."""
import copy
import json
import re

import pytest

from fpa.config import ROOT
from fpa.studies import cia
from fpa.studies.loadflow import run_loadflow

APPS = {p.name[:3]: cia.load_application(p) for p in (ROOT / "examples/applications").glob("*.yaml")}


@pytest.mark.parametrize("kw,kv,want", [(12, 4.16, "micro"), (12.1, 4.16, "small"), (500, 4.16, "small"), (501, 4.16, "mid-sized"), (1000, 27.6, "small"), (1001, 27.6, "mid-sized"), (500, 15, "small"), (10000, 27.6, "mid-sized"), (10001, 27.6, "large")])
def test_size_class(kw, kv, want):
    assert cia.categorise(kw, kv) == want


def test_study_time_limits():
    assert [cia.study_days("small"), cia.study_days("small", upstream=True), cia.study_days("small", reinforcement=True)] == [60, 75, 90]
    assert [cia.study_days("mid-sized", upstream=u) for u in (False, True)] == [60, 75]
    assert [cia.study_days("large", upstream=u) for u in (False, True)] == [90, 105]


def test_every_rule_names_a_document_and_section():
    for k in cia.rules()["rules"]:
        c = cia.cite(k)
        assert c["rule"] and c["document"]
        if c["url"]:
            assert c["section"] and c["date"] and c["url"].startswith("https://")


def test_incomplete_application_is_returned_without_a_study():
    r = cia.assess(APPS["004"])
    assert r["outcome"] == "incomplete" and not r["checks"]
    assert "stamp" in r["summary"] and "Protection philosophy" in r["summary"]
    assert [d["date"] for d in r["dates"]] == ["2027-01-11", "2027-01-25", "2027-02-08"]


def test_battery_gets_conditions():
    r = cia.assess(APPS["002"])
    assert r["outcome"] == "conditions"
    s = {c["id"]: c["status"] for c in r["checks"]}
    assert s["charging"] == s["transfer_trip"] == s["monitoring"] == "condition" and s["voltage"] == "met"


def test_large_solar_fails_and_the_smaller_size_is_the_largest_that_passes():
    x = cia.Assessment(APPS["001"])
    bad = lambda kw: [c["id"] for c in x.checks(kw) if c["status"] == "not met"]  # noqa: E731
    assert bad(2500) == ["voltage", "whole_trip"]
    page = json.loads(re.search(r"const D=(\{.*?\});\nconst \$", (ROOT / "docs/cia.html").read_text(), re.S)[1].replace("<\\/", "</"))
    kw = page["runs"][0]["options"][-1]["kw"]
    assert not bad(kw) and bad(kw + 20)
    assert f"Up to {kw:,} kW passes" in (ROOT / "reports/cia.md").read_text()


def test_site_with_no_output_matches_the_plain_load_flow():
    m = cia.Site("ieee13", "675", (1, 2, 3), 1.0).measure(0, 1.0, 1)
    assert m["source_kw"] == pytest.approx(run_loadflow("ieee13")["results"]["source_kw"], abs=0.5)
    assert m["trip_pct"] < 0.01 and not m["over"]


def test_light_load_is_the_one_measured_in_step_4():
    o = json.loads(re.search(r"const D=(\{.*?\}),O=D\.o;", (ROOT / "docs/forecast.html").read_text(), re.S)[1].replace("<\\/", "</"))["o"]["minimum_load"]
    assert cia.rules()["minimum_load"] == {"solar": o["pv_above_half"], "any_time": o["any_hour"]}


def test_bad_requests_are_refused():
    a = copy.deepcopy(APPS["003"])
    a["phases"] = "ABC"  # bus 85 has phase C only
    with pytest.raises(ValueError, match="not a medium-voltage"):
        cia.Assessment(a)
