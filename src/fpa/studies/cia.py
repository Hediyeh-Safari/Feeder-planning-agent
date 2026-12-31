"""Draft of a Connection Impact Assessment (CIA) for one DER application in Ontario.

The tool sorts the application, runs every check in OpenDSS and drafts the result. An engineer decides.
Rules, limits and where they come from: config/ontario_rules.yaml.
"""
from __future__ import annotations

import datetime as dt
import math
from functools import lru_cache
from pathlib import Path

import yaml

from ..config import ROOT, criteria, voltage_band
from ..engine import Feeder
from .faults import fault_table
from .hosting import primary_buses
from .protection import der_impact

NEEDED = {"application_form": ("Application form", "package"), "single_line_diagram": ("Single line diagram", "package"), "engineer_stamp": ("Engineer's stamp on the drawing", "drawing"),
          "protection_philosophy": ("Protection philosophy", "package"), "payment": ("Payment for the study", "package"), "transformer_data": ("Transformer data", "drawing"), "generator_data": ("Generator or inverter data", "drawing")}
KINDS = {"solar": "inverter", "storage": "inverter", "synchronous": "synchronous"}
PHASES = {"A": 1, "B": 2, "C": 3}
NAMES = {"voltage": "Voltage at the connection point", "voltage_drop": "Voltage not lower than before", "largest_unit": "Voltage change when the largest unit connects", "whole_trip": "Voltage change if the whole site trips",
         "unbalance": "Voltage unbalance from the DER alone", "thermal": "Line and transformer loading", "charging": "If the battery charges at peak", "power_factor": "Power factor", "short_circuit": "Fault current", "protection": "Relays and reclosers still work",
         "reverse_flow": "Reverse flow at the substation", "transfer_trip": "Transfer trip", "monitoring": "Power quality monitoring"}


@lru_cache
def rules() -> dict:
    return yaml.safe_load((ROOT / "config/ontario_rules.yaml").read_text())


def cite(rule: str) -> dict:
    r = rules()["rules"][rule]
    d = rules()["documents"][r["doc"]]
    return {"rule": r["text"], "document": d["name"], "short": d["short"], "section": r["section"], "date": d["date"], "url": d["url"]}


def load_application(path: str | Path) -> dict:
    a = yaml.safe_load(Path(path).read_text())
    a["received"] = dt.date.fromisoformat(str(a["received"]))
    a["bus"] = str(a["bus"]).lower()
    if a["technology"] not in KINDS:
        raise ValueError(f"unknown technology {a['technology']!r}; choose from {sorted(KINDS)}")
    if a["kw"] <= 0 or a["units"] < 1:
        raise ValueError("size and number of units must be above zero")
    return a


def categorise(kw: float, kv: float) -> str:
    """Size class: DERCP Table 1."""
    if kw <= 12:
        return "micro"
    if kw <= (500 if kv < 15 else 1000):
        return "small"
    return "mid-sized" if kw <= 10000 else "large"


def study_days(category: str, simplified: bool = False, upstream: bool = False, reinforcement: bool = False) -> int:
    if simplified:
        return 30
    if category == "small":
        return 90 if reinforcement else 75 if upstream else 60
    return {"mid-sized": 60, "large": 90}[category] + (15 if upstream else 0)


def route(a: dict, kv: float) -> dict:
    cat = categorise(a["kw"], kv)
    top = 30 if len(a["phases"]) == 1 else 50 if kv < 15 else 100
    simple = cat == "small" and a["kw"] <= top
    upstream = cat in ("mid-sized", "large")
    out = {"category": cat, "feeder_kv": round(kv, 2), "simplified": simple, "studies": ["none"] if cat == "micro" else ["distributor"] + (["transmitter"] if upstream else []) + (["IESO System Impact Assessment"] if cat == "large" else []),
           "sources": [cite("category"), cite("study_days")] + ([cite("simplified")] if simple else [])}
    if cat != "micro":
        out["study_days"] = study_days(cat, simple, upstream)
    return out


def completeness(a: dict) -> list[dict]:
    return [{"item": label, "ok": bool(a["documents"].get(k)), **cite(rule)} for k, (label, rule) in NEEDED.items()]


