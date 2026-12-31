"""Protection study: place and set devices, then replay OpenDSS faults through them.

Currents come from OpenDSS. Operating times come from the IEEE C37.112 very inverse equation (relays, reclosers)
and from the T-link curve built into OpenDSS (fuses).
"""
from __future__ import annotations

import csv
import math
import os
from collections import defaultdict, deque
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context

import opendssdirect as dss

from ..config import ROOT, criteria
from ..engine import PHASE, Feeder
from .faults import line_currents, solve_fault
from .hosting import primary_buses

INF = float("inf")
RECLOSERS = {"ieee13": [], "ieee123": ["sw3", "sw4"]}  # ASSUMPTION: at the switches that start the two large downstream areas
T_LINKS = [6, 8, 10, 12, 15, 20, 25, 30, 40, 50, 65, 80, 100, 140, 200]
VERY_INVERSE = (19.61, 0.491, 2.0)
PAIRS = [(1, 2), (2, 3), (1, 3)]


def relay_time(multiple: float, dial: float) -> float:
    a, b, p = VERY_INVERSE
    return dial * (a / (multiple**p - 1) + b) if multiple > 1.0001 else INF


def tlink_curve() -> tuple[list[float], list[float]]:
    """OpenDSS's own T-link curve: multiples of link rating, seconds."""
    out = []
    for arr in ("c_array", "t_array"):
        dss.Text.Command(f"? tcc_curve.tlink.{arr}")
        out.append([float(x) for x in dss.Text.Result().strip("[] ").replace(",", " ").split()])
    return out[0], out[1]


def fuse_time(multiple: float, curve) -> float:
    c, t = curve
    if multiple < c[0]:
        return INF
    for k in range(len(c) - 1):
        if multiple <= c[k + 1]:
            w = math.log(multiple / c[k]) / math.log(c[k + 1] / c[k])
            return t[k] * (t[k + 1] / t[k]) ** w
    return t[-1]


