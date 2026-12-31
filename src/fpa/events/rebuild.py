"""Rebuilds an outage from messy records: clean, line up the clocks, order the events, locate the fault, and check the model.

Reads only the record files. It never opens truth.json; compare() does that afterwards, to score the result.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
from pathlib import Path

import numpy as np

from ..engine import PHASE, Feeder
from ..studies.protection import Scheme, relay_time
from .circuit import SOURCE, FaultBench, graph, reach

DEVICE = {"ieee13": "650632", "ieee123": "sw4"}  # the device whose log was collected
OHMS = np.r_[0, np.geomspace(0.05, 20, 18)]
PHASE_MATCH = 0.8  # how closely a meter must follow another phase before its label is questioned. Chosen on other random days than the ones in the test
CLOSE_FIT = 1.5  # a place stays on the list while its misfit is within this many times the best, plus 1% (the size of the measurement noise)


def _read(p: Path) -> list[dict]:
    return list(csv.DictReader(p.open()))


def _when(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s)


def clean_scada(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """Drop repeated rows; report gaps and frozen readings."""
    found, out, seen = [], [], set()
    for r in rows:
        if r["time"] in seen:
            continue
        seen.add(r["time"])
        out.append({"t": _when(r["time"]), **{k: float(v) for k, v in r.items() if k != "time"}})
    if len(out) < len(rows):
        found.append({"check": "Repeated rows", "file": "scada.csv", "count": len(rows) - len(out), "action": "Kept the first copy", "effect": "None on the result"})
    out.sort(key=lambda r: r["t"])
    for a, b in zip(out, out[1:]):
        s = (b["t"] - a["t"]).total_seconds()
        if s > 2:
            found.append({"check": "Missing data", "file": "scada.csv", "count": int(s) - 1, "unit": "seconds", "action": f"Left empty from {a['t']:%H:%M:%S} to {b['t']:%H:%M:%S}", "effect": "No event is dated inside the gap"})
    run = 1
    for a, b in zip(out, out[1:] + [None]):
        if b and a["v_pu"] == b["v_pu"]:
            run += 1
            continue
        if run >= 20:
            found.append({"check": "Frozen reading", "file": "scada.csv, v_pu", "count": run, "unit": "seconds", "action": f"Voltage not used until {a['t']:%H:%M:%S}", "effect": "Currents and power still change, so they are kept"})
        run = 1
    return out, found


def clean_log(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """Read phasors and fix a trip stored in kA instead of A."""
    out, found = [], []
    for r in rows:
        x = {"t": _when(r["time"]), "event": r["event"]}
        if r["ia_a"]:
            polar = lambda m, d: float(r[m]) * np.exp(1j * np.radians(float(r[d])))  # noqa: E731
            x["i"] = {k + 1: polar(f"i{p}_a", f"i{p}_deg") for k, p in enumerate("abc")}
            x["v"] = {k + 1: polar(f"v{p}_pu", f"v{p}_deg") for k, p in enumerate("abc")}
        out.append(x)
    trips = [x for x in out if x["event"] == "trip"]
    typical = float(np.median([max(map(abs, x["i"].values())) for x in trips]))
    bad = [x for x in trips if 500 < typical / max(map(abs, x["i"].values())) < 2000]
    for x in bad:
        x["i"] = {p: 1000 * z for p, z in x["i"].items()}
    if bad:
        found.append({"check": "Wrong unit", "file": "device_log.csv", "count": len(bad), "action": "Multiplied by 1,000: one trip was stored in kA", "effect": "Without this the fault would look 1,000 times too small"})
    return out, found


def edges(scada: list[dict]) -> list[tuple[dt.datetime, str]]:
    """Moments when power falls or rises by more than a tenth of its normal level, between two readings one second apart."""
    base = float(np.median([r["kw"] for r in scada[:120]]))
    amps = float(np.median([max(r["ia_a"], r["ib_a"], r["ic_a"]) for r in scada[:120]]))
    kind = lambda r: "fault" if max(r["ia_a"], r["ib_a"], r["ic_a"]) > 1.4 * amps else round(r["kw"] / base, 1)  # noqa: E731
    out = []
    for a, b in zip(scada, scada[1:]):
        if (b["t"] - a["t"]).total_seconds() > 2:
            continue
        x, y = kind(a), kind(b)
        if x == y or (x != "fault" and y != "fault" and abs(b["kw"] - a["kw"]) < 0.05 * base):
            continue
        mid = a["t"] + (b["t"] - a["t"]) / 2
        out.append((mid, "rise" if y == "fault" or (x != "fault" and b["kw"] > a["kw"]) else "drop"))
    return out


def clock_offset(log: list[dict], step: list[tuple]) -> tuple[float, float]:
    """Seconds the device clock is ahead of SCADA, and the uncertainty.

    Slides the pickup and trip times over the SCADA steps, then narrows down: each step lies between two readings one second apart."""
    ref = step[0][0]
    want = [((x["t"] - ref).total_seconds(), "drop" if x["event"] == "trip" else "rise") for x in log if x["event"] in ("trip", "pickup")]
    have = {k: np.array([(t - ref).total_seconds() for t, q in step if q == k]) for k in ("rise", "drop")}
    grid = np.arange(-300, 300, 0.25)
    best = grid[int(np.argmin([np.mean([min(2.0, np.abs(have[k] - (t - o)).min()) for t, k in want]) for o in grid]))]
    lag = [t - have[k][np.abs(have[k] - (t - best)).argmin()] for t, k in want]
    lo, hi = max(x - 0.5 for x in lag), min(x + 0.5 for x in lag)
    if lo > hi:  # the steps do not agree exactly: fall back to the middle one
        return round(float(np.median(lag)), 2), 0.5
    return round(float((lo + hi) / 2), 2), round(float((hi - lo) / 2), 2)


def fault_type(before: dict, during: dict) -> tuple[str, tuple[int, ...]]:
    d = {p: during[p] - before[p] for p in during}
    top = max(map(abs, d.values()))
    ph = tuple(p for p in d if abs(d[p]) > 0.4 * top)
    ground = abs(sum(d.values())) > 0.2 * top
    if len(ph) == 1:
        return "LG", ph
    if len(ph) == 3:
        return "LLL", ph
    return ("LLG" if ground else "LL"), ph


class Locator:
    """Tries a fault at every bus the device protects and keeps the ones that look like the measurement."""

    def __init__(self, network: str, device: str, load: float, scheme: Scheme | None = None):
        self.s = scheme or Scheme(network)
        self.zone = [b for b, c in self.s.chain.items() if c and c[-1] == device]
        self.bench = FaultBench(network, device, self.s.devices[device]["from"], load)
        self.i0, self.v0 = self.bench.healthy()
        self.phases = self.bench.f.bus_phases()

    def _miss(self, want, bus, kind, ph, r):
        di, v = want
        i1, v1 = self.bench.fault(bus, kind, ph, r)
        size = max(map(abs, di.values()))
        a = sum(abs(di[p] - (i1[p] - self.i0[p])) ** 2 for p in ph) / size**2
        return float(np.sqrt((a + sum(abs(v[p] - v1[p] / self.v0[p]) ** 2 for p in ph)) / len(ph)))

    def locate(self, i0, v0, i1, v1) -> dict:
        """Uses the change from the load current, and voltage as a share of what it was before the fault."""
        kind, ph = fault_type(i0, i1)
        turn = {p: np.exp(1j * (np.angle(self.v0[p]) - np.angle(v0[p]))) for p in ph}  # same angle reference as the model
        want = ({p: (i1[p] - i0[p]) * turn[p] for p in ph}, {p: v1[p] / v0[p] for p in ph})
        rows = []
        for b in self.zone:
            if not set(ph) <= set(self.phases.get(b, ())) or self.bench.f.base_kv_ln(b) < 1:
                continue
            m = [self._miss(want, b, kind, ph, r) for r in OHMS]
            k = int(np.argmin(m))
            lo, hi = OHMS[max(k - 1, 0)], OHMS[min(k + 1, len(OHMS) - 1)]
            for _ in range(12):  # narrow down the resistance
                c1, c2 = lo + (hi - lo) / 3, hi - (hi - lo) / 3
                if self._miss(want, b, kind, ph, c1) < self._miss(want, b, kind, ph, c2):
                    hi = c2
                else:
                    lo = c1
            r = (lo + hi) / 2
            rows.append({"bus": b, "ohm": round(float(r), 2), "misfit_pct": round(100 * min(self._miss(want, b, kind, ph, r), m[k]), 2)})
        rows.sort(key=lambda x: x["misfit_pct"])
        cut = CLOSE_FIT * rows[0]["misfit_pct"] + 1
        return {"type": kind, "phases": "".join(PHASE[p] for p in ph), "candidates": [x for x in rows if x["misfit_pct"] <= cut], "tried": len(rows)}


def check_phases(network: str, meters: list[dict], volts: list[dict]) -> list[dict]:
    """A meter should move with nearby meters on its phase. If it follows another phase much better, its label is probably wrong."""
    v = {m["meter"]: np.array([float(r[m["meter"]]) for r in volts]) for m in meters}
    v = {k: x / x.mean() - 1 for k, x in v.items()}
    label, bus = {m["meter"]: m["phase"] for m in meters}, {m["meter"]: m["bus"] for m in meters}
    f = Feeder(network)
    g, regulators = graph(f), set(f.meta["published_taps"])
    out = []
    for k, p in label.items():
        if len(p) == 3:
            continue
        far = reach(g, bus[k], regulators)  # stay on the same side of every voltage regulator, because taps move the voltage too
        ref = {}
        for q in "ABC":  # the five nearest single-phase meters on each phase
            near = sorted((x for x, y in label.items() if y == q and x != k and bus[x] in far), key=lambda x: far[bus[x]])[:5]
            if near:
                ref[q] = np.median([v[x] for x in near], axis=0)
        if len(ref) < 3:
            continue
        if len(p) == 2:
            ref = {q: (ref[q[0]] + ref[q[1]]) / 2 for q in ("AB", "BC", "CA")}
            p = {"AC": "CA", "BA": "AB", "CB": "BC"}.get(p, p)
        common = sum(ref.values()) / 3  # what all phases do together, such as a regulator step, says nothing about the phase
        c = {q: float(np.corrcoef(v[k] - common, r - common)[0, 1]) for q, r in ref.items()}
        best = max(c, key=c.get)
        if best != p and c[best] > PHASE_MATCH:
            out.append({"meter": k, "label": p, "looks_like": best, "match_label": round(c[p], 2), "match_best": round(c[best], 2)})
    return out


def check_places(meters: list[dict], msgs: list[dict], after: list[tuple[dt.datetime, set[str]]]) -> list[dict]:
    """Compare each meter's power-back time with the switching step that should have fed its bus."""
    out = []
    for m in meters:
        got = next((_when(x["time"]) for x in msgs if x["meter"] == m["meter"] and x["event"] == "power back"), None)
        lost = any(x["meter"] == m["meter"] and x["event"] == "power lost" for x in msgs)
        should = next((t for t, live in after if m["bus"] in live), None)
        if got and should is None:
            out.append({"meter": m["meter"], "bus": m["bus"], "why": f"Power came back at {got:%H:%M:%S}, but bus {m['bus']} was still switched off"})
        elif lost and should and got is None:
            out.append({"meter": m["meter"], "bus": m["bus"], "why": f"Bus {m['bus']} was fed again at {should:%H:%M}, but this meter did not report power"})
    return out


