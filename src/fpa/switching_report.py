"""Step 3 report: restoration maps, an animation, load-level sweep and the interactive page. Data comes from study results only."""
from __future__ import annotations

import csv
import json
import re

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation, PillowWriter
from matplotlib.lines import Line2D

from . import provenance
from .config import ROOT
from .engine import Feeder
from .studies.contingency import ENDS, EXTERNAL, SECTION_NAMES, TRIPS, SwitchModel, load_sweep, plan_restoration, planned_transfer, switch_13
from .visual import INK, MUTED, RAMP, WIRE, coordinates, fill

OUT = ROOT / "reports"
BLUE, RED, ORANGE = RAMP[2], "#dc3c3d", "#f47230"
LEVELS = (0.7, 1.0)


def _model() -> dict:
    m = SwitchModel(1.0)
    xy = coordinates("ieee123")
    f = Feeder("ieee123")
    lines = [e for e in f.branches(include_open=True) if e["from"] in xy and e["to"] in xy]
    ends = {x for e in lines for x in (e["from"], e["to"])}
    f13 = Feeder("ieee13")
    x13 = coordinates("ieee13")
    l13 = [e for e in f13.branches() if e["from"] in x13 and e["to"] in x13 and e["from"] != "sourcebus"]
    pack = lambda es: [{"id": e["id"].split(".")[1], "a": e["from"], "b": e["to"], "n": len(e["phases"]) or 3} for e in es]  # noqa: E731
    return {"ieee123": {"buses": [{"id": b, "x": p[0], "y": p[1], "s": m.where.get(b, "SUB")} for b, p in xy.items() if b in ends], "lines": pack(lines),
                        "sections": {k: {"name": SECTION_NAMES[k], "kw": m.sections[k]["load_kw"]} for k in TRIPS}},
            "ieee13": {"buses": [{"id": b, "x": p[0], "y": p[1], "s": "SUB" if b == "650" else "B" if b in ("692", "675") else "A"} for b, p in x13.items() if b != "sourcebus"], "lines": pack(l13)}}


def _frame(ax, g: dict, section: str, live: list[str], closed: list[str], title: str, sub: str, labels=True):
    ax.clear()
    where = {b["id"]: b["s"] for b in g["buses"]}
    pos = {b["id"]: (b["x"], b["y"]) for b in g["buses"]}
    color = lambda s: BLUE if s in live or s == "SUB" else RED if s == section else WIRE  # noqa: E731
    for e in g["lines"]:
        if e["id"] in ENDS:
            continue
        (x0, y0), (x1, y1) = pos[e["a"]], pos[e["b"]]
        ax.plot([x0, x1], [y0, y1], color=color(where[e["a"]]), lw=3 if e["n"] == 3 else 1.6, zorder=1, solid_capstyle="round")
    for b in g["buses"]:
        ax.scatter([b["x"]], [b["y"]], s=26, color=color(b["s"]), edgecolor="white", lw=0.6, zorder=3)
    for sw, (a, b) in ENDS.items():
        if sw in ("sw6", "sw8") or a not in pos or b not in pos:
            continue
        (x0, y0), (x1, y1) = pos[a], pos[b]
        on = sw in closed
        ax.plot([x0, x1], [y0, y1], color=INK if on else WIRE, lw=2, ls="-" if on else (0, (1, 1.5)), zorder=2)
        ax.scatter([(x0 + x1) / 2], [(y0 + y1) / 2], marker="s", s=70, color=INK if on else "white", edgecolor=INK, lw=1.6, zorder=6)
        if labels:
            ax.annotate(sw.upper(), ((x0 + x1) / 2, (y0 + y1) / 2), xytext=(0, 9), textcoords="offset points", ha="center", fontsize=8.5, color=INK, zorder=7,
                        bbox=dict(facecolor="white", edgecolor="none", pad=0.5, alpha=0.85))
    sx, sy = pos["150"]
    ax.scatter([sx], [sy], marker="s", s=120, color=INK, zorder=5)
    ax.set_title(title, loc="left", fontsize=12.5, color=INK, pad=26)
    ax.text(0, 1.015, sub, transform=ax.transAxes, fontsize=10, color=MUTED)
    ax.set_aspect("equal")
    ax.margins(0.05)
    ax.axis("off")


