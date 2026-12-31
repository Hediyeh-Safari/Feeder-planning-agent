"""Load flow, planning-criteria check and validation against the published IEEE solution."""
from __future__ import annotations

import csv

from ..config import ROOT, criteria, voltage_band
from ..engine import PHASE, Feeder, Snapshot


def violations(s: Snapshot, profile: str | None = None) -> list[dict]:
    lo, hi, _ = voltage_band(profile)
    lim = criteria()["thermal"]["normal_pct"]
    out = []
    for (bus, ph), v in s.v_pu.items():
        if v < lo or v > hi:
            out.append({"type": "undervoltage" if v < lo else "overvoltage", "element": bus, "phase": PHASE[ph],
                        "value": round(v, 4), "limit": lo if v < lo else hi, "unit": "pu"})
    for kind, d in (("line_overload", s.loading), ("transformer_overload", s.xfmr_loading)):
        for n, p in d.items():
            if p > lim:
                out.append({"type": kind, "element": n, "phase": None, "value": round(p, 1), "limit": lim, "unit": "% of rating"})
    return sorted(out, key=lambda x: -abs(x["value"] / x["limit"] - 1))


def summary(s: Snapshot) -> dict:
    vmin, vmax, ml = s.vmin, s.vmax, s.max_loading
    return {
        "source_kw": round(s.source_kw, 1), "source_kvar": round(s.source_kvar, 1), "losses_kw": round(s.loss_kw, 1),
        "vmin_pu": round(vmin[0], 4), "vmin_at": f"{vmin[1]}.{PHASE[vmin[2]]}",
        "vmax_pu": round(vmax[0], 4), "vmax_at": f"{vmax[1]}.{PHASE[vmax[2]]}",
        "max_line_loading_pct": round(ml[0], 1), "max_loaded_line": ml[1],
        "head_amps": [round(a, 1) for a in s.head_amps], "taps": {k: round(v, 5) for k, v in s.taps.items()},
    }


def run_loadflow(network: str = "ieee13", load_mult: float = 1.0, profile: str | None = None) -> dict:
    f = Feeder(network, load_mult)
    s = f.solve()
    lo, hi, name = voltage_band(profile)
    v = violations(s, profile)
    three = [b for b, p in f.bus_phases().items() if {1, 2, 3} <= set(p) and b not in ("sourcebus", "610")]
    ub = max(((f.unbalance_pct(b), b) for b in three), default=(0, None))
    return {"study": "loadflow", "network": network, "load_mult": load_mult,
            "criteria": {"profile": name, "v_min_pu": lo, "v_max_pu": hi, "thermal_pct": criteria()["thermal"]["normal_pct"]},
            "results": summary(s) | {"max_voltage_unbalance_pct": round(ub[0], 2), "max_unbalance_at": ub[1]},
            "violation_count": len(v), "violations": v[:25], "passes": not v,
            "assumptions": ["Substation bus held at 1.0 pu, as in the IEEE case", "Regulators act on their published settings",
                            "Ratings are the IEEE conductor and cable table ampacities"] + f.assumptions}


def validate_loadflow(network: str = "ieee13", corrected: bool = True, full: bool = False) -> dict:
    f = Feeder(network, mode="published", corrected=corrected)
    s = f.solve()
    alias = {"xfxfm1": None, "xf1": None, "610": None}
    if network == "ieee123":
        alias |= {"rg1": "150r", "rg2": "9r", "rg3": "25r", "rg4": "160r"}
    errs, skipped = [], set()
    for r in csv.DictReader(open(ROOT / f"data/published/{network}_voltages.csv")):
        k = (alias.get(r["bus"], r["bus"]), int(r["phase"]))
        if k not in s.v_pu:
            skipped.add(r["bus"])
            continue
        errs.append({"bus": r["bus"], "phase": PHASE[k[1]], "published_pu": float(r["v_pu"]),
                     "opendss_pu": round(s.v_pu[k], 4), "error_pu": round(s.v_pu[k] - float(r["v_pu"]), 5)})
    errs.sort(key=lambda e: -abs(e["error_pu"]))
    pub = {"ieee13": (3577.191, 1724.772, 111.063), "ieee123": (3620.498, 1324.765, 95.611)}[network]
    return {"study": "loadflow_validation", "network": network, "points": len(errs),
            "max_abs_error_pu": abs(errs[0]["error_pu"]),
            "mean_abs_error_pu": round(sum(abs(e["error_pu"]) for e in errs) / len(errs), 5), "worst": errs if full else errs[:5],
            "source_kw": {"published": pub[0], "opendss": round(s.source_kw, 1)},
            "source_kvar": {"published": pub[1], "opendss": round(s.source_kvar, 1)},
            "losses_kw": {"published": pub[2], "opendss": round(s.loss_kw, 1)}, "not_compared": sorted(skipped)}