class Scheme:
    """Devices on one feeder. Built from a peak load flow and a set of bolted faults."""

    def __init__(self, network: str, extra_reclosers: tuple[str, ...] = ()):
        self.network, self.c = network, criteria()["protection"]
        self.reclosers = RECLOSERS[network] + list(extra_reclosers)
        f = Feeder(network)
        peak = f.solve()
        self.places(f)
        self.devices = {}
        for ln, kind in self.kind.items():
            amps, residual = max(peak.line_amps[ln]), line_currents(f, ln)[1]
            d = {"line": ln, "kind": kind, "from": self.ends[ln][0], "to": self.ends[ln][1], "peak_a": round(amps, 1)}
            fit = [r for r in T_LINKS if r >= self.c["fuse_load_margin"] * amps]
            if kind == "fuse" and fit:
                d["rating_a"] = fit[0]
            else:
                if kind == "fuse":  # load too high for the largest link
                    d["kind"] = self.kind[ln] = "recloser"
                up10 = lambda x: math.ceil(x / 10) * 10  # noqa: E731
                d["phase_pickup_a"] = up10(self.c["phase_pickup_x_load"] * amps)
                d["ground_pickup_a"] = up10(max(self.c["ground_pickup_x_load"] * amps, self.c["ground_x_standing"] * residual))
                d["standing_residual_a"] = round(residual, 1)
                d["phase_dial"] = d["ground_dial"] = 0.5
            self.devices[ln] = d
        self.f = Feeder(network, mode="fault")
        self.curve = tlink_curve()
        self.faults = [r for b, ph in primary_buses(self.f).items() for r in self.bus_faults(b, ph)]
        self.set_dials()

    def places(self, f: Feeder):
        """Walk out from the source: first the station relay, then reclosers, then a fuse where a lateral leaves the main."""
        nbr = defaultdict(list)
        for e in f.branches():
            nbr[e["from"]].append((e["to"], e))
            nbr[e["to"]].append((e["from"], e))
        src = "150" if self.network == "ieee123" else "650"
        self.kind, self.ends, self.depth, self.chain, self.parent = {}, {}, {}, {src: ()}, {src: None}
        q = deque([src])
        while q:
            b = q.popleft()
            for o, e in nbr[b]:
                if o in self.chain or o == "sourcebus":
                    continue
                cls, name = e["id"].split(".")
                chain = self.chain[b]
                kind = None
                if cls == "line":
                    if name == f.meta["head_line"] or (self.network == "ieee123" and name == "sw1"):
                        kind = "relay" if not chain else None
                    elif name in self.reclosers:
                        kind = "recloser"
                    elif len(e["phases"]) < 3 and not any(self.kind[x] == "fuse" for x in chain):
                        kind = "fuse"
                if kind:
                    self.kind[name], self.ends[name], self.depth[name] = kind, (b, o), len(chain)
                    chain = chain + (name,)
                self.chain[o], self.parent[o] = chain, b
                q.append(o)

    # ---- faults ----------------------------------------------------------------------------
    def fault(self, bus, kind, ph, r=0.0, watch=None) -> dict:
        seen = {}
        i = solve_fault(self.f, bus, kind, ph, r, self.chain[bus] if watch is None else watch, seen)
        return {"bus": bus, "fault": kind + ("_" + "".join(PHASE[p] for p in ph) if len(ph) < 3 else ""), "ohm": r, "amps": max(i.values()), "seen": seen}

    def bus_faults(self, bus, ph) -> list[dict]:
        if not self.chain.get(bus):
            return []
        out = [self.fault(bus, "LG", (p,)) for p in ph]
        out += [self.fault(bus, "LL", q) for q in PAIRS if set(q) <= set(ph)]
        if len(ph) == 3:
            out.append(self.fault(bus, "LLL", ph))
        return out + [self.fault(bus, "LG", (p,), criteria()["fault"]["min_fault_ohm"]) for p in ph]

    # ---- devices ---------------------------------------------------------------------------
    def multiple(self, name, seen) -> float:
        """How far above pickup (or, for a fuse, above link rating) the device is."""
        d, (phase, resid) = self.devices[name], seen[name]
        if d["kind"] == "fuse":
            return max(phase.values()) / d["rating_a"]
        return max(max(phase.values()) / d["phase_pickup_a"], resid / d["ground_pickup_a"])

    def time(self, name, seen) -> float:
        d, (phase, resid) = self.devices[name], seen[name]
        if d["kind"] == "fuse":
            return fuse_time(max(phase.values()) / d["rating_a"], self.curve)
        return min(relay_time(max(phase.values()) / d["phase_pickup_a"], d["phase_dial"]), relay_time(resid / d["ground_pickup_a"], d["ground_dial"]))

    def set_dials(self):
        """Smallest dial that keeps each relay or recloser one coordination interval behind the device below it."""
        cti = self.c["coordination_s"]
        for name in sorted((n for n, d in self.devices.items() if d["kind"] != "fuse"), key=lambda n: -self.depth[n]):
            d = self.devices[name]
            for el in ("phase", "ground"):
                need = 0.5
                for x in self.faults:
                    chain = self.chain[x["bus"]]
                    if name not in chain or chain[-1] == name:
                        continue
                    below = self.time(chain[chain.index(name) + 1], x["seen"])
                    phase, resid = x["seen"][name]
                    unit = relay_time((max(phase.values()) if el == "phase" else resid) / d[f"{el}_pickup_a"], 1.0)
                    if below < INF and unit < INF:
                        need = max(need, (below + cti) / unit)
                d[f"{el}_dial"] = math.ceil(need * 10 - 1e-9) / 10