def _legend(ax, anchor, ncol=5):
    h = [Line2D([], [], color=c, lw=4, label=t) for c, t in ((BLUE, "Has power"), (RED, "Faulted section"), (WIRE, "No power"))]
    h += [Line2D([], [], marker="s", color=INK, mfc=c, ls="", ms=8, label=t) for c, t in ((INK, "Switch closed"), ("white", "Switch open"))]
    ax.legend(handles=h, loc="upper center", bbox_to_anchor=anchor, ncol=ncol, frameon=False, fontsize=10, labelcolor=INK)


def _story(g: dict, r: dict, total: float) -> list[tuple]:
    normal = ["S1", "S2", "S3", "S4", "S5"]
    out = [(normal, ["sw1", "sw2", "sw3", "sw4", "sw5", "sw6"], "Before the fault", f"{total:,.0f} of {total:,.0f} kW served", None)]
    return out + [(x["live"], x["closed"], x["action"], f"{x['energised_kw']:,.0f} of {total:,.0f} kW served", r["faulted_section"]) for x in r["sequence"]]


def _animate(g, r, total):
    story = _story(g, r, total)
    fig, ax = plt.subplots(figsize=(9, 6.6), dpi=80)
    fig.subplots_adjust(left=0.02, right=0.98, top=0.88, bottom=0.08)

    def show(i):
        live, closed, t, sub, sec = story[i]
        _frame(ax, g, sec, live, closed, t, sub)
        _legend(ax, (0.5, 0.0))

    FuncAnimation(fig, show, frames=len(story)).save(OUT / "restoration_s2.gif", writer=PillowWriter(fps=0.5))
    plt.close(fig)
    pick = [1, len([x for x in r["sequence"] if x["phase"] in ("trip", "isolate", "reclose")]), len(story) - 1]
    fig, axes = plt.subplots(1, 3, figsize=(16, 4.6), dpi=130)
    for ax, i, t in zip(axes, pick, ("1. The relay trips", "2. The fault is isolated", "3. The tie picks up the rest")):
        live, closed, _, sub, sec = story[i]
        _frame(ax, g, sec, live, closed, t, sub, labels=False)
    _legend(axes[1], (0.5, 0.0))
    fig.savefig(OUT / "restoration_s2.png", bbox_inches="tight", facecolor="white")
    plt.close(fig)


def _sweep_fig(sweep: dict):
    fig, ax = plt.subplots(figsize=(8.6, 3.6), dpi=150)
    for i, (name, rows) in enumerate(sweep.items()):
        for r in rows:
            full, trips = r["restored_pct"] == 100, bool(r["protection_trips"])
            c = RED if not full else ORANGE if trips else BLUE
            ax.barh(-i, 0.094, left=r["load_mult"] - 0.047, height=0.62, color=c)
            ax.text(r["load_mult"], -i, f"{r['restored_pct']}%", ha="center", va="center", color="white" if c != ORANGE else INK, fontsize=10)
    ax.set_yticks([-i for i in range(len(sweep))], list(sweep), color=INK)
    ax.set_xticks([r["load_mult"] for r in rows], [f"{100 * r['load_mult']:.0f}%" for r in rows])
    ax.set_xlabel("Load level, percent of peak", color=MUTED)
    ax.tick_params(length=0, colors=MUTED)
    ax.tick_params(axis="y", colors=INK)
    ax.spines[:].set_visible(False)
    ax.set_title("Healthy load restored by closing the tie, IEEE 123-bus", loc="left", fontsize=12, color=INK, pad=12)
    h = [Line2D([], [], marker="s", ls="", ms=9, color=c, label=t) for c, t in ((BLUE, "Restored"), (ORANGE, "Restored, but the 18-135 recloser setting is too low"), (RED, "Not all restored"))]
    ax.legend(handles=h, loc="upper center", bbox_to_anchor=(0.42, -0.24), ncol=3, frameon=False, fontsize=9, labelcolor=INK)
    fig.savefig(OUT / "restoration_by_load.png", bbox_inches="tight", facecolor="white")
    plt.close(fig)