ACTIONS = {"ieee123": {"Open SW5": ("open", "sw5"), "Close tie SW7": ("close", "sw7")}, "ieee13": {"Open switch 671-692": ("open", "671692"), "Close feeder breaker": ("close", "650632")}}


def rebuild(network: str, folder: Path) -> dict:
    p = Path(folder) / network
    dev = DEVICE[network]
    raw = _read(p / "scada.csv")
    scada, issues = clean_scada(raw)
    log, more = clean_log(_read(p / "device_log.csv"))
    issues += more
    steps = edges(scada)
    off, spread = clock_offset(log, steps)
    issues.append({"check": "Wrong clock", "file": "device_log.csv", "count": 1, "action": f"Device times moved by {-off:+.1f} s to match SCADA", "effect": "Without this the device appears to trip " + ("before" if off < 0 else "after") + " the fault seen at the substation"})
    fix = lambda t: t - dt.timedelta(seconds=off)  # noqa: E731

    # Timeline
    line = []
    names = {"pickup": "Device sees the fault", "trip": "Device trips", "close": "Device closes again", "lockout": "Device locks open"}
    for x in log:
        if x["event"] in names:
            line.append({"time": fix(x["t"]), "raw": x["t"], "what": names[x["event"]], "from": "device log"})
    end = max(x["time"] for x in line)
    moved, state, after = [], {dev}, []
    f = Feeder(network)
    full = graph(f, include_open=True)
    ties = {"sw7", "sw8"} if network == "ieee123" else set()
    for r in _read(p / "switching_log.csv"):
        noted = _when(r["time"])
        near = [t for t, _ in steps if t > end and -5 <= (t - noted).total_seconds() <= 65]
        t = near[0] if near else noted
        act, sw = ACTIONS[network][r["note"]]
        (state.add(sw) if act == "open" else state.discard(sw))
        if act == "close" and sw in ties:
            ties.discard(sw)
        live = set(reach(full, SOURCE[network], state | ties))
        after.append((t, live))
        moved.append(r["note"])
        line.append({"time": t, "raw": noted, "what": r["note"], "from": "operator note" + (", time from SCADA" if near else ", to the minute")})
    line.sort(key=lambda x: x["time"])

    # Who lost power, and which device explains it
    meters, msgs = _read(p / "meters.csv"), _read(p / "meter_events.csv")
    lost = {x["meter"] for x in msgs if x["event"] == "power lost"}
    dead = set(reach(full, SOURCE[network])) - set(reach(full, SOURCE[network], {dev} | ({"sw7", "sw8"} if network == "ieee123" else set())))
    expect = [m for m in meters if m["bus"] in dead]
    heard = sum(m["meter"] in lost for m in expect)
    if heard < len(expect):
        issues.append({"check": "Silent meters", "file": "meter_events.csv", "count": len(expect) - heard, "action": "Counted as out, because the device that feeds them was open", "effect": "Counting messages alone would miss them"})
    phases = check_phases(network, meters, _read(p / "meter_voltage.csv"))
    places = check_places(meters, msgs, after)
    if phases:
        issues.append({"check": "Wrong phase label", "file": "meters.csv", "count": len(phases), "action": "; ".join(f"{x['meter']}: labelled {x['label']}, moves with {x['looks_like']}" for x in phases), "effect": "Load would be put on the wrong phase of the model"})
    if places:
        issues.append({"check": "Wrong bus", "file": "meters.csv", "count": len(places), "action": "; ".join(f"{x['meter']}: {x['why']}" for x in places), "effect": "Outage counts would be wrong for these buses"})

    # Where is the fault
    s = Scheme(network)
    f_peak = Feeder(network).solve().source_kw
    level = float(np.median([r["kw"] for r in scada[:240]])) / f_peak  # load level before the event, from SCADA
    loc = Locator(network, dev, level, s)
    pre = next(x for x in log if x["event"] == "load reading")
    trips = [x for x in log if x["event"] == "trip"]
    mean = lambda q: {k: sum(x[q][k] for x in trips) / len(trips) for k in (1, 2, 3)}  # noqa: E731
    where = loc.locate(pre["i"], pre["v"], mean("i"), mean("v"))

    # Did the device act as the model says
    picks = [x["t"] for x in log if x["event"] == "pickup"]
    took = float(np.mean([(b["t"] - a).total_seconds() for a, b in zip(picks, trips)]))
    d = s.devices[dev]
    i = mean("i")
    ph, gr = max(map(abs, i.values())) / d["phase_pickup_a"], abs(sum(i.values())) / d["ground_pickup_a"]
    tp, tg = relay_time(ph, d["phase_dial"]), relay_time(gr, d["ground_dial"])
    want, unit = min(tp, tg), "ground" if tg < tp else "phase"
    dial = took / relay_time(gr if unit == "ground" else ph, 1.0)
    same = bool(abs(took - want) <= 0.05 * want + 0.02)
    timing = {"measured_s": round(took, 3), "model_s": round(float(want), 3), "unit": unit, "model_dial": d[f"{unit}_dial"], "dial_that_fits": round(float(dial), 1), "agrees": same}
    if not same:
        issues.append({"check": "Setting differs from the model", "file": "protection model", "count": 1, "action": f"Trip took {took:.2f} s, the model says {want:.2f} s. A {unit} dial of {dial:.1f} fits, not {d[f'{unit}_dial']}", "effect": "Coordination with the device above it must be checked again"})

    # Load lost, from SCADA
    ref = float(np.median([r["kw"] for r in scada[:240]]))
    marks = [line_["time"] for line_ in line if line_["what"] == "Device locks open"] + [t for t, _ in after] + [scada[-1]["t"]]
    lost_kwh, seg = 0.0, []
    for a, b in zip(marks, marks[1:]):
        x = [r["kw"] for r in scada if a + dt.timedelta(seconds=2) < r["t"] < b - dt.timedelta(seconds=1)]
        kw = ref - float(np.median(x)) if x else 0.0
        seg.append({"from": a.isoformat(sep=" ", timespec="seconds"), "to": b.isoformat(sep=" ", timespec="seconds"), "kw_out": round(kw)})
        lost_kwh += kw * (b - a).total_seconds() / 3600
    show = lambda t: t.isoformat(sep=" ", timespec="milliseconds")  # noqa: E731
    return {"study": "event", "network": network, "synthetic": True, "device": dev, "rows_read": len(raw), "issues": issues, "clock": {"offset_s": off, "plus_minus_s": spread},
            "timeline": [{**x, "time": show(x["time"]), "raw": show(x["raw"])} for x in line], "outage": {"meters_out": len(expect), "messages": heard, "segments": seg, "energy_kwh": round(lost_kwh)},
            "fault": where, "timing": timing, "phase_labels": phases, "meter_places": places,
            "series": [[r["t"].isoformat(sep=" "), r["ia_a"], r["ib_a"], r["ic_a"], r["kw"]] for r in scada]}