def _summary(s: Scheme) -> list[dict]:
    rows = {}
    for x in s.faults:
        b, chain = x["bus"], s.chain[x["bus"]]
        r = rows.setdefault(b, {"bus": b, "primary": chain[-1], "backup": chain[-2] if len(chain) > 1 else None, "max_a": 0.0, "min_bolted_a": INF,
                                "slowest_s": 0.0, "slowest_fault": None, "margin_s": INF, "min_multiple": INF, "sees_resistive": True, "resistive_a": INF})
        t = s.time(chain[-1], x["seen"])
        if x["ohm"]:
            r["resistive_a"] = min(r["resistive_a"], x["amps"])
            r["sees_resistive"] &= t < INF
            continue
        r["max_a"], r["min_bolted_a"] = max(r["max_a"], x["amps"]), min(r["min_bolted_a"], x["amps"])
        r["min_multiple"] = min(r["min_multiple"], s.multiple(chain[-1], x["seen"]))
        if t > r["slowest_s"]:
            r["slowest_s"], r["slowest_fault"] = t, x["fault"]
        if r["backup"]:
            r["margin_s"] = min(r["margin_s"], s.time(chain[-2], x["seen"]) - t)
    c, ph = s.c, primary_buses(s.f)
    out = []
    for b, r in rows.items():
        need = c["min_operate_x_pickup"] if s.kind[r["primary"]] != "fuse" else 2.0
        r["phases"] = "".join(PHASE[p] for p in ph[b])
        r["reach_ok"] = r["min_multiple"] >= need
        r["fast_enough"] = r["slowest_s"] <= c["max_clear_s"]
        r["coordinated"] = r["backup"] is None or r["margin_s"] >= c["coordination_s"] - 1e-6
        out.append({k: (None if v == INF else round(v, 3) if isinstance(v, float) else v) for k, v in r.items()})
    return out


def protection(network: str = "ieee13", scheme: Scheme | None = None) -> dict:
    s = scheme or Scheme(network)
    rows, c, fc = _summary(s), s.c, criteria()["fault"]
    n = len(rows)
    return {"study": "protection", "network": network, "devices": list(s.devices.values()), "rows": rows,
            "checks": {"buses": n, "reach_ok": sum(r["reach_ok"] for r in rows), "clear_in_time": sum(r["fast_enough"] for r in rows),
                       "coordinated": sum(r["coordinated"] for r in rows), "with_backup": sum(r["backup"] is not None for r in rows),
                       "resistive_seen": sum(r["sees_resistive"] for r in rows), "within_interrupting_rating": sum(r["max_a"] <= 1000 * fc["equipment_ka"] for r in rows)},
            "criteria": {**c, **fc},
            "assumptions": ["The IEEE feeders have no published protection. Device places and settings are designed here from the rules in config/criteria.yaml",
                            "Relay and recloser curves: IEEE C37.112 very inverse. Fuses: the approximate T-link curve built into OpenDSS, not a manufacturer curve",
                            "One lateral, one fuse, at the point where the line drops below three phases. No instantaneous or fast (fuse-saving) curves",
                            "Faults on transformer secondaries are not included",
                            f"Resistive fault check: line to ground through {fc['min_fault_ohm']} ohm, the value in the IEEE short-circuit case"]}


# ---- DER ---------------------------------------------------------------------------------------
def step1_capacity(network: str) -> dict[str, int]:
    p = ROOT / f"reports/hosting_capacity_{network}.csv"
    if not p.exists():
        raise ValueError("no hosting capacity results yet; run `fpa report` first")
    return {r["bus"]: int(r["hosting_kw_reverse_flow_allowed"]) for r in csv.DictReader(p.open()) if r["phases"] == "ABC" and r["bus"] not in ("150r", "rg60")}  # those two are ahead of the feeder relay


