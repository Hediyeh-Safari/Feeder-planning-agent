"""Makes SYNTHETIC records of one outage, with known mistakes planted in them. No utility data is used.

The true story is written to truth.json. The reconstruction in rebuild.py never opens that file.
"""
from __future__ import annotations

import csv
import datetime as dt
import json

import numpy as np

from ..config import ROOT
from ..engine import PHASE, Feeder
from ..studies.protection import Scheme, relay_time
from .circuit import FaultBench, state

FOLDER = ROOT / "data/events"
DAY = dt.datetime(2026, 7, 14)
RECLOSE = (5.0, 15.0)  # seconds the recloser waits before each try. ASSUMPTION
CASES = {
    "ieee123": {"seed": 11, "load": 0.70, "device": "sw4", "bus": "87", "kind": "LG", "phases": (2,), "ohm": 1.0, "start": "17:22:08.350", "field_ground_dial": 1.3,
                "clock_offset_s": -43.6, "steps": [("17:46:20", "open", "sw5", "Open SW5"), ("17:51:35", "close", "sw7", "Close tie SW7")],
                "swapped": ["s86b", "s94a"], "moved": ("s102c", "s76a")},
    "ieee13": {"seed": 12, "load": 0.75, "device": "650632", "bus": "675", "kind": "LL", "phases": (2, 3), "ohm": 0.2, "start": "06:41:33.120", "field_ground_dial": None,
               "clock_offset_s": 71.2, "steps": [("07:04:10", "open", "671692", "Open switch 671-692"), ("07:09:45", "close", "650632", "Close feeder breaker")],
               "swapped": ["646"], "moved": None},
}


def _t(text: str) -> dt.datetime:
    return dt.datetime.combine(DAY.date(), dt.time.fromisoformat(text))


