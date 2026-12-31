"""Hosting capacity: the largest DER at a bus before a criterion is broken, found by re-solving the feeder."""
from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context

from ..config import criteria, voltage_band
from ..engine import PHASE, Feeder
from .loadflow import violations

# Coarse step, search ceiling and resolution (kW), by number of phases at the bus
SEARCH = {3: (250, 6000, 10), 2: (100, 3000, 10), 1: (50, 2000, 10)}
WORSE_PU, WORSE_PCT = 0.002, 1.0  # smaller changes to an existing violation are treated as solver and tap noise


def primary_buses(f: Feeder) -> dict[str, tuple[int, ...]]:
    """Every medium-voltage bus a DER could connect to, with its phases. Source buses are left out."""
    return {b: tuple(q for q in p if q in (1, 2, 3)) for b, p in f.bus_phases().items()
            if f.base_kv_ln(b) > 1 and b not in ("sourcebus", "650", "150")}


class _Case:
    """One load level with a resizable DER at one bus."""

    def __init__(self, network, bus, mult, pf, profile, phases=(1, 2, 3)):
        self.f, self.bus, self.profile = Feeder(network, mult), bus, profile
        s = self.f.solve()
        self.base = {(v["type"], v["element"], v["phase"]): v["value"] for v in violations(s, profile)}
        self.taps = s.taps  # every trial starts from the pre-DER tap positions, so results do not depend on search order
        self.phases, self.seen = phases, {}
        self.three = [b for b, p in primary_buses(self.f).items() if len(p) == 3] if len(phases) < 3 else []
        self.f.add_der("hc", bus, 0.001, pf, phases)

    def breaks(self, kw) -> dict[str, str]:
        """Criteria broken by the DER. A violation that was already there and got no worse does not count."""
        if kw in self.seen:
            return self.seen[kw]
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
        seq_on = {b: f.sequence(b) for b in self.three}
        on = {p: v for (b, p), v in s.v_pu.items() if b == self.bus}
        f.freeze_controls()  # sudden trip: regulators have not moved yet
        f.cmd("generator.hc.enabled=no")
        off = {p: v for (b, p), v in f.solve().v_pu.items() if b == self.bus}
        if self.three:  # what the DER alone adds: change in negative sequence at every three-phase bus
            u, b = max((100 * abs(seq_on[b][1] - f.sequence(b)[1]) / abs(seq_on[b][0]), b) for b in self.three)
            if u > c["unbalance_pct"]:
                out["unbalance"] = f"DER alone causes {u:.1f}% voltage unbalance at {b}"
        dv = 100 * max(abs(on[p] - off[p]) for p in on)
        if dv > c["voltage_change_pct"]:
            out["voltage_change"] = f"{dv:.1f}% step when the DER trips"
        self.seen[kw] = out
        return out


def _study_bus(network, bus, phases, min_load_mult, load_mult, pf, profile) -> dict:
    limit, detail = {}, {}
    step, top, res = SEARCH[len(phases)]
    for case, mult in (("minimum load", min_load_mult), ("peak load", load_mult)):
        c = _Case(network, bus, mult, pf, profile, phases)
        for kind in ("voltage", "thermal", "voltage_change", "unbalance", "reverse_flow"):
            lo, hi, why = 0, None, None
            for kw in range(step, top + 1, step):
                b = c.breaks(kw)
                if kind in b:
                    hi, why = kw, b[kind]
                    break
                lo = kw
            while hi and hi - lo > res:
                mid = (lo + hi) // 2
                b = c.breaks(mid)
                lo, hi, why = (lo, mid, b[kind]) if kind in b else (mid, hi, why)
            if hi and (kind not in limit or lo < limit[kind]):
                limit[kind], detail[kind] = lo, f"{case}: {why}"
    rule = {k: v for k, v in limit.items() if k != "reverse_flow" or not criteria()["der"]["allow_reverse_at_head"]}
    binding = min(rule, key=rule.get) if rule else None
    no_rev = {k: v for k, v in limit.items() if k != "reverse_flow"}
    return {"bus": bus, "phases": "".join(PHASE[p] for p in phases), "hosting_kw": rule[binding] if binding else top,
            "binding": binding or f"none up to {top} kW",
            "detail": detail.get(binding), "limit_by_criterion_kw": limit,
            "hosting_if_reverse_flow_allowed_kw": min(no_rev.values()) if no_rev else top}


def hosting_capacity(network: str = "ieee13", buses: list[str] | None = None, min_load_mult: float = 0.35, load_mult: float = 1.0,
                     pf: float = 1.0, profile: str | None = None) -> dict:
    f = Feeder(network)
    allowed = primary_buses(f)
    if buses == ["all"]:
        buses = list(allowed)
    buses = [b.lower() for b in buses] if buses else [b for b, p in allowed.items() if len(p) == 3]
    bad = [b for b in buses if b not in allowed]
    if bad:
        raise ValueError(f"not primary buses: {bad}. Choose from {sorted(allowed)}")
    if not 0.9 <= abs(pf) <= 1:
        raise ValueError("power factor must be between 0.90 and 1.00")
    jobs = [(network, b, allowed[b], min_load_mult, load_mult, pf, profile) for b in buses]
    if len(jobs) > 20:  # OpenDSS holds one circuit per process, so a whole feeder is split across processes
        with ProcessPoolExecutor(max_workers=min(4, os.cpu_count() or 1), mp_context=get_context("spawn")) as pool:
            rows = list(pool.map(_study_bus, *zip(*jobs), chunksize=8))
    else:
        rows = [_study_bus(*j) for j in jobs]
    for r in rows:
        r["hosting_kw"] = r["hosting_kw"] // 10 * 10
    rows.sort(key=lambda r: -r["hosting_if_reverse_flow_allowed_kw"])
    lo, hi, name = voltage_band(profile)
    return {"study": "hosting_capacity", "network": network, "min_load_mult": min_load_mult, "load_mult": load_mult, "pf": pf,
            "criteria": {"profile": name, "v_min_pu": lo, "v_max_pu": hi, **{k: criteria()["der"][k] for k in ("voltage_change_pct", "unbalance_pct", "allow_reverse_at_head")}},
            "rows": rows,
            "assumptions": ["One new DER at a time, using every phase present at the bus; no other DER on the feeder",
                            "Searched up to 6,000 kW on three-phase buses, 3,000 kW on two-phase and 2,000 kW on single-phase, refined to 10 kW",
                            f"Minimum load is {min_load_mult:.2f} x peak: an assumption until replaced by metered data",
                            f"Existing violations count only if the DER makes them worse by {WORSE_PU} pu or {WORSE_PCT:.0f}% of rating",
                            "Protection, flicker and harmonics are not part of this screen"]}
