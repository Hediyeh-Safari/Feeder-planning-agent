"""Hosting capacity: the largest DER at a bus before a criterion is broken, found by re-solving the feeder."""
from __future__ import annotations

from ..config import criteria, voltage_band
from ..engine import Feeder
from .loadflow import violations

STEP_KW, MAX_KW, RESOLUTION_KW = 250, 6000, 10
WORSE_PU, WORSE_PCT = 0.002, 1.0  # smaller changes to an existing violation are treated as solver and tap noise


def _primary_3ph(f):
    return [b for b, p in f.bus_phases().items()
            if {1, 2, 3} <= set(p) and f.base_kv_ln(b) > 1 and b not in ("sourcebus", "650", "150")]


class _Case:
    """One load level with a resizable DER at one bus."""

    def __init__(self, network, bus, mult, pf, profile):
        self.f, self.bus, self.profile = Feeder(network, mult), bus, profile
        s = self.f.solve()
        self.base = {(v["type"], v["element"], v["phase"]): v["value"] for v in violations(s, profile)}
        self.taps = s.taps  # every trial starts from the pre-DER tap positions, so results do not depend on search order
        self.f.add_der("hc", bus, 0.001, pf)

    def breaks(self, kw) -> dict[str, str]:
        """Criteria broken by the DER. A violation that was already there and got no worse does not count."""
        c = criteria()["der"]
        f, out = self.f, {}
        f.release_controls()
        for t, tap in self.taps.items():
            f.cmd(f"transformer.{t}.wdg=2 tap={tap}")
        f.cmd("generator.hc.enabled=yes")
        f.cmd(f"generator.hc.kw={kw}")
        s = f.solve()
        for v in violations(s, self.profile):
            old = self.base.get((v["type"], v["element"], v["phase"]))
            tol = WORSE_PU if "voltage" in v["type"] else WORSE_PCT
            worse = old is None or abs(v["value"] - v["limit"]) > abs(old - v["limit"]) + tol
            if worse:
                kind = "voltage" if "voltage" in v["type"] else "thermal"
                out.setdefault(kind, f"{v['type']} at {v['element']}: {v['value']} {v['unit']}")
        if s.source_kw < 0:
            out["reverse_flow"] = f"{-s.source_kw:.0f} kW exported through the substation"
        on = {p: v for (b, p), v in s.v_pu.items() if b == self.bus}
        f.freeze_controls()  # sudden trip: regulators have not moved yet
        f.cmd("generator.hc.enabled=no")
        off = {p: v for (b, p), v in f.solve().v_pu.items() if b == self.bus}
        dv = 100 * max(abs(on[p] - off[p]) for p in on)
        if dv > c["voltage_change_pct"]:
            out["voltage_change"] = f"{dv:.1f}% step when the DER trips"
        return out


def hosting_capacity(network: str = "ieee13", buses: list[str] | None = None, min_load_mult: float = 0.35, load_mult: float = 1.0,
                     pf: float = 1.0, profile: str | None = None) -> dict:
    f = Feeder(network)
    allowed = _primary_3ph(f)
    buses = [b.lower() for b in buses] if buses else allowed
    bad = [b for b in buses if b not in allowed]
    if bad:
        raise ValueError(f"not three-phase primary buses: {bad}. Choose from {allowed}")
    if not 0.9 <= abs(pf) <= 1:
        raise ValueError("power factor must be between 0.90 and 1.00")
    rows = []
    for bus in buses:
        limit, detail = {}, {}
        for case, mult in (("minimum load", min_load_mult), ("peak load", load_mult)):
            c = _Case(network, bus, mult, pf, profile)
            for kind in ("voltage", "thermal", "voltage_change", "reverse_flow"):
                lo, hi, why = 0, None, None
                for kw in range(STEP_KW, MAX_KW + 1, STEP_KW):
                    b = c.breaks(kw)
                    if kind in b:
                        hi, why = kw, b[kind]
                        break
                    lo = kw
                while hi and hi - lo > RESOLUTION_KW:
                    mid = (lo + hi) // 2
                    b = c.breaks(mid)
                    lo, hi, why = (lo, mid, b[kind]) if kind in b else (mid, hi, why)
                if hi and (kind not in limit or lo < limit[kind]):
                    limit[kind], detail[kind] = lo, f"{case}: {why}"
        rule = {k: v for k, v in limit.items() if k != "reverse_flow" or not criteria()["der"]["allow_reverse_at_head"]}
        binding = min(rule, key=rule.get) if rule else None
        no_rev = {k: v for k, v in limit.items() if k != "reverse_flow"}
        rows.append({"bus": bus, "hosting_kw": rule[binding] if binding else MAX_KW, "binding": binding or f"none up to {MAX_KW} kW",
                     "detail": detail.get(binding), "limit_by_criterion_kw": limit,
                     "hosting_if_reverse_flow_allowed_kw": min(no_rev.values()) if no_rev else MAX_KW})
    for r in rows:
        r["hosting_kw"] = r["hosting_kw"] // RESOLUTION_KW * RESOLUTION_KW
    rows.sort(key=lambda r: -r["hosting_if_reverse_flow_allowed_kw"])
    lo, hi, name = voltage_band(profile)
    return {"study": "hosting_capacity", "network": network, "min_load_mult": min_load_mult, "load_mult": load_mult, "pf": pf,
            "criteria": {"profile": name, "v_min_pu": lo, "v_max_pu": hi, **{k: criteria()["der"][k] for k in ("voltage_change_pct", "allow_reverse_at_head")}},
            "rows": rows,
            "assumptions": ["One new three-phase DER at a time; no other DER on the feeder",
                            f"Searched in {STEP_KW} kW steps up to {MAX_KW} kW, then refined to {RESOLUTION_KW} kW",
                            f"Minimum load is {min_load_mult:.2f} x peak: an assumption until replaced by metered data",
                            f"Existing violations count only if the DER makes them worse by {WORSE_PU} pu or {WORSE_PCT:.0f}% of rating",
                            "Protection, flicker and harmonics are not part of this screen"]}