def switching_report() -> str:
    g = _model()
    res = {}
    for x in LEVELS:
        for ext in (False, True):
            m = SwitchModel(x, ext)
            for s in TRIPS:
                res[(x, ext, s)] = plan_restoration(s, x, ext, model=m)
    total = {x: round(sum(v["kw"] for v in g["ieee123"]["sections"].values()) * x, 1) for x in LEVELS}
    _animate(g["ieee123"], res[(0.7, False, "S2")], total[0.7])
    sweep = {"Fault in S2": load_sweep("S2"), "Fault in S4": load_sweep("S4"), "Fault in S2, after the step 1 line rebuild": load_sweep("S2", rebuild=True)}
    _sweep_fig(sweep)
    move = {x: planned_transfer(x) for x in LEVELS}
    s13 = switch_13(1.0)
    with (OUT / "restoration_ieee123.csv").open("w", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["load_pct_of_peak", "external_ties", "faulted_section", "faulted_kw", "healthy_kw_behind_fault", "healthy_kw_restored", "unserved_kw", "vmin_pu", "max_line_loading_pct", "actions"])
        for (x, ext, s), r in res.items():
            w.writerow([round(100 * x), ext, s, r["faulted_section_kw"], r["healthy_kw_behind_fault"], r["healthy_kw_restored"], r["unserved_after_switching_kw"],
                        r["final_state"].get("vmin_pu"), r["final_state"].get("max_line_loading_pct"), "; ".join(q["action"] for q in r["sequence"])])
    seq = lambda r: [{"t": q["action"], "live": q["live"], "closed": q["closed"], "kw": q["energised_kw"], "v": q["vmin_pu"], "load": q["max_line_loading_pct"], "bad": q["violations"]} for q in r["sequence"]]  # noqa: E731
    data = {"g": g, "ends": {k: v for k, v in ENDS.items() if k not in ("sw6", "sw8")}, "ext": EXTERNAL, "total": {str(k): v for k, v in total.items()},
            "runs": {f"{x}|{int(ext)}|{s}": {"seq": seq(r), "healthy": r["healthy_kw_behind_fault"], "restored": r["healthy_kw_restored"], "lost": r["faulted_section_kw"],
                                              "prot": [p["device"] for p in r["protection"] if p["trips_on_load"]]} for (x, ext, s), r in res.items()},
            "sweep": sweep, "s13": s13, "move": {str(k): {"diff": v["voltage_across_open_tie"]["max_diff_pct"], "ok": v["acceptable"], "seq": v["sequence"]} for k, v in move.items()},
            "assumptions": res[(0.7, False, "S2")]["assumptions"] + ["Ties to other feeders, when switched on, are assumed live at 1.0 pu and good for 300 A"] + s13["assumptions"]}
    style = re.search(r"<style>(.*?)</style>", (ROOT / "src/fpa/templates/report.html").read_text(), re.S)[1]
    html = fill("switching", (ROOT / "src/fpa/templates/switching.html").read_text()).replace("/*STYLE*/", style)
    (ROOT / "docs/switching.html").write_text(html.replace("/*DATA*/null", json.dumps(data, separators=(",", ":")).replace("</", "<\\/")))
    _markdown(res, sweep, move, s13, g)
    return "reports/switching.md"


