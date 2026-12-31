"""Feeder states and fault phasors, shared by the record maker and the reconstruction."""
from __future__ import annotations

import cmath
import math
from collections import defaultdict, deque

import opendssdirect as dss

from ..engine import Feeder

SOURCE = {"ieee13": "650", "ieee123": "150"}


def graph(f: Feeder, include_open: bool = False) -> dict[str, list[tuple[str, str, float]]]:
    """bus -> [(neighbour, element, feet)]"""
    g = defaultdict(list)
    for e in f.branches(include_open=include_open):
        kind, name = e["id"].split(".")
        ft = 0.0
        if kind == "line":
            dss.Lines.Name(name)
            ft = dss.Lines.Length() * (1000 if f.name == "ieee123" else 1)
        g[e["from"]].append((e["to"], name, ft))
        g[e["to"]].append((e["from"], name, ft))
    return g


def reach(g, start: str, without: set[str] = frozenset()) -> dict[str, float]:
    """Buses reached from start, with the distance in feet, not passing the named elements."""
    out, q = {start: 0.0}, deque([start])
    while q:
        b = q.popleft()
        for o, name, ft in g[b]:
            if o not in out and name not in without:
                out[o] = out[b] + ft
                q.append(o)
    return out


def state(network: str, mult: float, opened: tuple[str, ...] = (), closed: tuple[str, ...] = ()) -> dict:
    """Solve the feeder with some switches or breakers moved. Loads with no path to the source are off."""
    f = Feeder(network, mult)
    for x in opened:
        f.cmd(f"line.{x}.enabled=no")
    for x in closed:
        f.cmd(f"line.{x}.enabled=yes")
    live = set(reach(graph(f), SOURCE[network]))
    loads, lost = f.loads(), 0.0
    for x in loads:
        if x["bus"] not in live:
            f.cmd(f"load.{x['id']}.enabled=no")
            lost += x["kw"]
    for c in dss.Capacitors.AllNames():
        dss.Circuit.SetActiveElement(f"capacitor.{c}")
        if dss.CktElement.BusNames()[0].split(".")[0].lower() not in live:
            f.cmd(f"capacitor.{c}.enabled=no")
    if lost >= sum(x["kw"] for x in loads) - 1e-6:
        return {"kw": 0.0, "amps": [0.0] * 3, "lost_kw": round(lost, 1), "live": live}
    f.cmd("solve")
    s = f.solve()
    return {"kw": s.source_kw, "amps": s.head_amps, "lost_kw": round(lost, 1), "live": live}


class FaultBench:
    """Fault model of the feeder, seen from one protective device: phase currents (A) and voltages (pu) as phasors."""

    def __init__(self, network: str, device: str, from_bus: str, load: float | dict[str, float] | None = None):
        f = self.f = Feeder(network, mode="fault")
        self.device, self.bus = device, from_bus
        if load is not None:  # load current also flows during a fault. One multiplier for all loads, or one each
            for n, kw in f.base_kw.items():
                f.cmd(f"load.{n}.enabled=yes model=2 vminpu=0.1")
                dss.Loads.Name(n)
                pf = dss.Loads.PF()
                dss.Loads.kW(kw * (load[n] if isinstance(load, dict) else load))
                dss.Loads.PF(pf)
            for c in dss.Capacitors.AllNames():
                f.cmd(f"capacitor.{c}.enabled=yes")
        for n in (1, 2):
            f.cmd(f"new fault.ev{n} phases={n} bus1={from_bus} enabled=no")

    def read(self) -> tuple[dict[int, complex], dict[int, complex]]:
        dss.Circuit.SetActiveElement(f"line.{self.device}")
        n, c = dss.CktElement.NumPhases(), dss.CktElement.CurrentsMagAng()
        i = {p: cmath.rect(c[2 * k], math.radians(c[2 * k + 1])) for k, p in enumerate(dss.CktElement.NodeOrder()[:n])}
        return i, self.f.voltage(self.bus)

    def healthy(self):
        self.f.cmd("solve")
        return self.read()

    def fault(self, bus: str, kind: str, ph: tuple[int, ...], r: float):
        r = max(r, 1e-5)
        spec = {"LG": (1, f"{bus}.{ph[0]}", f"{bus}.0"), "LL": (1, f"{bus}.{ph[0]}", f"{bus}.{ph[-1]}"), "LLG": (2, f"{bus}.{ph[0]}.{ph[-1]}", f"{bus}.0.0"), "LLL": (2, f"{bus}.1.2", f"{bus}.2.3")}[kind]
        self.f.cmd(f"edit fault.ev{spec[0]} enabled=yes bus1={spec[1]} bus2={spec[2]} r={r}")
        self.f.cmd("solve")
        out = self.read()
        self.f.cmd(f"fault.ev{spec[0]}.enabled=no")
        return out
