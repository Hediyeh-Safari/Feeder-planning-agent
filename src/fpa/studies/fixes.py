"""Fix alternatives. Each one is applied to the model and re-solved at peak and at minimum load."""
from __future__ import annotations

from itertools import combinations

import opendssdirect as dss

from ..engine import Feeder
from .loadflow import summary, violations

HEAD_REG = {"ieee13": ["reg1", "reg2", "reg3"], "ieee123": ["creg1a"]}
SCOPE_ORDER = {"none": 0, "setting": 1, "capacitor": 2, "equipment": 3, "reconductor": 4, "transfer": 5, "combined": 6}
STANDARD_KVA = (150, 225, 300, 500, 750, 1000, 1500)
SERVICE_KVA = {"ieee13": 500, "ieee123": 150}
SEC_123 = {"197", *map(str, range(101, 115)), "300"}
TRANSFER = {
    "ieee13": ({"692", "675"}, "Move the section beyond switch 671-692 to new feeder capacity"),
    "ieee123": (SEC_123, "Transfer the section beyond Sw5 to an adjacent feeder via 300-350"),
}


def _can_rebuild(network, line):
    try:
        Feeder(network).reconductor(line)
        return True
    except ValueError:
        return False


def _feet(network, lines):
    Feeder(network)
    ft = 0.0
    for ln in lines:
        dss.Lines.Name(ln)
        ft += dss.Lines.Length() * (1 if network == "ieee13" else 1000)
    return ft


def _upgrade(name, kva):
    return lambda f: f.upgrade_transformer(name, kva)


def _evaluate(network, peak, light, profile, apply, label, kind, scope):
    out = {"option": label, "kind": kind, "scope": scope}
    for case, mult in (("peak", peak), ("minimum_load", light)):
        f = Feeder(network, mult)
        apply(f)
        s = f.solve()
        v = violations(s, profile)
        out[case] = {k: summary(s)[k] for k in ("vmin_pu", "vmax_pu", "max_line_loading_pct", "max_loaded_line", "losses_kw")}
        out[case]["violations"] = len(v)
        out[case]["remaining"] = sorted({f"{x['type']}:{x['element']}" for x in v})[:8]
    out["model_edits"] = f.edits
    out["clears_all"] = out["peak"]["violations"] == 0 and out["minimum_load"]["violations"] == 0
    return out


def _set_vreg(network, volts):
    def go(f):
        for r in HEAD_REG[network]:
            f.edit(f"regcontrol.{r}.vreg={volts}")
    return go


def _cap(bus, kvar):
    return lambda f: f.edit(f"new capacitor.fix bus1={bus} phases=3 kvar={kvar} kv=4.16")


def _recon(lines):
    def go(f):
        for ln in lines:
            f.reconductor(ln)
    return go


def _transfer(buses):
    def go(f):
        for ld in f.loads():
            if ld["bus"] in buses:
                f.edit(f"load.{ld['id']}.enabled=no")
    return go


def compare_fixes(network: str = "ieee13", load_mult: float = 1.0, min_load_mult: float = 0.35,
                  profile: str | None = None) -> dict:
    f = Feeder(network, load_mult)
    base = f.solve()
    v0 = violations(base, profile)
    args = (network, load_mult, min_load_mult, profile)
    options = [_evaluate(*args, lambda f: None, "Do nothing", "none", "none")]
    if not v0 and options[0]["clears_all"]:
        return {"study": "compare_fixes", "network": network, "load_mult": load_mult, "baseline_violations": 0,
                "options": options, "recommended": "Do nothing", "note": "No violation at peak or minimum load."}

    volt = [x for x in v0 if "voltage" in x["type"]]
    over = [x["element"] for x in v0 if x["type"] == "line_overload"]
    stock = 122 if network == "ieee13" else 120
    best_v = None
    if volt or options[0]["minimum_load"]["violations"]:
        trials = [_evaluate(*args, _set_vreg(network, stock + d), f"Head regulator setpoint {stock} V to {stock + d} V",
                            "setting", f"{len(HEAD_REG[network])} control(s), no construction")
                  for d in (-1, 1, -2, 2, -3, 3, -4, 4)]
        n = lambda o: sum(1 for c in ("peak", "minimum_load") for r in o[c]["remaining"] if "voltage" in r)
        best_v = min(trials, key=n)
        options.append(best_v)
    # Capacitor: smallest bank and best location, by re-solving each candidate
    cand = {"ieee13": ["671", "675", "680", "632"], "ieee123": ["13", "57", "60", "76", "97", "108", "35", "51"]}[network]
    caps = []
    for kvar in (300, 600):
        for b in cand:
            caps.append(_evaluate(*args, _cap(b, kvar), f"Add {kvar} kvar bank at bus {b}", "capacitor", f"{kvar} kvar, 1 site"))
    score = lambda o: (o["peak"]["violations"] + o["minimum_load"]["violations"], o["peak"]["max_line_loading_pct"])
    options.append(min(caps, key=score))
    parts = []  # (label, apply, kind, scope): things that can also be combined
    for x in v0:
        if x["type"] == "transformer_overload" and x["element"] == "xfm1":
            kva = next(k for k in STANDARD_KVA if k >= SERVICE_KVA[network] * x["value"] / 100)
            parts.append((f"Replace XFM-1 with {kva} kVA", _upgrade("xfm1", kva), "equipment", "1 transformer, same %Z assumed"))
    ok = [ln for ln in over if _can_rebuild(network, ln)]
    if ok:
        parts.append((f"Reconductor {', '.join(ok)}", _recon(ok), "reconductor",
                      f"{_feet(network, ok):.0f} ft of 3-phase line rebuilt to 556.5 ACSR"))
    if any(x["element"] != "xfm1" and "overload" in x["type"] for x in v0):
        buses, how = TRANSFER[network]
        kw = sum(ld["kw"] for ld in Feeder(network, load_mult).loads() if ld["bus"] in buses)
        parts.append((how, _transfer(buses), "transfer", f"{kw:.0f} kW moved; the receiving feeder is NOT studied here"))
    options += [_evaluate(*args, a, lab, k, sc) for lab, a, k, sc in parts]
    if not any(o["clears_all"] for o in options):
        combos = [c for n in range(2, len(parts) + 1) for c in combinations(parts, n)]
        for c in combos:
            def go(f, c=c):
                for part in c:
                    part[1](f)
            o = _evaluate(*args, go, " + ".join(x[0] for x in c), "combined", "; ".join(x[3] for x in c))
            options.append(o)
            if o["clears_all"]:
                break
    clear = [o for o in options if o["clears_all"]]
    pick = min(clear, key=lambda o: SCOPE_ORDER[o["kind"]]) if clear else None
    return {"study": "compare_fixes", "network": network, "load_mult": load_mult, "min_load_mult": min_load_mult,
            "baseline_violations": len(v0), "baseline_top": v0[:5], "options": options,
            "recommended": pick["option"] if pick else None,
            "ranking_rule": "Among options that clear every violation at peak AND minimum load, the least construction wins. "
                            "No cost figures are used: none are public for these feeders.",
            "note": None if pick else "No single option clears everything. Combine options or relax the scenario; do not report this as solved."}