def _markdown(res, sweep, move, s13, g):
    L = ["# Contingency, switching and restoration study: IEEE 13-bus and 123-bus", "",
         "Generated by `fpa report --study switching`. A permanent fault is placed in each section. The section is isolated, and the healthy sections behind it are picked up through another path. OpenDSS solves the feeder after every switching action.", "",
         "![Restoration after a fault in S2](restoration_s2.gif)", "", "## 1. The sections, IEEE 123-bus", "", "| Section | Buses | Peak load |", "|---|---|---|"]
    L += [f"| {k} | {v['name']} | {v['kw']:,.0f} kW |" for k, v in g["ieee123"]["sections"].items()]
    L += ["", "## 2. What can be restored?", "", "Only the feeder's own tie, SW7 (151-300), is used here.", ""]
    for x in LEVELS:
        L += [f"### At {100 * x:.0f}% of peak load", "", "| Fault in | Healthy load cut off | Restored | Still out | Lowest voltage | Highest loading | Switching |", "|---|---|---|---|---|---|---|"]
        for s in TRIPS:
            r = res[(x, False, s)]
            f, on = r["final_state"], r["sequence"][-1]["energised_kw"] > 0
            L.append(f"| {s} | {r['healthy_kw_behind_fault']:,.0f} kW | {r['healthy_kw_restored']:,.0f} kW | {r['unserved_after_switching_kw']:,.0f} kW | " + (f"{f['vmin_pu']:.3f} pu | {f['max_line_loading_pct']:.0f}%" if on else "no power | no power")
                     + f" | {'; '.join(q['action'] for q in r['sequence'])} |")
        L.append("")
    b = res[(1.0, False, "S2")]["rejected_for_violations"][0]
    L += ["At full peak, a fault in S2 cannot be fully restored. Closing only the tie would give: " + ", ".join(f"{v['element']} at {v['value']}{' pu' if v['unit'] == 'pu' else '%'}" for v in b["violations"]) + ".", "",
          "## 3. When does it stop working?", "", "![Restoration by load level](restoration_by_load.png)", "",
          "The line rebuild recommended in step 1 also makes full restoration possible at peak. From 80% load, the recloser at 18-135 carries more than its step 2 setting allows, so its settings must be raised before the tie is closed.", "",
          "| Case | " + " | ".join(f"{100 * r['load_mult']:.0f}%" for r in sweep["Fault in S2"]) + " |", "|---|" + "---|" * len(sweep["Fault in S2"])]
    L += [f"| {k} | " + " | ".join(f"{r['restored_kw']:,.0f} of {r['healthy_kw']:,.0f} kW{' (recloser setting too low)' if r['protection_trips'] else ''}" for r in v) + " |" for k, v in sweep.items()]
    L += ["", "## 4. With ties to other feeders", "", "The IEEE switch table shows open points to other feeders at buses 250, 350 (via 300) and 450. What is behind them is not published, so 300 A per tie is an assumption.", "",
          "| Load | Fault in | Healthy load cut off | Restored |", "|---|---|---|---|"]
    L += [f"| {100 * x:.0f}% | {s} | {r['healthy_kw_behind_fault']:,.0f} kW | {r['healthy_kw_restored']:,.0f} kW |" for (x, e, s), r in res.items() if e and r["healthy_kw_behind_fault"]]
    L += ["", "## 5. Moving load without an outage", "", "Section S5 is moved from SW5 to SW7: first close SW7, then open SW5.", "", "| Load | Voltage across the open tie | Violations at each step | Acceptable |", "|---|---|---|---|"]
    L += [f"| {100 * x:.0f}% | {r['voltage_across_open_tie']['max_diff_pct']}% | {', '.join(str(q['violations']) for q in r['sequence'])} | {'yes' if r['acceptable'] else 'no: the feeder is already overloaded at peak'} |" for x, r in move.items()]
    a, b = s13["rows"]
    L += ["", "## 6. IEEE 13-bus", "", f"This feeder has one switch, 671-692, and no tie. A fault beyond the switch leaves {b['unserved_kw']:,.0f} kW out, and the other {s13['total_kw'] - b['unserved_kw']:,.0f} kW can be served. A fault anywhere else leaves all {a['unserved_kw']:,.0f} kW out until repair.", "",
          *provenance.markdown("switching"), "## Assumptions", ""]
    L += [f"- {x}" for x in res[(0.7, False, "S2")]["assumptions"] + s13["assumptions"]]
    (OUT / "switching.md").write_text("\n".join(L) + "\n")
