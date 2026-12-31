"""Model checks that run before any study. A study on a broken model is a confident wrong answer."""
from __future__ import annotations

from collections import deque

import opendssdirect as dss

from ..engine import PHASE, Feeder, StudyError

SEVERITY = {"error": 0, "warning": 1, "info": 2}


def check_model(network: str = "ieee13", feeder: Feeder | None = None) -> dict:
    """Run every check on a loaded model. 'error' findings must be fixed before results are used."""
    f = feeder or Feeder(network)
    found = []
    add = lambda sev, check, element, detail: found.append({"severity": sev, "check": check, "element": element, "detail": detail})

    f.cmd("solve")  # OpenDSS assigns node order only after a solution; convergence is judged below
    branches = f.branches()
    root = "150" if f.name == "ieee123" else "sourcebus"
    # Phase-aware reach: a node counts as supplied only if its own phase gets there.
    adj: dict = {}
    for e in branches:
        dss.Circuit.SetActiveElement(e["id"])
        ends = dss.CktElement.BusNames()[:2]
        n = [tuple(int(x) for x in b.split(".")[1:] if x != "0") or (1, 2, 3) for b in ends]
        delta = e["id"].startswith("transformer") and len(n[0]) >= 3
        for k, p in enumerate(n[0]):
            q = p if delta else n[1][min(k, len(n[1]) - 1)]
            a, b = (e["from"], p), (e["to"], q)
            adj.setdefault(a, set()).add(b)
            adj.setdefault(b, set()).add(a)
            if not delta and p != q:
                add("error", "phase_swap", e["id"], f"phase {PHASE[p]} at {e['from']} becomes {PHASE[q]} at {e['to']}")
    live, q = {(root, p) for p in (1, 2, 3)}, deque((root, p) for p in (1, 2, 3))
    while q:
        for m in adj.get(q.popleft(), ()):
            if m not in live:
                live.add(m)
                q.append(m)
    live_buses = {b for b, _ in live}
    for b, ph in f.bus_phases().items():
        if b not in live_buses:
            add("error", "island", b, "no path to the source")
    for ld in f.loads():
        if not ld["enabled"]:
            continue
        missing = [PHASE[p] for p in ld["phases"] if (ld["bus"], p) not in live]
        if missing and ld["bus"] in live_buses:
            add("error", "load_on_missing_phase", ld["id"], f"bus {ld['bus']} has no supply on phase {','.join(missing)}")

    # Loops: a radial feeder has one path to every bus
    parent: dict = {}
    def find(x):
        while parent.setdefault(x, x) != x:
            x = parent[x]
        return x
    seen_pairs = set()
    # Regulator banks first, so a loop is reported on the line or switch that closes it
    for e in sorted(branches, key=lambda e: not e["id"].startswith("transformer")):
        key = (frozenset((e["from"], e["to"])), e["phases"], e["id"].split(".")[0])
        if key in seen_pairs:
            add("error", "duplicate_branch", e["id"], f"second branch between {e['from']} and {e['to']} on the same phases")
            continue
        seen_pairs.add(key)
        if e["id"].startswith("transformer") and len(e["phases"]) == 1 and find(e["from"]) == find(e["to"]):
            continue  # single-phase units of one regulator bank
        a, b = find(e["from"]), find(e["to"])
        if a == b:
            add("warning", "loop", e["id"], "closes a loop on a feeder expected to be radial")
        parent[a] = b

    for ln in dss.Lines.AllNames():
        dss.Lines.Name(ln)
        dss.Circuit.SetActiveElement(f"line.{ln}")
        if not dss.CktElement.Enabled() or dss.Lines.IsSwitch():
            continue
        if ln in f.unrated:
            add("warning", "missing_rating", f"line.{ln}", f"no ampacity for line code {dss.Lines.LineCode()!r}; loading is not checked")
        length = dss.Lines.Length()
        ft = length * (1000 if f.name == "ieee123" else 1)
        if ft <= 0 or ft > 20000:
            add("error", "line_length", f"line.{ln}", f"length {ft:.0f} ft is not credible for this feeder")
        r, x, n = dss.Lines.RMatrix(), dss.Lines.XMatrix(), dss.Lines.Phases()
        if any(r[k * (n + 1)] <= 0 or x[k * (n + 1)] <= 0 for k in range(n)):
            add("error", "line_impedance", f"line.{ln}", "zero or negative self impedance")

    try:
        s = f.solve()
    except StudyError as e:
        add("error", "no_convergence", f.name, str(e))
        s = None
    if s:
        for (bus, p), v in s.v_pu.items():
            if not 0.8 <= v <= 1.2 and bus != "610":
                add("error", "voltage_base", bus, f"phase {PHASE[p]} solves to {v:.2f} pu; check kV base or connection")
        total = sum(ld["kw"] for ld in f.loads() if ld["enabled"])
        gap = s.source_kw - s.loss_kw - total
        if total and abs(gap) / total > 0.05:
            add("warning", "power_balance", f.name, f"source minus losses differs from nominal load by {gap:.0f} kW")
    for ld in f.loads():
        base = f.base_kv_ln(ld["bus"]) * (3 ** 0.5 if ld["delta"] or len(ld["phases"]) > 1 else 1)
        if base and abs(ld["kv"] / base - 1) > 0.1:
            add("error", "load_kv", ld["id"], f"rated {ld['kv']:.3f} kV on a {base:.3f} kV connection")
        if ld["kw"] <= 0:
            add("warning", "load_kw", ld["id"], f"load is {ld['kw']} kW")
        if abs(ld["pf"]) < 0.7:
            add("warning", "load_pf", ld["id"], f"power factor {ld['pf']:.2f}")
    found.sort(key=lambda x: SEVERITY[x["severity"]])
    errors = sum(1 for x in found if x["severity"] == "error")
    return {"study": "model_qa", "network": f.name, "errors": errors, "warnings": len(found) - errors, "findings": found[:40],
            "usable": errors == 0,
            "assumptions": f.assumptions + ["Default when a rating is missing: loading on that line is not checked and the gap is reported"]}