class Site:
    """The feeder at one load level, with a DER of any size at the applicant's bus."""

    def __init__(self, network: str, bus: str, phases: tuple[int, ...], mult: float):
        self.f, self.bus = Feeder(network, mult), bus
        self.before = self.f.solve()
        self.taps = self.before.taps
        self.f.add_der("cia", bus, 0.001, 1.0, phases)
        self.three = [b for b, p in primary_buses(self.f).items() if len(p) == 3]

    def _solve(self, kw: float, pf: float, regulators: bool):
        f = self.f
        f.cmd(f"generator.cia.kw={kw or 0.001} pf={pf}")
        f.release_controls() if regulators else f.freeze_controls()
        return f.solve()

    def _pcc(self, s) -> dict[int, float]:
        return {p: v for (b, p), v in s.v_pu.items() if b == self.bus}

    def measure(self, kw: float, pf: float, units: int) -> dict:
        f = self.f
        for t, tap in self.taps.items():  # start from the taps the feeder had before the DER
            f.cmd(f"transformer.{t}.wdg=2 tap={tap}")
        v0 = self._pcc(self.before)
        one, allon = self._pcc(self._solve(kw / units, pf, False)), self._pcc(self._solve(kw, pf, False))
        on = self._solve(kw, pf, True)
        seq = {b: f.sequence(b) for b in self.three}
        von = self._pcc(on)
        voff = self._pcc(self._solve(0, 1.0, False))
        unb = max((100 * abs(seq[b][1] - f.sequence(b)[1]) / abs(seq[b][0]), b) for b in self.three)
        load = {}
        for old, new in ((self.before.loading, on.loading), (self.before.xfmr_loading, on.xfmr_loading)):
            load |= {k: v for k, v in new.items() if v > 100 and v > old.get(k, 0) + 1}  # an old overload counts only if the DER makes it worse
        all_v = [(v, *k) for k, v in on.v_pu.items()]
        return {"v_pcc": (min(von.values()), max(von.values())), "v_feeder": (min(all_v), max(all_v)), "v_change": min(allon[p] - v0[p] for p in v0),
                "largest_unit_pct": 100 * max(abs(one[p] - v0[p]) for p in v0), "trip_pct": 100 * max(abs(von[p] - voff[p]) for p in von), "unbalance_pct": unb,
                "worst_load": max(((v, k) for k, v in load.items()), default=max((v, k) for k, v in (on.loading | on.xfmr_loading).items())), "source_kw": on.source_kw, "over": load}


