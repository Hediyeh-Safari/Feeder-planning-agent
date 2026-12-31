"""Contingency, switching and restoration on the IEEE 123-bus feeder.

Topology logic picks candidate switching plans; OpenDSS solves the feeder after every single step.
"""
from __future__ import annotations

from collections import deque
from itertools import combinations

from ..config import criteria
from ..engine import Feeder
from .faults import line_currents
from .loadflow import summary, violations
from .protection import Scheme

HEALTHY_REBUILD = ("l115", "l3", "l7", "l10")  # the step 1 fix

NORMAL = {"sw1": True, "sw2": True, "sw3": True, "sw4": True, "sw5": True, "sw6": True, "sw7": False, "sw8": False}
ENDS = {"sw1": ("150r", "149"), "sw2": ("13", "152"), "sw3": ("18", "135"), "sw4": ("60", "160"),
        "sw5": ("97", "197"), "sw6": ("61", "61s"), "sw7": ("151", "300"), "sw8": ("54", "94")}
SWITCHES = tuple(NORMAL)
# Open points to other feeders in the IEEE switch table. What is behind them is not published.
EXTERNAL = {"ext250": "250", "ext450": "450", "ext350": "300"}
SECTION_OF = {"150": "SUB", "13": "S1", "60": "S2", "47": "S3", "67": "S4", "101": "S5", "610": "S6"}
SECTION_NAMES = {"S1": "head section 149-13-18-25", "S2": "152-60-66", "S3": "135-51-151", "S4": "160-67-83-95-450",
                 "S5": "197-108-300", "S6": "61s-610 transformer"}


def blocks(f: Feeder) -> list[dict]:
    """Switchable sections: buses joined by anything that is not a switch."""
    adj = {b: set() for b in f.bus_phases()}
    for e in f.branches(include_open=True):
        if e["id"].removeprefix("line.") not in SWITCHES and not e["id"].startswith("line.ext"):
            adj.setdefault(e["from"], set()).add(e["to"])
            adj.setdefault(e["to"], set()).add(e["from"])
    loads, seen, out = f.loads(), set(), []
    for b in adj:
        if b in seen:
            continue
        comp, q = {b}, deque([b])
        while q:
            for n in adj[q.popleft()] - comp:
                comp.add(n)
                q.append(n)
        seen |= comp
        name = next((s for k, s in SECTION_OF.items() if k in comp), None)
        out.append({"section": name, "buses": sorted(comp), "load_kw": round(sum(x["kw"] for x in loads if x["bus"] in comp), 1)})
    return sorted(out, key=lambda b: b["section"] or "~")