class _WithDer:
    """The scheme with one three-phase DER added as a fault source. Unity power factor, no ground source."""

    def __init__(self, s: Scheme, bus: str, kind: str):
        self.s, self.bus, self.kind, self.c = s, bus, kind, criteria()["der"]
        f = s.f
        f.cmd("solve")
        v = f.voltage(bus)[1]
        self.pu, self.ang = abs(v), math.degrees(math.atan2(v.imag, v.real))
        self.kv = f.base_kv_ln(bus) * math.sqrt(3)
        if "der" not in f.__dict__:
            f.der = True
            f.cmd(f"new vsource.der bus1={bus} phases=3 basekv={self.kv:.5f} enabled=no")
            f.cmd(f"new isource.der bus1={bus} phases=3 amps=0 enabled=no")
        f.cmd("vsource.der.enabled=no")
        f.cmd("isource.der.enabled=no")
        relays = [n for n, d in s.devices.items() if d["kind"] != "fuse"]
        ph = primary_buses(f)
        kids = {p for b, p in s.parent.items() if b in ph and len(ph[b]) == 3}
        self.ends = [b for b, p in ph.items() if len(p) == 3 and b not in kids and s.chain.get(b)]
        self.relays, self.done = relays, {}
        self.base = {k: self._look(*k) for k in self._cases()}

    def _cases(self):
        return [(b, k, q) for b in self.ends for k, qs in (("LL", PAIRS), ("LG", [(1,), (2,), (3,)])) for q in qs]

    def _look(self, b, k, q):
        return self.s.fault(b, k, q)["seen"]

    def _states(self, kw):
        f = self.s.f
        if self.kind == "synchronous":
            x = self.c["synchronous_xd_pu"] * self.kv**2 / (kw / 1000)
            f.cmd(f"vsource.der.bus1={self.bus} pu={self.pu:.6f} angle={self.ang:.4f} r1={x / 20:.6f} x1={x:.6f} r0=100000 x0=100000 enabled=yes")
            yield
        else:
            amps = self.c["inverter_fault_pu"] * kw / (math.sqrt(3) * self.kv)
            for lag in (0, 30, 45, 60, 90):  # the angle an inverter holds during a fault is not known, so the worst is kept
                f.cmd(f"isource.der.bus1={self.bus} amps={amps:.3f} angle={self.ang - lag:.4f} enabled=yes")
                yield
        f.cmd("vsource.der.enabled=no")
        f.cmd("isource.der.enabled=no")

    def check(self, kw) -> dict:
        if kw not in self.done:
            self.done[kw] = self._check(kw)
        return self.done[kw]

    def _check(self, kw) -> dict:
        s, need = self.s, self.s.c["min_operate_x_pickup"]
        cut, cut_at, low, lost, duty, back = 0.0, None, INF, set(), 0.0, {}
        head = next(n for n in self.relays if s.kind[n] == "relay")
        for _ in self._states(kw):
            for key, before in self.base.items():
                now = self._look(*key)
                for n in now:
                    if s.kind[n] == "fuse":
                        continue
                    m0, m1 = s.multiple(n, before), s.multiple(n, now)
                    primary = s.chain[key[0]][-1] == n
                    a0, a1 = max(before[n][0].values()), max(now[n][0].values())
                    if key[1] == "LL" and 100 * (1 - a1 / a0) > cut:
                        cut, cut_at = 100 * (1 - a1 / a0), f"{n}, fault at bus {key[0]}"
                    if primary:
                        low = min(low, m1)
                        if m0 >= need > m1:
                            lost.add(n)
            duty = max(duty, *(s.fault(self.bus, "LLL", (1, 2, 3))["amps"], s.fault(s.devices[head]["to"], "LLL", (1, 2, 3))["amps"]))
            # A fault behind the device: only the DER feeds current back through it
            for n in s.chain[self.bus]:
                if s.kind[n] == "fuse":
                    continue
                spot = s.devices[n]["from"]
                x = s.fault(spot, "LLL", (1, 2, 3), watch=(n,))
                m = s.multiple(n, x["seen"])
                back[n] = max(back.get(n, 0), m)
        return {"cut_pct": round(cut, 1), "cut_at": cut_at, "min_multiple": round(low, 2), "lost_reach": sorted(lost), "max_fault_a": round(duty),
                "backfeed_multiple": {k: round(v, 2) for k, v in back.items()}, "backfeed_trips": sorted(k for k, v in back.items() if v > 1)}

    def ok(self, r) -> dict[str, bool]:
        return {"reach": not r["lost_reach"], "cut": r["cut_pct"] <= self.s.c["der_reach_cut_pct"],
                "duty": r["max_fault_a"] <= 1000 * criteria()["fault"]["equipment_ka"], "backfeed": not r["backfeed_trips"]}