class Assessment:
    def __init__(self, a: dict):
        self.a = a
        f = Feeder(a["network"])
        ok = primary_buses(f)
        self.ph = tuple(PHASES[p] for p in a["phases"])
        if a["bus"] not in ok or not set(self.ph) <= set(ok[a["bus"]]):
            raise ValueError(f"bus {a['bus']} with phases {a['phases']} is not a medium-voltage connection point on {a['network']}")
        self.kv = round(f.base_kv_ln(a["bus"]) * math.sqrt(3), 2)
        self.peak_kw = sum(f.base_kw.values())
        m = rules()["minimum_load"]
        self.low = m["solar"] if a["technology"] == "solar" else m["any_time"]
        self.kind = KINDS[a["technology"]]

    def checks(self, kw: float, pf: float | None = None) -> list[dict]:
        a, pf = self.a, self.a["power_factor"] if pf is None else pf
        lo_v, hi_v, _ = voltage_band()
        R = rules()["rules"]
        m = {}
        for name, mult in (("light load", self.low), ("peak load", 1.0)):
            m[name] = Site(a["network"], a["bus"], self.ph, mult).measure(kw, pf, a["units"])
        charge = {"charging at peak": Site(a["network"], a["bus"], self.ph, 1.0).measure(-kw, 1.0, a["units"])} if a["technology"] == "storage" else {}
        out = []

        def add(rule, value, limit, status, note=""):
            out.append({"id": rule, "check": NAMES[rule], "value": value, "limit": limit, "status": status, "note": note, **cite(rule)})

        def worst(key):
            return max((x[key], n) for n, x in m.items())

        lo, hi = min(x["v_pcc"][0] for x in m.values()), max(x["v_pcc"][1] for x in m.values())
        wide = max((x["v_feeder"][1], n) for n, x in m.items())
        good = lo_v <= lo and hi <= hi_v
        add("voltage", f"{lo:.3f} to {hi:.3f} pu", f"{lo_v} to {hi_v} pu", "met" if good and wide[0][0] <= hi_v else "not met",
            "" if wide[0][0] <= hi_v else f"Highest voltage on the feeder: {wide[0][0]:.3f} pu at bus {wide[0][1]}, {wide[1]}")
        d = min(x["v_change"] for x in m.values())
        add("voltage_drop", f"{100 * d:+.1f}%", "0% or higher", "met" if d >= -5e-4 else "engineer", "" if d >= -5e-4 else "Absorbing reactive power lowers the voltage. An engineer decides if this is acceptable")
        for rule, key in (("largest_unit", "largest_unit_pct"), ("whole_trip", "trip_pct")):
            v, n = worst(key)
            add(rule, f"{v:.1f}%", f"{R[rule]['limit']:.0f}%", "met" if v <= R[rule]["limit"] else "not met", f"Worst at {n}")
        if len(self.ph) < 3:
            (v, b), n = worst("unbalance_pct")
            add("unbalance", f"{v:.1f}%", "2%", "met" if v <= R["unbalance"]["limit"] else "not met", f"Worst at bus {b}, {n}")
        over = {k: (v, n) for n, x in m.items() for k, v in x["over"].items()}
        (v, k), n = max((x["worst_load"], n) for n, x in m.items() if bool(over) == bool(x["over"]))
        before = v > 100 and not over
        add("thermal", f"{v:.0f}%", "100%", "not met" if over else "met", f"{k} at {n}" if over else f"{k} was already over its rating at peak. The DER does not make it worse" if before else f"Highest: {k}, {n}")
        if a["technology"] == "storage":
            c = charge["charging at peak"]
            low_v, bad = c["v_feeder"][0], [k for k in c["over"]]
            ok = low_v[0] >= lo_v and not bad
            add("charging", f"{low_v[0]:.3f} pu lowest", f"{lo_v} pu, and no new overload", "met" if ok else "condition",
                "" if ok else f"Do not charge at peak: {bad[0] + ' would be loaded to ' + format(c['over'][bad[0]], '.0f') + '%' if bad else 'voltage too low at bus ' + low_v[1]}")
        add("power_factor", f"{abs(pf):.2f}", "0.90 to 1.00", "met" if abs(pf) >= 0.9 else "not met")
        fla = kw / (self.kv / math.sqrt(3) * len(self.ph)) / abs(pf)
        fault = fault_table(a["network"], [a["bus"]])["rows"][0]["max_a"]
        inj = fla * (criteria()["der"]["inverter_fault_pu"] if self.kind == "inverter" else 1 / criteria()["der"]["synchronous_xd_pu"])
        p = der_impact(a["network"], [a["bus"]], kw, [self.kind])["rows"][0] if len(self.ph) == 3 else None
        top = max(p["max_fault_a"] if p else 0, fault + inj)
        cap = 1000 * criteria()["fault"]["equipment_ka"]
        add("short_circuit", f"{top / 1000:.1f} kA", f"{cap / 1000} kA", "met" if top <= cap else "not met", f"The DER adds up to {inj:.0f} A to {fault:,.0f} A at its bus")
        if p:
            bad = [x for x, y in (("a fault is no longer seen", p["ok"]["reach"]), ("current seen by an upstream device drops too much", p["ok"]["cut"]), ("the DER trips a device by feeding back", p["ok"]["backfeed"])) if not y]
            add("protection", f"{p['cut_pct']:.1f}% less current seen", f"{criteria()['protection']['der_reach_cut_pct']}% less", "not met" if bad else "met", "; ".join(bad).capitalize())
        else:
            add("protection", f"{100 * inj / fault:.1f}% of fault current", "small", "met" if inj / fault < 0.1 else "engineer", "Single-phase site: share of the fault current only")
        low = min(x["source_kw"] for x in m.values())
        add("reverse_flow", f"{low:,.0f} kW", "0 kW or higher", "met" if low >= 0 else "condition", "" if low >= 0 else "Regulators, meters and the station must accept flow in both directions")
        ratio = kw / (self.low * self.peak_kw)
        need = kw >= 1000 or (kw >= 250 and ratio > 0.5)
        add("transfer_trip", f"{100 * ratio:.0f}% of light load", "1 MW, or 50% from 250 kW", "condition" if need else "met", "Plan for transfer trip. Hydro One decides during its own study" if need else "")
        if a["exports"]:
            add("monitoring", f"{kw:,.0f} kW", "250 kW", "condition" if kw > R["monitoring"]["limit"] else "met", "Install power quality monitoring" if kw > R["monitoring"]["limit"] else "")
        return out

    def largest(self, step: int = 10) -> int:
        """Largest size at which no check fails, to the nearest 10 kW below."""
        good = lambda kw: not [c for c in self.checks(kw) if c["status"] == "not met"]  # noqa: E731
        lo, hi = 0, int(self.a["kw"])
        while hi - lo > step:
            mid = (lo + hi) // 2
            lo, hi = (mid, hi) if good(mid) else (lo, mid)
        return lo // step * step