class SwitchModel:
    """Applies a switch state to the feeder and solves only what is energised."""

    def __init__(self, load_mult: float, external_ties: bool = False, tie_amps: float | None = None, rebuild: bool = False):
        tie_amps = tie_amps or criteria()["switching"]["external_tie_amps"]
        self.load_mult, self.external, self.tie_amps, self.rebuild, self.cache = load_mult, external_ties, tie_amps, rebuild, {}
        f = Feeder("ieee123", load_mult)
        self.sections = {b["section"]: b for b in blocks(f)}
        self.where = {bus: s for s, b in self.sections.items() for bus in b["buses"]}
        self.links = {sw: (self.where[a], self.where[b]) for sw, (a, b) in ENDS.items()}
        if external_ties:
            self.links |= {t: ("EXT_" + t, self.where[bus]) for t, bus in EXTERNAL.items()}
        self.total_kw = sum(b["load_kw"] for b in self.sections.values())
        self.normal = dict(NORMAL) | ({t: False for t in EXTERNAL} if external_ties else {})

    def live(self, state: dict) -> tuple[set, bool]:
        """Energised sections and whether the network is radial."""
        roots = ["SUB"] + (["EXT_" + t for t in EXTERNAL] if self.external else [])
        seen, radial = {}, True
        for root in roots:
            q = deque([(root, None)])
            while q:
                s, via = q.popleft()
                if s in seen:
                    radial = False
                    continue
                seen[s] = via
                for sw, (a, b) in self.links.items():
                    if state[sw] and sw != via and s in (a, b):
                        q.append((b if s == a else a, sw))
        return {s for s in seen if not s.startswith("EXT_")}, radial

    def solve(self, state: dict) -> dict:
        key = tuple(sorted(state.items()))
        if key not in self.cache:
            self.cache[key] = self._solve(state)
        return self.cache[key]

    def _solve(self, state: dict) -> dict:
        live, radial = self.live(state)
        f = Feeder("ieee123", self.load_mult)
        if self.rebuild:
            for ln in HEALTHY_REBUILD:
                f.reconductor(ln)
        for sw in NORMAL:
            f.cmd(f"line.{sw}.enabled={'yes' if state[sw] else 'no'}")
        for t, bus in (EXTERNAL.items() if self.external else ()):
            if state[t]:
                f.cmd(f"new vsource.{t} bus1={t} basekv=4.16 pu=1.0 angle=0 r1=0 x1=0.0001 r0=0 x0=0.0001")
                f.cmd(f"new line.{t} bus1={t} bus2={bus} switch=yes r1=1e-3 r0=1e-3 x1=0 x0=0 c1=0 c0=0 length=0.001")
        dead = {b for b, s in self.where.items() if s not in live}
        for ld in f.loads():
            if ld["bus"] in dead:
                f.cmd(f"load.{ld['id']}.enabled=no")
        for cap, bus in (("c83", "83"), ("c88a", "88"), ("c90b", "90"), ("c92c", "92")):
            if bus in dead:
                f.cmd(f"capacitor.{cap}.enabled=no")
        if not state["sw4"] or "S1" not in live:  # regulator 160-160r is not being fed from its source side
            for r in ("creg4a", "creg4b", "creg4c"):
                f.cmd(f"regcontrol.{r}.enabled=no")
            for t in ("reg4a", "reg4b", "reg4c"):
                f.cmd(f"transformer.{t}.wdg=2 tap=1.0")
        s = f.solve()
        s.v_pu = {k: v for k, v in s.v_pu.items() if self.where.get(k[0]) in live}
        v = violations(s)
        for t in EXTERNAL if self.external else ():
            if state[t] and max(s.line_amps[t]) > self.tie_amps:
                v.append({"type": "tie_over_assumed_capacity", "element": t, "phase": None,
                          "value": round(max(s.line_amps[t]), 1), "limit": self.tie_amps, "unit": "A"})
        kw = sum(self.sections[x]["load_kw"] for x in live)
        carried = {}
        for sw in ("sw1", "sw3", "sw4"):
            if state[sw] and self.links[sw][0] in live | {"SUB"}:
                ph, res = line_currents(f, sw)
                carried[sw] = {"phase_a": round(max(ph.values()), 1), "residual_a": round(res, 1)}
        return {"live_sections": sorted(live - {"SUB"}), "energised_kw": round(kw, 1),
                "unserved_kw": round(self.total_kw - kw, 1), "radial": radial, "violations": v, "carried": carried,
                "source_kw": round(s.source_kw, 1), "losses_kw": round(s.loss_kw, 1),
                **{k: summary(s)[k] for k in ("vmin_pu", "vmin_at", "vmax_pu", "max_line_loading_pct", "max_loaded_line")}}

    def tie_difference(self, state: dict, sw: str) -> dict:
        """Voltage across an open switch, percent of nominal. Checked before closing into a parallel."""
        self._solve(state)
        f = Feeder._active
        a, b = (f.voltage(x) for x in ENDS[sw])
        return {"switch": sw, "max_diff_pct": round(100 * max(abs(a[p] - b[p]) for p in a if p in b), 2)}


# Which step 2 device clears a fault in each section
TRIPS = {"S1": "sw1", "S2": "sw1", "S3": "sw3", "S4": "sw4", "S5": "sw4"}


def _describe(op, sw):
    a, b = ENDS.get(sw, (sw, EXTERNAL.get(sw)))
    return f"{op} {sw.upper()} ({a}-{b})" if sw in ENDS else f"{op} the tie to another feeder at bus {b}"


