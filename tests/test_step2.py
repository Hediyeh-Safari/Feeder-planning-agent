"""Step 2: fault currents, protection settings, DER effect."""
import math

import pytest

from fpa.engine import Feeder
from fpa.studies.faults import fault_table, solve_fault, validate_faults
from fpa.studies.protection import INF, Scheme, der_impact, fuse_time, protection, relay_time, slow_clearing_options
from fpa.studies.replay import replay


@pytest.mark.parametrize("net,points,tol", [("ieee13", 209, 0.25), ("ieee123", 1508, 1.6)])
def test_matches_published_fault_currents(net, points, tol):
    r = validate_faults(net)
    assert r["points"] == points and r["max_abs_error_pct"] <= tol


def test_substation_fault_agrees_with_hand_calculation():
    # Source 0.7673+j4.7852 ohm at 115 kV, plus 5 MVA transformer 1% + j8%, referred to 4.16 kV
    k = (4.16 / 115) ** 2
    zb = 4.16**2 / 5
    z = abs(complex(0.7673 * k + 0.01 * zb, 4.7852 * k + 0.08 * zb))
    f = Feeder("ieee13", mode="fault")
    assert max(solve_fault(f, "650", "LLL", (1, 2, 3)).values()) == pytest.approx(4160 / math.sqrt(3) / z, rel=1e-3)


def test_line_to_line_is_root3_over_2_of_three_phase_at_the_substation():
    f = Feeder("ieee123", mode="fault")
    three = max(solve_fault(f, "150", "LLL", (1, 2, 3)).values())
    assert max(solve_fault(f, "150", "LL", (1, 2)).values()) == pytest.approx(three * math.sqrt(3) / 2, rel=2e-3)


def test_fault_table_rejects_unknown_bus():
    with pytest.raises(ValueError):
        fault_table("ieee13", ["999"])


def test_relay_curve_and_fuse_curve():
    assert relay_time(2, 1.0) == pytest.approx(19.61 / 3 + 0.491)
    assert relay_time(0.9, 1.0) == INF
    curve = ([2, 4], [300, 3])
    assert fuse_time(1.9, curve) == INF and fuse_time(2, curve) == 300 and fuse_time(4, curve) == 3


@pytest.mark.parametrize("net,slow", [("ieee13", 4), ("ieee123", 14)])
def test_scheme_is_coordinated_and_sees_bolted_faults(net, slow):
    s = Scheme(net)
    r = protection(net, s)
    c = r["checks"]
    assert c["reach_ok"] == c["coordinated"] == c["within_interrupting_rating"] == c["buses"]
    assert c["buses"] - c["clear_in_time"] == slow
    for d in r["devices"]:  # nothing operates on peak load
        if d["kind"] == "fuse":
            assert d["rating_a"] >= 1.5 * d["peak_a"]
        else:
            assert d["phase_pickup_a"] >= 2 * d["peak_a"] and d["ground_pickup_a"] >= 1.5 * d["standing_residual_a"] - 0.1


def test_two_reclosers_clear_every_slow_fault():
    o = slow_clearing_options("ieee123")["options"]
    assert len(o[0]["slow_buses"]) == 14 and o[-1]["slow_buses"] == []
    assert o[-1]["checks"]["coordinated"] == o[-1]["checks"]["buses"]


@pytest.mark.parametrize("case", [("ieee13", "611", "LG", (3,)), ("ieee13", "646", "LL", (2, 3)), ("ieee123", "114", "LG", (1,)), ("ieee123", "450", "LG", (1,))])
def test_operating_time_matches_opendss_time_simulation(case):
    r = replay(*case)
    assert r["opendss_s"] == pytest.approx(r["calculated_s"], abs=0.005)


def test_der_effects():
    r = {(x["bus"], x["kind"]): x for x in der_impact("ieee13", ["632", "675"])["rows"]}
    big = r[("632", "synchronous")]
    assert big["lost_reach"] and big["backfeed_trips"] and big["protection_kw"] < big["kw"]
    assert r[("675", "inverter")]["protection_kw"] == r[("675", "inverter")]["kw"]
    assert big["cut_pct"] > r[("632", "inverter")]["cut_pct"]


def test_tiny_der_changes_nothing():
    for x in der_impact("ieee123", ["67"], kw=1)["rows"]:
        assert x["cut_pct"] < 0.1 and not x["lost_reach"] and not x["backfeed_trips"]


def test_inverter_backfeed_agrees_with_hand_calculation():
    # A fault behind the feeder relay draws the inverter's whole 1.4 pu current through it
    x = der_impact("ieee13", ["632"], kw=3000, kinds=["inverter"])["rows"][0]
    amps = 1.4 * 3000 / (math.sqrt(3) * 4.16)
    assert x["backfeed_multiple"]["650632"] == pytest.approx(amps / 1190, rel=0.01)


def test_der_input_checks():
    with pytest.raises(ValueError):
        der_impact("ieee13", ["611"])
    with pytest.raises(ValueError):
        der_impact("ieee13", ["680"], kw=-5)
