"""Feeder maps and the interactive report page. Data comes from study results only."""
from __future__ import annotations

import csv
import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from . import provenance
from .config import ROOT
from .engine import Feeder
from .studies.loadflow import validate_loadflow

INK, MUTED, WIRE = "#191919", "#666666", "#c2c2c2"
RAMP = ["#84b9f3", "#519ced", "#257de0", "#1b64be", "#0e3d7e"]
EDGES = [0.5, 1.0, 2.0, 4.0]  # MW
BINS = ["under 0.5 MW", "0.5 to 1 MW", "1 to 2 MW", "2 to 4 MW", "over 4 MW"]
LIMIT = {"voltage": "Voltage limit", "thermal": "Line or transformer rating", "voltage_change": "Voltage step when the DER trips",
         "unbalance": "Voltage unbalance", None: "None found in the search range"}
TITLE = {"ieee13": "IEEE 13-bus feeder", "ieee123": "IEEE 123-bus feeder"}
COORDS = {"ieee13": "networks/13Bus/IEEE13Node_BusXY.csv", "ieee123": "networks/123Bus/BusCoords.dat"}
SOURCE = {"ieee13": "650", "ieee123": "150"}


PAGES = [("planning", "index.html", "1. Load flow and DER capacity"), ("protection", "protection.html", "2. Short circuit and protection"),
         ("switching", "switching.html", "3. Switching and restoration"),
         ("forecast", "forecast.html", "4. Load and solar forecast"),
         ("cia", "cia.html", "5. Ontario DER connection"),
         ("events", "events.html", "6. Event reconstruction")]


def fill(step: str, html: str) -> str:
    """Links between the step pages, and the table of sources."""
    nav = " &nbsp; ".join(f'<a href="{f}">{t}</a>' for s, f, t in PAGES if s != step) + " &nbsp; "
    return html.replace("<!--NAV-->", nav).replace("<!--SOURCES-->", provenance.html(step))


def coordinates(network: str) -> dict[str, tuple[float, float]]:
    out = {}
    for line in (ROOT / COORDS[network]).read_text().splitlines():
        p = line.replace(",", " ").split()
        if len(p) >= 3:
            out[p[0].lower()] = (float(p[1]), float(p[2]))
    return out


def first_limit(row: dict) -> str | None:
    lim = {k: v for k, v in row["limit_by_criterion_kw"].items() if k != "reverse_flow"}
    return min(lim, key=lim.get) if lim else None


def map_data(network: str, hosting: dict) -> dict:
    """One record per bus and per line: position, solved peak state and hosting result."""
    f = Feeder(network)
    s = f.solve()
    xy, host = coordinates(network), {r["bus"]: r for r in hosting["rows"]}
    buses = []
    for b in f.bus_phases():
        if b not in xy or b == "sourcebus":
            continue
        v = [round(x, 4) for (bb, _), x in s.v_pu.items() if bb == b]
        r = host.get(b)
        buses.append({"id": b, "x": xy[b][0], "y": xy[b][1], "v": v if b != "610" else [],
                      "ph": r["phases"] if r else None, "kw": r["hosting_if_reverse_flow_allowed_kw"] if r else None,
                      "kw0": r["hosting_kw"] if r else None, "why": LIMIT[first_limit(r)] if r else None})
    lines = []
    for e in f.branches(include_open=True):
        kind, name = e["id"].split(".")
        if e["from"] not in xy or e["to"] not in xy or e["from"] == "sourcebus":
            continue
        lines.append({"id": name, "a": e["from"], "b": e["to"], "n": len(e["phases"]) or 3, "open": not e["closed"], "kind": kind,
                      "load": round(s.loading[name], 1) if name in s.loading else None})
    return {"title": TITLE[network], "source": SOURCE[network], "buses": buses, "lines": lines,
            "reverse_kw": min(r["limit_by_criterion_kw"]["reverse_flow"] for r in hosting["rows"])}