def plan_restoration(section: str, load_mult: float = 1.0, external_ties: bool = False, rebuild: bool = False, model: SwitchModel | None = None) -> dict:
    """A permanent fault in one section: isolate it, then restore the healthy sections behind it."""
    m = model or SwitchModel(load_mult, external_ties, rebuild=rebuild)
    section = section.upper()
    if section not in TRIPS:
        raise ValueError(f"unknown section {section!r}; choose from { {k: SECTION_NAMES[k] for k in TRIPS} }")
    state = dict(m.normal)
    before = m.solve(state)
    # The step 2 device upstream of the fault trips, then the switches at the section boundary are opened.
    trip = TRIPS[section]
    cur = dict(state, **{trip: False})
    steps = [("trip", cur, f"{'Feeder relay' if trip == 'sw1' else 'Recloser'} trips on the fault, {_describe('opening', trip)}")]
    boundary = [sw for sw, (a, b) in m.links.items() if section in (a, b) and state[sw] and sw not in (trip, "sw6")]
    for sw in boundary:
        cur = dict(cur, **{sw: False})
        steps.append(("isolate", cur, _describe("Open", sw)))
    if section not in m.links[trip]:
        cur = dict(cur, **{trip: True})
        steps.append(("reclose", cur, _describe("Close", trip)))
    isolated = cur
    base_live, _ = m.live(isolated)
    dead = set(m.sections) - base_live - {section, "SUB"}
    ties = [sw for sw in m.links if not m.normal[sw] and sw != "sw8" and section not in m.links[sw]]
    cuts = [sw for sw in NORMAL if isolated[sw] and set(m.links[sw]) & dead]
    options, rejected = [], []
    for n in (1, 2):
        for close in combinations(ties, n):
            for nc in (0, 1):
                for cut in combinations(cuts, nc):
                    st = dict(isolated, **{s: True for s in close}, **{s: False for s in cut})
                    live, radial = m.live(st)
                    if not radial or section in live or len(live) <= len(base_live):
                        continue
                    r = m.solve(st)
                    (rejected if r["violations"] else options).append({"open": list(cut), "close": list(close), **r})
    key = lambda o: (-o["energised_kw"], len(o["open"]) + len(o["close"]), o["max_line_loading_pct"])
    options.sort(key=key)
    rejected.sort(key=key)
    after_isolation = m.solve(isolated)
    best = options[0] if options and options[0]["energised_kw"] > after_isolation["energised_kw"] else None
    if best:
        for sw in best["open"]:
            cur = dict(cur, **{sw: False})
            steps.append(("sectionalise", cur, _describe("Open", sw)))
        for sw in best["close"]:
            cur = dict(cur, **{sw: True})
            steps.append(("restore", cur, _describe("Close", sw)))
    seq = []
    for i, (phase, st, text) in enumerate(steps, 1):
        r = m.solve(st) if m.live(st)[0] - {"SUB"} else {"live_sections": [], "energised_kw": 0.0, "unserved_kw": round(m.total_kw, 1), "violations": []}
        seq.append({"step": i, "phase": phase, "action": text, "closed": sorted(k for k, on in st.items() if on), "live": r["live_sections"], "energised_kw": r["energised_kw"], "unserved_kw": r["unserved_kw"],
                    "vmin_pu": r.get("vmin_pu"), "max_line_loading_pct": r.get("max_line_loading_pct"), "violations": len(r["violations"])})
    final = best or after_isolation
    final_state = cur
    lost = m.sections[section]["load_kw"]
    healthy = round(sum(m.sections[s]["load_kw"] for s in dead), 1)
    trim = lambda o: {k: v for k, v in o.items() if k != "live_sections"} | {"violations": o["violations"][:4]}
    return {
        "study": "restoration", "network": "ieee123", "load_mult": load_mult, "faulted_section": section,
        "section_name": SECTION_NAMES[section], "pre_fault": {"served_kw": before["energised_kw"], "violations": len(before["violations"])},
        "faulted_section_kw": lost, "healthy_kw_behind_fault": healthy,
        "healthy_kw_restored": round(final["energised_kw"] - after_isolation["energised_kw"], 1),
        "unserved_after_switching_kw": final["unserved_kw"], "sequence": seq,
        "restored_fully": bool(best) and best["energised_kw"] - after_isolation["energised_kw"] >= healthy - 0.1 if healthy else None,
        "final_state": trim(final), "protection": protection_after(final["carried"]), "final_switches": sorted(k for k, on in final_state.items() if on), "alternatives": [trim(o) for o in options[1:4]], "rejected_for_violations": [trim(o) for o in rejected[:4]],
        "assumptions": [
            "Every switch in the IEEE switch table can be operated under load; SW1, SW3 and SW4 also act as the step 2 relay and reclosers",
            "SW8 (54-94) is single-phase, so it is never used to pick up a three-phase section",
            "No cold load pickup is applied. After a long outage, re-run with a higher load multiplier",
        ] + ([f"Ties to other feeders (250, 450, 300-350) are assumed live at 1.0 pu and good for {m.tie_amps:.0f} A. Not published data."]
             if external_ties else ["Ties to other feeders are left out because what is behind them is not published"]),
    }


def device_settings() -> dict:
    """The step 2 relay and recloser settings. They were designed for the normal switch positions."""
    if "d" not in _SETTINGS:
        _SETTINGS["d"] = {k: d for k, d in Scheme("ieee123").devices.items() if d["kind"] != "fuse"}
    return _SETTINGS["d"]


_SETTINGS: dict = {}


def protection_after(carried: dict) -> list[dict]:
    """Would a relay or recloser trip on the load it carries after switching?"""
    out = []
    for n, d in device_settings().items():
        if n not in carried:
            continue
        c = carried[n]
        out.append({"device": f"{d['kind']} {d['from']}-{d['to']}", "phase_a": c["phase_a"], "phase_pickup_a": d["phase_pickup_a"],
                    "residual_a": c["residual_a"], "ground_pickup_a": d["ground_pickup_a"],
                    "trips_on_load": c["phase_a"] >= d["phase_pickup_a"] or c["residual_a"] >= d["ground_pickup_a"]})
    return out