def _dates(a: dict, r: dict, complete: bool) -> list[dict]:
    d = lambda n, start=a["received"]: start + dt.timedelta(days=n)  # noqa: E731
    lim = rules()["rules"]
    out = [{"date": a["received"], "what": "Application received"}, {"date": d(lim["review_days"]["limit"]), "what": "Completeness review due", "section": "DERCP 5.5"}]
    if not complete:
        return out + [{"date": d(lim["resubmit_days"]["limit"], out[-1]["date"]), "what": "Applicant's corrected application due, if notified on the last day", "section": "DERCP 5.5"}]
    done = d(r["study_days"], out[-1]["date"])
    m = done.month - 1 + 6
    last = dt.date(done.year + m // 12, m % 12 + 1, min(done.day, 28))
    return out + [{"date": done, "what": f"{'Simplified assessment' if r['simplified'] else 'CIA'} due, {r['study_days']} days after a complete application", "section": "DERCP Appendix E" if r["simplified"] else "DERCP 5.6"},
                  {"date": last, "what": "Connection cost agreement due, 6 months after the CIA", "section": "DERCP 6.1"}]


def assess(a: dict) -> dict:
    x = Assessment(a)
    r = route(a, x.kv)
    docs = completeness(a)
    head = {"study": "cia", "application": {k: (str(v) if k == "received" else v) for k, v in a.items()}, "route": r, "completeness": docs}
    if r["category"] == "micro":
        return head | {"outcome": "micro", "summary": "12 kW or less: no CIA. It follows the micro connection process.", "checks": [], "options": [], "dates": []}
    full = all(q["ok"] for q in docs)
    dates = [{**q, "date": str(q["date"])} for q in _dates(a, r, full)]
    if not full:
        miss = [q["item"] for q in docs if not q["ok"]]
        return head | {"outcome": "incomplete", "summary": "No study is done yet. Missing: " + ", ".join(miss) + ".", "checks": [], "options": [], "dates": dates}
    checks = x.checks(a["kw"])
    fail = [c for c in checks if c["status"] == "not met"]
    opts = []
    if fail:
        for pf in (-0.95, -0.90):
            c = x.checks(a["kw"], pf)
            opts.append({"option": f"Same size, absorbing reactive power at {abs(pf):.2f} power factor", "kw": a["kw"], "pf": pf, "still_not_met": [q["check"] for q in c if q["status"] == "not met"], "engineer": [q["check"] for q in c if q["status"] == "engineer"]})
        kw = x.largest()
        opts.append({"option": f"Smaller site, {kw:,} kW", "kw": kw, "pf": a["power_factor"], "still_not_met": [], "engineer": [], "category": categorise(kw, x.kv), "checks": x.checks(kw)})
    cond = [c for c in (opts[-1]["checks"] if fail else checks) if c["status"] == "condition"]
    if fail:
        same = [o for o in opts[:-1] if not o["still_not_met"] and not o["engineer"]]
        s = f"Not acceptable at {a['kw']:,} kW. {len(fail)} of {len(checks)} checks are not met. Up to {opts[-1]['kw']:,} kW passes, with {len(cond)} conditions." + (f" The full size also passes if it absorbs reactive power at {abs(same[0]['pf']):.2f} power factor." if same else "")
    else:
        s = f"No limit is broken at {a['kw']:,} kW." + (f" {len(cond)} condition{'s' if len(cond) > 1 else ''} to meet." if cond else "")
    return head | {"outcome": "change needed" if fail else "conditions" if cond else "acceptable", "summary": s, "checks": checks, "options": opts, "conditions": [f"{c['check']}: {c['note']}" for c in cond], "dates": dates, "light_load": x.low,
                   "engineer_decides": ["If the drawing and the protection philosophy are acceptable", "Grounding and temporary overvoltage, TIR 2.1.10 and 2.1.11, which are not studied here", "Transfer trip, after talking to the transmitter", "The final capacity, conditions and cost, and the signature"]}