def _write(path, head, rows):
    with path.open("w", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(head)
        w.writerows(rows)


def _stamp(t: dt.datetime, digits: int = 3) -> str:
    return t.isoformat(sep=" ", timespec="milliseconds")[: 23 if digits else 19]


def _day_voltages(network: str, load: float, rng) -> tuple[list[dict], np.ndarray]:
    """Meter voltages every 15 minutes for the day before. Load moves differently on each phase."""
    f = Feeder(network)
    loads = f.loads()
    drift = np.cumsum(rng.normal(0, 0.035, (96, 3)), axis=0)
    drift -= drift.mean(axis=0)
    out = np.zeros((96, len(loads)))
    import opendssdirect as dss
    for k in range(96):
        day = load * (0.72 + 0.28 * np.sin((k / 96 - 0.4) * 2 * np.pi))
        for x in loads:
            dss.Loads.Name(x["id"])
            m = day * (1 + np.mean([drift[k, p - 1] for p in x["phases"]])) * (1 + rng.normal(0, 0.02))
            pf = dss.Loads.PF()
            dss.Loads.kW(x["kw"] * max(m, 0.05))
            dss.Loads.PF(pf)
        s = f.solve()
        for j, x in enumerate(loads):
            out[k, j] = np.mean([s.v_pu[(x["bus"], p)] for p in x["phases"]])
    out *= 1 + rng.normal(0, 0.006, len(loads))  # each service has its own small voltage drop
    return loads, out * (1 + rng.normal(0, 0.0005, out.shape))


def make_records(network: str, folder=None) -> dict:
    c = CASES[network]
    rng = np.random.default_rng(c["seed"])
    out = (folder or FOLDER) / network
    out.mkdir(parents=True, exist_ok=True)
    t0, dev = _t(c["start"]), c["device"]

    # 1. The true event: currents from OpenDSS, clearing time from the relay curve with the settings in the field
    sch = Scheme(network)
    d = dict(sch.devices[dev])
    if c["field_ground_dial"]:
        d["ground_dial"] = c["field_ground_dial"]
    own = {n: float(c["load"] * rng.uniform(0.8, 1.2)) for n in Feeder(network).base_kw}  # every load differs from the average the reconstruction will assume
    bench = FaultBench(network, dev, d["from"], own)
    i0, v0 = bench.healthy()
    i1, v1 = bench.fault(c["bus"], c["kind"], c["phases"], c["ohm"])
    resid = abs(sum(i1.values()))
    clear = min(relay_time(max(map(abs, i1.values())) / d["phase_pickup_a"], d["phase_dial"]), relay_time(resid / d["ground_pickup_a"], d["ground_dial"]))
    t, story, trips = t0, [("fault starts", t0)], []
    for k in range(len(RECLOSE) + 1):
        pick, trip = t, t + dt.timedelta(seconds=clear)
        trips.append((pick, trip))
        story.append((f"trip {k + 1}", trip))
        if k < len(RECLOSE):
            t = trip + dt.timedelta(seconds=RECLOSE[k])
            story.append((f"reclose {k + 1}", t))
    story.append(("lockout", trips[-1][1]))

    # 2. Feeder states between the steps
    head = "sw1" if network == "ieee123" else "650632"
    if head == dev:
        i_head = [abs(i1[p]) for p in (1, 2, 3)]
    else:
        far = FaultBench(network, head, sch.devices[head]["from"], own)
        i_head = [abs(x) for x in far.fault(c["bus"], c["kind"], c["phases"], c["ohm"])[0].values()]
    normal, tripped = state(network, c["load"]), state(network, c["load"], (dev,))
    spans = [(None, normal, "before")]
    for k, (pick, trip) in enumerate(trips):
        spans += [(pick, {"kw": normal["kw"], "amps": i_head}, "fault"), (trip, tripped, "open")]
    opened, closed, last = [dev], [], tripped
    for when, act, sw, label in c["steps"]:
        (opened.append(sw) if act == "open" else closed.append(sw))
        if act == "close" and sw in opened:
            opened.remove(sw)
            closed.remove(sw)
        last = state(network, c["load"], tuple(opened), tuple(closed))
        spans.append((_t(when), last, label))
        story.append((label, _t(when)))

    # 3. Substation SCADA, one reading a second. Its clock is taken as correct
    begin, end = t0.replace(microsecond=0) - dt.timedelta(minutes=5), _t(c["steps"][-1][0]) + dt.timedelta(minutes=5)
    rows, wander = [], 0.0
    for k in range(int((end - begin).total_seconds())):
        now = begin + dt.timedelta(seconds=k)
        s = next(s for a, s, _ in reversed(spans) if a is None or a <= now)
        wander = 0.98 * wander + rng.normal(0, 0.0008)
        g = lambda e=0.004: (1 + wander) * (1 + rng.normal(0, e))  # noqa: E731
        rows.append([_stamp(now, 0), *(round(a * g(), 1) for a in s["amps"]), round(s["kw"] * g(), 1), round(1 + rng.normal(0, 0.0006), 4)])
    n = len(rows)
    stuck = int(n * 0.72)
    for k in range(stuck, stuck + 90):
        rows[k][5] = rows[stuck][5]
    gap = int(n * 0.55)
    dup = sorted(rng.choice(np.arange(20, gap - 20), 12, replace=False).tolist())
    keep = [r for k, r in enumerate(rows) for r in ([r, list(r)] if k in dup else [r]) if not gap <= k < gap + 25]
    _write(out / "scada.csv", ["time", "ia_a", "ib_a", "ic_a", "kw", "v_pu"], keep)

    # 4. Device log, on its own wrong clock. The second trip was stored in kA
    off = dt.timedelta(seconds=c["clock_offset_s"])
    log = []
    ang = lambda z: round(float(np.degrees(np.angle(z))), 2)  # noqa: E731
    seq = 0
    for k, (pick, trip) in enumerate(trips):
        noise = lambda z: z * (1 + rng.normal(0, 0.01)) * np.exp(1j * np.radians(rng.normal(0, 0.5)))  # noqa: E731
        i, v = {p: noise(z) for p, z in i1.items()}, {p: noise(z) for p, z in v1.items()}
        scale = 0.001 if k == 1 else 1
        if k == 0:
            log.append([_stamp(pick + off - dt.timedelta(seconds=1)), "load reading", *(x for p in (1, 2, 3) for x in (round(abs(i0[p]), 1), ang(i0[p]))), *(x for p in (1, 2, 3) for x in (round(abs(v0[p]), 4), ang(v0[p])))])
        log.append([_stamp(pick + off), "pickup"] + [""] * 12)
        log.append([_stamp(trip + off), "trip", *(x for p in (1, 2, 3) for x in (round(abs(i[p]) * scale, 4 if scale < 1 else 1), ang(i[p]))), *(x for p in (1, 2, 3) for x in (round(abs(v[p]), 4), ang(v[p])))])
        if k < len(RECLOSE):
            log.append([_stamp(trips[k + 1][0] + off - dt.timedelta(milliseconds=4)), "close"] + [""] * 12)
        seq += 1
    log.append([_stamp(trips[-1][1] + off + dt.timedelta(milliseconds=6)), "lockout"] + [""] * 12)
    _write(out / "device_log.csv", ["time", "event"] + [f"{q}{p}_{u}" for q, us in (("i", ("a", "deg")), ("v", ("pu", "deg"))) for p in "abc" for u in us], log)

    # 5. Smart meters: phase labels, power-lost and power-back messages
    loads, volts = _day_voltages(network, c["load"], rng)
    label = {x["id"]: "".join(PHASE[p] for p in x["phases"]) for x in loads}
    where = {x["id"]: x["bus"] for x in loads}
    turn = {"A": "B", "B": "C", "C": "A", "AB": "BC", "BC": "CA", "AC": "AB", "CA": "AB"}
    truth_phase = {m: label[m] for m in c["swapped"]}
    for m in c["swapped"]:
        label[m] = turn[label[m]]
    truth_bus = {}
    if c["moved"]:
        a, b = c["moved"]
        truth_bus = {a: where[a], b: where[b]}
        where[a], where[b] = where[b], where[a]
    _write(out / "meters.csv", ["meter", "bus", "phase", "kw_at_peak"], [[x["id"], where[x["id"]], label[x["id"]], x["kw"]] for x in loads])
    _write(out / "meter_voltage.csv", ["time"] + [x["id"] for x in loads], [[_stamp(DAY - dt.timedelta(days=1) + dt.timedelta(minutes=15 * k), 0), *(round(v, 4) for v in volts[k])] for k in range(96)])
    msgs, silent = [], []
    for x in loads:
        if x["bus"] in tripped["live"]:
            continue
        if rng.random() < 0.15:
            silent.append(x["id"])
        else:
            msgs.append((trips[-1][1] + dt.timedelta(seconds=float(rng.uniform(20, 75))), x["id"], "power lost"))
        back = next((a for a, s, _ in spans if a and a > trips[-1][1] and x["bus"] in s.get("live", ())), None)
        if back:
            msgs.append((back + dt.timedelta(seconds=float(rng.uniform(5, 60))), x["id"], "power back"))
    _write(out / "meter_events.csv", ["time", "meter", "event"], [[_stamp(a, 0), m, e] for a, m, e in sorted(msgs)])

    # 6. The operator's notes, to the minute
    _write(out / "switching_log.csv", ["time", "note"], [[_stamp(_t(w).replace(second=0), 0)[:16], label_] for w, _, _, label_ in c["steps"]])

    truth = {"note": "SYNTHETIC. The true story behind the records in this folder. rebuild.py does not read this file.", "network": network, "load_mult": c["load"], "device": dev,
             "fault": {"bus": c["bus"], "type": c["kind"], "phases": "".join(PHASE[p] for p in c["phases"]), "ohm": c["ohm"]}, "clearing_s": round(clear, 3), "clock_offset_s": c["clock_offset_s"],
             "timeline": [{"time": _stamp(b), "what": a} for a, b in story], "lost_kw": tripped["lost_kw"], "lost_kw_after_switching": last["lost_kw"],
             "planted": {"duplicate_rows": len(dup), "missing_seconds": 25, "stuck_voltage_seconds": 90, "kA_instead_of_A": 1, "meters_silent": len(silent), "wrong_phase_label": truth_phase, "wrong_bus": truth_bus,
                         "field_ground_dial": c["field_ground_dial"]}}
    (out / "truth.json").write_text(json.dumps(truth, indent=1) + "\n")
    return truth


if __name__ == "__main__":
    for name in CASES:
        print(json.dumps(make_records(name), indent=1))