def feet_between(network: str, a: str, b: str) -> float:
    f = Feeder(network)
    ties = {"sw7", "sw8"} if network == "ieee123" else set()
    return reach(graph(f), a, ties)[b]


def compare(network: str, r: dict, folder: Path) -> dict:
    """Score the reconstruction against the true story. Called after rebuild, never before."""
    t = json.loads((Path(folder) / network / "truth.json").read_text())
    p, n = t["planted"], {}
    count = lambda k: sum(x["count"] for x in r["issues"] if x["check"] == k)  # noqa: E731
    moved = {x["meter"] for x in r["meter_places"]}
    rows = [("Repeated rows", p["duplicate_rows"], count("Repeated rows")), ("Missing seconds", p["missing_seconds"], count("Missing data")), ("Frozen voltage, seconds", p["stuck_voltage_seconds"], count("Frozen reading")),
            ("Trips stored in kA", p["kA_instead_of_A"], count("Wrong unit")), ("Device clock error, s", t["clock_offset_s"], r["clock"]["offset_s"]), ("Silent meters", p["meters_silent"], count("Silent meters")),
            ("Meters with a wrong phase", ", ".join(sorted(p["wrong_phase_label"])) or "none", ", ".join(sorted(x["meter"] for x in r["phase_labels"])) or "none"),
            ("Meters at a wrong bus", ", ".join(sorted(p["wrong_bus"])) or "none", ", ".join(sorted(moved)) or "none"),
            ("Dial in the field", p["field_ground_dial"] or "same as the model", r["timing"]["dial_that_fits"] if not r["timing"]["agrees"] else "same as the model"),
            ("Fault type", f"{t['fault']['type']} {t['fault']['phases']}", f"{r['fault']['type']} {r['fault']['phases']}"), ("Fault at bus", t["fault"]["bus"], r["fault"]["candidates"][0]["bus"]),
            ("Fault resistance, ohm", t["fault"]["ohm"], r["fault"]["candidates"][0]["ohm"])]
    first = [x for x in r["timeline"] if x["what"] == "Device sees the fault"][0]["time"]
    err = (_when(first) - _when(t["timeline"][0]["time"])).total_seconds()
    return {"rows": [{"item": a, "planted": b, "found": c} for a, b, c in rows], "fault_start_error_s": round(err, 2), "distance_ft": round(feet_between(network, t["fault"]["bus"], r["fault"]["candidates"][0]["bus"])),
            "true_bus_on_list": t["fault"]["bus"] in [x["bus"] for x in r["fault"]["candidates"]]}