def load_sweep(section: str, levels: tuple[float, ...] = (0.5, 0.6, 0.7, 0.8, 0.9, 1.0), rebuild: bool = False) -> list[dict]:
    """How much of the healthy load behind the fault can be picked up at each load level."""
    out = []
    for x in levels:
        r = plan_restoration(section, x, rebuild=rebuild)
        out.append({"load_mult": x, "healthy_kw": r["healthy_kw_behind_fault"], "restored_kw": r["healthy_kw_restored"],
                    "protection_trips": [x["device"] for x in r["protection"] if x["trips_on_load"]], "restored_pct": round(100 * r["healthy_kw_restored"] / r["healthy_kw_behind_fault"]) if r["healthy_kw_behind_fault"] else None})
    return out


def switch_13(load_mult: float = 1.0) -> dict:
    """The 13-bus feeder has one switch (671-692) and no ties, so it can only isolate."""
    beyond = {"692", "675"}
    f = Feeder("ieee13", load_mult)
    loads = f.loads()
    out_kw = round(sum(x["kw"] for x in loads if x["bus"] in beyond), 1)
    total = round(sum(x["kw"] for x in loads), 1)
    f.cmd("line.671692.enabled=no")
    for x in loads:
        if x["bus"] in beyond:
            f.cmd(f"load.{x['id']}.enabled=no")
    f.cmd("capacitor.cap1.enabled=no")
    s = f.solve()
    s.v_pu = {k: v for k, v in s.v_pu.items() if k[0] not in beyond}
    return {"study": "switching_13", "network": "ieee13", "load_mult": load_mult, "total_kw": total,
            "rows": [{"faulted_section": "A", "section_name": "main feeder up to switch 671-692", "unserved_kw": total, "action": "None: every bus depends on this section"},
                     {"faulted_section": "B", "section_name": "692 and 675, beyond the switch", "unserved_kw": out_kw, "action": "Open switch 671-692",
                      "violations": len(violations(s)), "remaining": [v["element"] for v in violations(s)], **{k: summary(s)[k] for k in ("vmin_pu", "vmin_at", "max_line_loading_pct")}}],
            "assumptions": ["The switch 671-692 can be opened before the feeder is closed again", "IEEE publishes no tie to another feeder"]}


def n1_scan(load_mult: float = 1.0, external_ties: bool = False) -> dict:
    rows = []
    for s in ("S1", "S2", "S3", "S4", "S5"):
        r = plan_restoration(s, load_mult, external_ties)
        rows.append({k: r[k] for k in ("faulted_section", "section_name", "faulted_section_kw", "healthy_kw_behind_fault",
                                       "healthy_kw_restored", "unserved_after_switching_kw")}
                    | {"actions": [x["action"] for x in r["sequence"] if x["phase"] in ("sectionalise", "restore")],
                       "vmin_pu": r["final_state"].get("vmin_pu"), "max_line_loading_pct": r["final_state"].get("max_line_loading_pct"),
                       "blocked_by": sorted({f"{v['type']}:{v['element']}" for o in r["rejected_for_violations"][:1] for v in o["violations"]})
                       if r["healthy_kw_restored"] < r["healthy_kw_behind_fault"] else []})
    return {"study": "n1_scan", "network": "ieee123", "load_mult": load_mult, "external_ties": external_ties, "rows": rows,
            "fully_restorable": [r["faulted_section"] for r in rows if r["healthy_kw_restored"] >= r["healthy_kw_behind_fault"]]}


def planned_transfer(load_mult: float = 0.7) -> dict:
    """Move S5 from SW5 to SW7 without an interruption: close the tie, then open the old feed."""
    m = SwitchModel(load_mult)
    st = dict(m.normal)
    diff = m.tie_difference(st, "sw7")
    steps = [("Normal state", st), (_describe("Close", "sw7") + ", feeder briefly looped", dict(st, sw7=True)),
             (_describe("Open", "sw5"), dict(st, sw7=True, sw5=False))]
    seq = []
    for i, (t, s) in enumerate(steps):
        r = m.solve(s)
        seq.append({"step": i, "action": t, "radial": r["radial"], "unserved_kw": r["unserved_kw"], "vmin_pu": r["vmin_pu"],
                    "max_line_loading_pct": r["max_line_loading_pct"], "max_loaded_line": r["max_loaded_line"], "violations": len(r["violations"])})
    return {"study": "planned_transfer", "network": "ieee123", "load_mult": load_mult, "voltage_across_open_tie": diff, "sequence": seq,
            "acceptable": all(x["violations"] == 0 and x["unserved_kw"] == 0 for x in seq),
            "assumptions": ["Both ends of the tie come from the same substation bus, so closing it makes a loop, not a parallel of two sources",
                            "Loop closing is judged on voltage difference and loading only; protection during the loop is not studied"]}
