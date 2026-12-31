"""How well does it work on events it was not built around? Random SYNTHETIC faults and random meter label mistakes."""
from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context

import numpy as np

from ..engine import PHASE, Feeder
from ..studies.protection import Scheme
from .circuit import FaultBench, graph, reach
from .rebuild import DEVICE, Locator, check_phases
from .synth import _day_voltages


def _locate_all(network: str, made: list[tuple]) -> list[dict]:
    dev, s, g, rows = DEVICE[network], Scheme(network), graph(Feeder(network)), []
    for b, kind, use, r, load, i0, v0, i1, v1 in made:
        x = Locator(network, dev, round(load, 2), s).locate(i0, v0, i1, v1)
        got = [c["bus"] for c in x["candidates"]]
        far = reach(g, b)
        rows.append({"bus": b, "type": kind, "phases": "".join(PHASE[p] for p in use), "ohm": round(r, 2), "load": round(load, 2), "type_found": x["type"], "phases_found": x["phases"], "first": got[0],
                     "miss_ft": round(far[got[0]]), "on_list": b in got, "list": len(got)})
    return rows


def fault_test(network: str, n: int = 60, seed: int = 2026) -> dict:
    """Random place, type, resistance and load. Currents carry 1% and 0.5 degree noise, and each load is up to 20% off the assumed level."""
    rng = np.random.default_rng(seed)
    dev, s = DEVICE[network], Scheme(network)
    f = Feeder(network)
    zone = [b for b, c in s.chain.items() if c and c[-1] == dev and f.base_kv_ln(b) > 1]
    phases = {b: [p for p in f.bus_phases()[b] if p in (1, 2, 3)] for b in zone}
    base, made = f.base_kw, []
    for _ in range(n):
        b, load = str(rng.choice(zone)), float(rng.uniform(0.4, 1.0))
        ph = phases[b]
        kind = str(rng.choice(["LG", "LG", "LG", "LL", "LLG", "LLL"])) if len(ph) == 3 else str(rng.choice(["LG", "LL"])) if len(ph) == 2 else "LG"
        size = {"LG": 1, "LL": 2, "LLG": 2, "LLL": 3}[kind]
        use = tuple(sorted(rng.choice(ph, size, replace=False).tolist()))
        r = 0.0 if rng.random() < 0.3 else float(rng.uniform(0.05, 5))
        own = {k: load * float(rng.uniform(0.8, 1.2)) for k in base}
        bench = FaultBench(network, dev, s.devices[dev]["from"], own)
        i0, v0 = bench.healthy()
        i1, v1 = bench.fault(b, kind, use, r)
        noise = lambda q: {k: z * (1 + rng.normal(0, 0.01)) * np.exp(1j * np.radians(rng.normal(0, 0.5))) for k, z in q.items()}  # noqa: E731
        made.append((b, kind, use, r, load, noise(i0), noise(v0), noise(i1), noise(v1)))
    n_jobs = min(4, os.cpu_count() or 1)
    with ProcessPoolExecutor(max_workers=n_jobs, mp_context=get_context("spawn")) as pool:
        parts = list(pool.map(_locate_all, [network] * n_jobs, [made[k::n_jobs] for k in range(n_jobs)]))
    rows = [parts[k % n_jobs][k // n_jobs] for k in range(n)]
    d = np.array([x["miss_ft"] for x in rows])
    return {"faults": n, "seed": seed, "places": len(zone), "type_right_pct": round(100 * float(np.mean([x["type"] == x["type_found"] and x["phases"] == x["phases_found"] for x in rows])), 1),
            "first_choice_right_pct": round(100 * float(np.mean(d <= 1)), 1), "on_list_pct": round(100 * float(np.mean([x["on_list"] for x in rows])), 1), "median_list": float(np.median([x["list"] for x in rows])),
            "median_miss_ft": round(float(np.median(d))), "p90_miss_ft": round(float(np.percentile(d, 90))), "rows": rows}


def label_test(network: str, days: int = 8, seed: int = 500) -> dict:
    """Swap the phase label of two random meters on each of several random days."""
    turn = {"A": "B", "B": "C", "C": "A", "AB": "BC", "BC": "CA", "AC": "AB", "CA": "AB"}
    planted = found = false = checked = 0
    for k in range(days):
        rng = np.random.default_rng(seed + k)
        loads, v = _day_voltages(network, 0.7, rng)
        meters = [{"meter": x["id"], "bus": x["bus"], "phase": "".join(PHASE[p] for p in x["phases"])} for x in loads]
        can = [m for m in meters if len(m["phase"]) < 3]
        bad = {m["meter"] for m in rng.choice(np.array(can, dtype=object), 2, replace=False)}
        for m in meters:
            if m["meter"] in bad:
                m["phase"] = turn[m["phase"]]
        got = {x["meter"] for x in check_phases(network, meters, [{x["id"]: row[j] for j, x in enumerate(loads)} for row in v])}
        planted, found, false, checked = planted + len(bad), found + len(got & bad), false + len(got - bad), checked + len(can) - len(bad)
    return {"days": days, "planted": planted, "found": found, "false_alarms": false, "good_labels_checked": checked}