def write_csv(network: str, hosting: dict) -> str:
    p = ROOT / f"reports/hosting_capacity_{network}.csv"
    kinds = ["voltage", "thermal", "voltage_change", "unbalance", "reverse_flow"]
    with p.open("w", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["bus", "phases", "hosting_kw_no_reverse_flow", "hosting_kw_reverse_flow_allowed", "first_limit"] + [f"{k}_limit_kw" for k in kinds])
        for r in hosting["rows"]:
            w.writerow([r["bus"], r["phases"], r["hosting_kw"], r["hosting_if_reverse_flow_allowed_kw"], first_limit(r) or "none_in_range"]
                       + [r["limit_by_criterion_kw"].get(k, "") for k in kinds])
    return p.name


def _bin(kw):
    return sum(kw / 1000 >= e for e in EDGES)


def draw_map(network: str, d: dict) -> None:
    pos = {b["id"]: (b["x"], b["y"]) for b in d["buses"]}
    big = network == "ieee123"
    fig, ax = plt.subplots(figsize=(11, 7.4) if big else (6.6, 6.2), dpi=150)
    for e in d["lines"]:
        (x0, y0), (x1, y1) = pos[e["a"]], pos[e["b"]]
        ax.plot([x0, x1], [y0, y1], color=WIRE, lw=2.6 if e["n"] == 3 else 1.3, ls=(0, (2, 2)) if e["open"] else "-", zorder=1, solid_capstyle="round")
    for i, c in enumerate(RAMP):
        p = [b for b in d["buses"] if b["kw"] is not None and _bin(b["kw"]) == i]
        ax.scatter([b["x"] for b in p], [b["y"] for b in p], s=70 if big else 260, color=c, edgecolor="white", lw=1.2, zorder=3, label=BINS[i])
    p = [b for b in d["buses"] if b["kw"] is None and b["id"] != d["source"]]
    ax.scatter([b["x"] for b in p], [b["y"] for b in p], s=70 if big else 260, color=WIRE, edgecolor="white", lw=1.2, zorder=3, label="Low voltage, not studied")
    sx, sy = pos[d["source"]]
    ax.scatter([sx], [sy], marker="s", s=130 if big else 260, color=INK, edgecolor="white", lw=1.2, zorder=4, label="Substation")
    show = {"149", "13", "18", "54", "67", "83", "66", "300", "450", "250", "114", "85", "95"} if big else set(pos)
    for b in d["buses"]:
        if b["id"] in show and b["id"] != d["source"]:
            ax.annotate(b["id"], (b["x"], b["y"]), xytext=(0, 9 if big else 13), textcoords="offset points", ha="center", fontsize=9, color=INK, zorder=5,
                        bbox=dict(facecolor="white", edgecolor="none", pad=0.6, alpha=0.8))
    ax.set_title(f"{d['title']}: how much DER fits at each bus", loc="left", fontsize=13, color=INK, pad=14)
    ax.set_aspect("equal")
    ax.margins(0.07)
    ax.axis("off")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, 0.02), ncol=4 if big else 3, frameon=False, fontsize=9, markerscale=1 if big else 0.55, labelspacing=0.9, labelcolor=INK)
    fig.savefig(ROOT / f"reports/map_{network}.png", bbox_inches="tight", facecolor="white")
    plt.close(fig)


def write_page(hosting: dict, fixes: dict, loadflows: dict) -> str:
    nets = ("ieee13", "ieee123")
    maps = {n: map_data(n, hosting[n]) for n in nets}
    val = {}
    for n in nets:
        v = validate_loadflow(n, full=True)
        val[n] = {k: v[k] for k in ("points", "max_abs_error_pu", "losses_kw", "source_kw")} | {"errors": [e["error_pu"] for e in v["worst"]]}
        draw_map(n, maps[n])
        write_csv(n, hosting[n])
    opt = [{"option": o["option"], "kind": o["kind"], "load": o["peak"]["max_line_loading_pct"], "peak": o["peak"]["violations"],
            "light": o["minimum_load"]["violations"], "loss": o["peak"]["losses_kw"]} for o in fixes["ieee123"]["options"]]
    data = {"maps": maps, "validation": val, "fixes": opt, "assumptions": list(dict.fromkeys(loadflows["ieee123"]["assumptions"] + hosting["ieee123"]["assumptions"]))}
    html = fill("planning", (ROOT / "src/fpa/templates/report.html").read_text()).replace("/*DATA*/null", json.dumps(data, separators=(",", ":")).replace("</", "<\\/"))
    (ROOT / "docs/index.html").write_text(html)
    return "docs/index.html"
