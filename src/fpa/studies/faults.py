"""Short-circuit study: every fault is an OpenDSS Fault object solved in the network, not a formula."""
from __future__ import annotations

import cmath
import csv
import math

import opendssdirect as dss

from ..config import ROOT, criteria
from ..engine import PHASE, Feeder

BOLTED = 1e-5


def line_currents(feeder: Feeder, line: str) -> tuple[dict[int, float], float]:
    """Phase currents and residual (3I0) in a line at the present solution, amps."""
    dss.Circuit.SetActiveElement(f"line.{line}")
    n, c = dss.CktElement.NumPhases(), dss.CktElement.CurrentsMagAng()
    i = [cmath.rect(c[2 * k], math.radians(c[2 * k + 1])) for k in range(n)]
    return {p: abs(x) for p, x in zip(dss.CktElement.NodeOrder()[:n], i)}, abs(sum(i))


def _fault_currents(feeder: Feeder, spec: str, n: int, watch=(), seen: dict | None = None) -> list[complex]:
    name = f"fault.study{n}"
    made = feeder.__dict__.setdefault("_fault_objects", set())
    if n not in made:
        feeder.cmd(f"new {name} phases={n} bus1={feeder.meta['source_bus']} enabled=no")
        made.add(n)
    feeder.cmd(f"{name}.enabled=yes")
    try:
        feeder.cmd(f"edit {name} {spec}")
        feeder.cmd("solve")
        for ln in watch:
            seen[ln] = line_currents(feeder, ln)
        dss.Circuit.SetActiveElement(name)
        c = dss.CktElement.CurrentsMagAng()
        return [cmath.rect(c[2 * k], math.radians(c[2 * k + 1])) for k in range(n)]
    finally:
        feeder.cmd(f"{name}.enabled=no")


def solve_fault(feeder: Feeder, bus: str, kind: str, phases: tuple[int, ...], r: float = 0.0,
                watch=(), seen: dict | None = None) -> dict[int, float]:
    """Current in each faulted phase, amps. kind: LG, LL, LLG, LLL, LLLG. r: fault resistance, ohms.

    watch: lines whose currents during the fault are stored in seen, for protection studies."""
    r = max(r, BOLTED)
    p = phases
    if kind == "LG":
        i = _fault_currents(feeder, f"bus1={bus}.{p[0]} bus2={bus}.0 r={r}", 1, watch, seen)
        return {p[0]: abs(i[0])}
    if kind == "LL":
        i = _fault_currents(feeder, f"bus1={bus}.{p[0]} bus2={bus}.{p[1]} r={r}", 1, watch, seen)
        return {p[0]: abs(i[0]), p[1]: abs(i[0])}
    if kind in ("LLG", "LLLG"):
        nodes = ".".join(map(str, p))
        i = _fault_currents(feeder, f"bus1={bus}.{nodes} bus2={bus}{'.0' * len(p)} r={r}", len(p), watch, seen)
        return {ph: abs(x) for ph, x in zip(p, i)}
    if kind == "LLL":
        i = _fault_currents(feeder, f"bus1={bus}.1.2 bus2={bus}.2.3 r={r}", 2, watch, seen)
        return {1: abs(i[0]), 2: abs(i[1] - i[0]), 3: abs(i[1])}
    raise ValueError(f"unknown fault type {kind!r}")


def fault_table(network: str = "ieee13", buses: list[str] | None = None, feeder: Feeder | None = None) -> dict:
    """Maximum (bolted) and minimum (20 ohm L-G) fault current at each primary bus."""
    f = feeder or Feeder(network, mode="fault")
    c = criteria()["fault"]
    known = f.bus_phases()
    if buses:
        bad = [b for b in buses if b.lower() not in known]
        if bad:
            raise ValueError(f"unknown buses: {bad}")
    rows = []
    for bus, ph in known.items():
        ph = tuple(p for p in ph if p in (1, 2, 3))
        if bus in ("sourcebus", "hvsource") or (buses and bus not in [b.lower() for b in buses]):
            continue
        row = {"bus": bus, "phases": "".join(PHASE[p] for p in ph), "kv_ll": round(f.base_kv_ln(bus) * math.sqrt(3), 3)}
        floating = bus == "610"  # delta secondary: no ground path, so no L-G fault current
        if not floating:
            lg = {p: solve_fault(f, bus, "LG", (p,))[p] for p in ph}
            row["lg_max_a"] = round(max(lg.values()), 1)
            row["lg_min_a"] = round(min(solve_fault(f, bus, "LG", (p,), c["min_fault_ohm"])[p] for p in ph), 1)
        pairs = [(a, b) for a in ph for b in ph if a < b]
        if pairs:
            row["ll_max_a"] = round(max(max(solve_fault(f, bus, "LL", q).values()) for q in pairs), 1)
        if len(ph) == 3:
            row["lll_max_a"] = round(max(solve_fault(f, bus, "LLL", ph).values()), 1)
        row["max_a"] = max(v for k, v in row.items() if k.endswith("max_a"))
        row["exceeds_rating"] = row["max_a"] > 1000 * c["equipment_ka"] and row["kv_ll"] > 1
        rows.append(row)
    return {
        "study": "fault_table", "network": f.name, "rows": rows,
        "highest": max(rows, key=lambda r: r["max_a"] if r["kv_ll"] > 1 else 0),
        "equipment_ka": c["equipment_ka"],
        "assumptions": [
            "Source equivalent and 5 MVA 115/4.16 kV substation transformer (1% R, 8% X) from the IEEE short-circuit test case",
            "Prefault voltage 1.0 pu, regulator taps at neutral, loads and capacitors neglected (same as the IEEE case)",
            f"Minimum fault is L-G through {c['min_fault_ohm']} ohm",
            f"Equipment interrupting rating {c['equipment_ka']} kA is an assumption, not utility data",
        ],
    }


def validate_faults(network: str = "ieee13", corrected: bool = True) -> dict:
    """Compare every published primary fault current with OpenDSS."""
    f = Feeder(network, mode="fault", corrected=corrected)
    alias = {"xfxfm1": None, "xf1": None, "610": None}
    if network == "ieee123":
        alias |= {"rg1": "150r", "rg2": "9r", "rg3": "25r", "rg4": "160r"}
    num = {"A": 1, "B": 2, "C": 3}
    cache, errs, skipped = {}, [], set()
    known = f.bus_phases()
    for r in csv.DictReader(open(ROOT / f"data/published/{network}_faults.csv")):
        bus = alias.get(r["bus"], r["bus"])
        if bus not in known or r["case"] != "max":
            if bus not in known:
                skipped.add(r["bus"])
            continue
        kind, _, pr = r["fault"].partition("_")
        ph = tuple(num[x] for x in pr) if pr else ((num[r["phase"]],) if kind == "LG" else (1, 2, 3))
        key = (bus, kind, ph)
        if key not in cache:
            cache[key] = solve_fault(f, bus, kind, ph)
        pub, got = float(r["amps"]), cache[key][num[r["phase"]]]
        errs.append({"bus": bus, "fault": r["fault"], "phase": r["phase"], "published_a": pub,
                     "opendss_a": round(got, 1), "error_pct": round(100 * (got - pub) / pub, 3)})
    errs.sort(key=lambda e: -abs(e["error_pct"]))
    n = len(errs)
    return {"study": "fault_validation", "network": network, "points": n,
            "max_abs_error_pct": abs(errs[0]["error_pct"]),
            "mean_abs_error_pct": round(sum(abs(e["error_pct"]) for e in errs) / n, 3),
            "worst": errs[:5], "not_compared": sorted(skipped)}