def _der_buses(network: str, buses: list[str], kinds, sizes: dict[str, int]) -> list[dict]:
    s, out = Scheme(network), []
    for b in buses:
        for kind in kinds:
            w = _WithDer(s, b, kind)
            top = sizes[b]
            r = w.check(top)
            ok = w.ok(r)
            limit = {}
            for k, good in ok.items():
                lo, hi = 0, top
                if good:
                    continue
                while hi - lo > 10:
                    mid = (lo + hi) // 2
                    lo, hi = (mid, hi) if w.ok(w.check(mid))[k] else (lo, mid)
                limit[k] = lo // 10 * 10
            out.append({"bus": b, "kind": kind, "kw": top, **r, "ok": ok, "limit_by_check_kw": limit, "protection_kw": min(limit.values(), default=top),
                        "first": min(limit, key=limit.get) if limit else None})
    return out


def der_impact(network: str = "ieee13", buses: list[str] | None = None, kw: int | None = None, kinds=("inverter", "synchronous")) -> dict:
    """Does the DER that passed step 1 leave the protection working? Sizes default to the step 1 limits."""
    sizes = step1_capacity(network)
    buses = list(sizes) if not buses or buses == ["all"] else [b.lower() for b in buses]
    bad = [b for b in buses if b not in sizes]
    if bad:
        raise ValueError(f"not three-phase primary buses: {bad}. Choose from {sorted(sizes)}")
    if kw is not None:
        if kw <= 0:
            raise ValueError("DER size must be above zero")
        sizes = {b: kw for b in buses}
    if len(buses) > 20:
        n = min(4, os.cpu_count() or 1)
        with ProcessPoolExecutor(max_workers=n, mp_context=get_context("spawn")) as pool:
            parts = pool.map(_der_buses, *zip(*[(network, buses[i::n], kinds, sizes) for i in range(n)]))
            rows = [r for p in parts for r in p]
    else:
        rows = _der_buses(network, buses, kinds, sizes)
    rows.sort(key=lambda r: (buses.index(r["bus"]), r["kind"]))
    c = criteria()
    return {"study": "der_protection", "network": network, "rows": rows,
            "assumptions": ["DER size is the step 1 hosting limit with reverse flow allowed, one DER at a time, three-phase buses only",
                            f"Inverter: balanced {c['der']['inverter_fault_pu']} pu current, worst of five angles from 0 to 90 degrees lagging",
                            f"Synchronous machine: {c['der']['synchronous_xd_pu']} pu subtransient reactance (assumption)",
                            "The DER is connected so that it adds no ground-fault source",
                            "Relays are not directional, so current fed back by the DER can trip them"]}


def slow_clearing_options(network: str = "ieee123") -> dict:
    """Bolted faults that clear too slowly: compare places for one more recloser, each re-solved."""
    names = {"ieee123": {(): "As designed", ("l61",): "Recloser at 60-62", ("sw2",): "Recloser at 13-152", ("sw2", "l19"): "Reclosers at 13-152 and 18-21"},
             "ieee13": {(): "As designed", ("632670",): "Recloser at 632-670"}}
    out = []
    for extra, label in names[network].items():
        r = protection(network, Scheme(network, extra))
        out.append({"option": label, "added": list(extra), "checks": r["checks"], "slowest_s": max(x["slowest_s"] for x in r["rows"]), "devices": [d for d in r["devices"] if d["kind"] != "fuse"],
                    "slow_buses": [x["bus"] for x in r["rows"] if not x["fast_enough"]]})
    return {"study": "slow_clearing_options", "network": network, "options": out}
