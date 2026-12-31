"""Step 2 report: fault maps, coordination chart, DER effect, and the interactive page. Data comes from study results only."""
from __future__ import annotations

import csv
import json
import re
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

from . import provenance
from .config import ROOT
from .engine import Feeder
from .report import _axes, _bars, _limit
from .studies.faults import validate_faults
from .studies.protection import INF, Scheme, der_impact, fuse_time, protection, relay_time, slow_clearing_options
from .studies.replay import replay
from .visual import INK, MUTED, RAMP, SOURCE, TITLE, WIRE, coordinates, fill

OUT = ROOT / "reports"
NETS = ("ieee13", "ieee123")
ORANGE, RED = "#f47230", "#dc3c3d"
REPLAYS = [("ieee13", "611", "LG", (3,)), ("ieee13", "646", "LL", (2, 3)), ("ieee123", "114", "LG", (1,)), ("ieee123", "450", "LG", (1,)), ("ieee123", "66", "LL", (1, 3))]
FAULT_EDGES, FAULT_BINS = [2, 3, 4, 6], ["under 2 kA", "2 to 3 kA", "3 to 4 kA", "4 to 6 kA", "over 6 kA"]
CHECK = {"reach": "feeder device loses reach", "cut": "cuts the current a relay sees by over 10%", "backfeed": "feeds back and can trip a relay or recloser", "duty": "equipment fault rating"}
EXAMPLE = {"ieee123": ("l107", "sw4", "sw1"), "ieee13": ("671684", "650632")}


def _one(network: str) -> dict:
    s = Scheme(network)
    p = protection(network, s)
    curves = []
    for n in EXAMPLE[network]:
        d = s.devices[n]
        xs = [10 ** (1.7 + k * 0.02) for k in range(116)]
        for el in ([None] if d["kind"] == "fuse" else ["phase", "ground"]):
            f = (lambda i: fuse_time(i / d["rating_a"], s.curve)) if el is None else (lambda i: relay_time(i / d[f"{el}_pickup_a"], d[f"{el}_dial"]))  # noqa: B023
            curves.append({"device": n, "kind": d["kind"], "element": el, "points": [[round(x, 1), round(f(x), 4)] for x in xs if f(x) < min(INF, 1000)]})
    return {"p": p, "curves": curves, "chain": s.chain, "validation": validate_faults(network), "options": slow_clearing_options(network)["options"],
            "lines": [{"id": e["id"].split(".")[1], "a": e["from"], "b": e["to"], "n": len(e["phases"]) or 3, "open": not e["closed"]}
                      for e in Feeder(network).branches(include_open=True)]}


def _crossing(curves: list[dict]) -> float:
    """Lowest current above which the example fuse is faster than the recloser's ground element."""
    fuse = dict(next(c for c in curves if c["kind"] == "fuse")["points"])
    ground = next(c for c in curves if c["kind"] == "recloser" and c["element"] == "ground")["points"]
    return max(i for i, t in ground if fuse.get(i, INF) > t)


def _map_data(network: str, d: dict, der: dict) -> dict:
    xy, rows = coordinates(network), {r["bus"]: r for r in d["p"]["rows"]}
    dr = {(r["bus"], r["kind"]): r for r in der["rows"]}
    ends = {x for e in d["lines"] for x in (e["a"], e["b"])}
    keep = ("max_a", "min_bolted_a", "primary", "backup", "slowest_s", "slowest_fault", "margin_s", "resistive_a", "sees_resistive", "phases")
    buses = []
    for b, (x, y) in xy.items():
        if b == "sourcebus" or b not in ends:
            continue
        r = {"id": b, "x": x, "y": y} | {k: rows[b][k] for k in keep if b in rows}
        for kind in ("inverter", "synchronous"):
            if (b, kind) in dr:
                q = dr[(b, kind)]
                r[kind] = {"kw": q["kw"], "ok": q["protection_kw"] >= q["kw"], "limit": q["protection_kw"], "why": CHECK.get(q["first"]), "cut": q["cut_pct"], "at": q["cut_at"]}
        buses.append(r)
    have = {b["id"] for b in buses}
    return {"title": TITLE[network], "source": SOURCE[network], "buses": buses, "lines": [e for e in d["lines"] if e["a"] in have and e["b"] in have], "devices": d["p"]["devices"]}


def _csv(network: str, p: dict, der: dict):
    for name, rows, drop in ((f"faults_{network}", p["rows"], ()), (f"der_protection_{network}", der["rows"], ("ok", "backfeed_multiple", "limit_by_check_kw", "lost_reach", "backfeed_trips"))):
        rows = [{k: v for k, v in r.items() if k not in drop} for r in rows]
        with (OUT / f"{name}.csv").open("w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]), lineterminator="\n")
            w.writeheader()
            w.writerows(rows)


def _map(network: str, m: dict):
    pos, big = {b["id"]: (b["x"], b["y"]) for b in m["buses"]}, network == "ieee123"
    fig, ax = plt.subplots(figsize=(11, 7.4) if big else (6.6, 6.2), dpi=150)
    for e in m["lines"]:
        (x0, y0), (x1, y1) = pos[e["a"]], pos[e["b"]]
        ax.plot([x0, x1], [y0, y1], color=WIRE, lw=2.6 if e["n"] == 3 else 1.3, ls=(0, (2, 2)) if e["open"] else "-", zorder=1, solid_capstyle="round")
    size = 70 if big else 260
    p = [b for b in m["buses"] if "max_a" not in b]
    ax.scatter([b["x"] for b in p], [b["y"] for b in p], s=size, color=WIRE, edgecolor="white", lw=1.2, zorder=3)
    for i, c in enumerate(RAMP):
        p = [b for b in m["buses"] if "max_a" in b and sum(b["max_a"] / 1000 >= e for e in FAULT_EDGES) == i]
        ax.scatter([b["x"] for b in p], [b["y"] for b in p], s=size, color=c, edgecolor="white", lw=1.2, zorder=3)
    sx, sy = pos[m["source"]]
    ax.scatter([sx], [sy], marker="s", s=130 if big else 260, color=INK, edgecolor="white", lw=1.2, zorder=4)
    look = {"relay": ("D", RED, 80), "recloser": ("^", ORANGE, 100), "fuse": ("s", INK, 16)}
    for d in m["devices"]:
        (x0, y0), (x1, y1) = pos[d["from"]], pos[d["to"]]
        w = 0.36 if d["kind"] == "relay" and not big else 0.5
        mk, c, sz = look[d["kind"]]
        ax.scatter([x0 + w * (x1 - x0)], [y0 + w * (y1 - y0)], marker=mk, s=sz * (1 if big else 1.7), color=c, edgecolor="white", lw=0.8, zorder=6)
    show = {"149", "13", "18", "54", "67", "83", "66", "300", "450", "250", "114", "85", "95"} if big else set(pos)
    for b in m["buses"]:
        if b["id"] in show and b["id"] != m["source"]:
            ax.annotate(b["id"], (b["x"], b["y"]), xytext=(0, 9 if big else 13), textcoords="offset points", ha="center", fontsize=9, color=INK, zorder=5,
                        bbox=dict(facecolor="white", edgecolor="none", pad=0.6, alpha=0.8))
    ax.set_title(f"{m['title']}: highest fault current, and the devices placed", loc="left", fontsize=13, color=INK, pad=14)
    ax.set_aspect("equal")
    ax.margins(0.07)
    ax.axis("off")
    dot = lambda mk, c, t, s=7: Line2D([], [], marker=mk, color=c, ls="", ms=s, label=t)  # noqa: E731
    ax.legend(handles=[dot("o", c, t) for c, t in zip(RAMP, FAULT_BINS)] + [dot("o", WIRE, "Not studied"), dot("s", INK, "Substation", 9), dot("D", RED, "Relay"), dot("^", ORANGE, "Recloser", 9), dot("s", INK, "Fuse", 4)],
              loc="upper center", bbox_to_anchor=(0.5, 0.02), ncol=5 if big else 3, frameon=False, fontsize=9, labelcolor=INK)
    fig.savefig(OUT / f"fault_map_{network}.png", bbox_inches="tight", facecolor="white")
    plt.close(fig)


def _tcc(d: dict, mark: float, network: str):
    fig, ax = plt.subplots(figsize=(8.6, 5.4), dpi=150)
    col = {"fuse": INK, "recloser": ORANGE, "relay": RAMP[3]}
    label = {"fuse": "Fuse, 100T, line 108-109", "recloser": "Recloser 60-160", "relay": "Feeder relay"}
    for c in d["curves"]:
        x, y = zip(*c["points"])
        ax.plot(x, y, color=col[c["kind"]], lw=2, ls="--" if c["element"] == "ground" else "-", label=label[c["kind"]] + (f", {c['element']}" if c["element"] else ""))
    ax.axvline(mark, color=WIRE, lw=1.5, zorder=0)
    ax.text(mark, 125, f"Bolted fault at bus 114, {mark:,.0f} A", ha="center", fontsize=9, color=INK)
    ax.set(xscale="log", yscale="log", xlim=(50, 10000), ylim=(0.01, 100))
    ax.set_xticks([100, 1000, 10000], ["100", "1,000", "10,000"])
    ax.set_yticks([0.01, 0.1, 1, 10, 100], ["0.01", "0.1", "1", "10", "100"])
    ax.set_xlabel("Current, A", color=MUTED)
    ax.set_ylabel("Operating time, s", color=MUTED)
    ax.tick_params(colors=MUTED, which="both", length=0)
    ax.grid(color="#e4e4e4", lw=0.8)
    ax.spines[["top", "right", "left", "bottom"]].set_visible(False)
    ax.set_title("The fuse acts first, then the recloser, then the feeder relay", loc="left", fontsize=12, color=INK, pad=26)
    ax.legend(frameon=False, fontsize=9, labelcolor=INK, loc="lower left")
    fig.savefig(OUT / "coordination_ieee123.png", bbox_inches="tight", facecolor="white")
    plt.close(fig)


def _options_fig(o: list[dict]):
    fig, ax = _axes("Slowest bolted fault after each change, IEEE 123-bus", 2.9)
    _bars(ax, [x["option"] for x in o], [x["slowest_s"] for x in o], [f"{x['slowest_s']:.1f} s, {len(x['slow_buses'])} slow buses" for x in o])
    _limit(ax, 2, "2 s target")
    ax.set_xlim(0, 7.6)
    ax.set_xlabel("Seconds", color=MUTED)
    fig.savefig(OUT / "slow_clearing_options.png", bbox_inches="tight", facecolor="white")
    plt.close(fig)


def build() -> dict:
    with ProcessPoolExecutor(max_workers=3, mp_context=get_context("spawn")) as pool:
        base = pool.map(_one, NETS)
        rep = [pool.submit(replay, *r) for r in REPLAYS]
        d = dict(zip(NETS, base))
        rep = [r.result() for r in rep]
    return {"d": d, "replay": rep, "der": {n: der_impact(n) for n in NETS}}


def protection_report() -> str:
    x = build()
    d, der = x["d"], x["der"]
    maps = {n: _map_data(n, d[n], der[n]) for n in NETS}
    for n in NETS:
        _csv(n, d[n]["p"], der[n])
        _map(n, maps[n])
    row = {n: {r["bus"]: r for r in d[n]["p"]["rows"]} for n in NETS}
    _tcc(d["ieee123"], row["ieee123"]["114"]["max_a"], "ieee123")
    _options_fig(d["ieee123"]["options"])
    slim = lambda o: {k: o[k] for k in ("option", "slowest_s", "slow_buses")}  # noqa: E731
    data = {"maps": maps, "validation": {n: {k: d[n]["validation"][k] for k in ("points", "max_abs_error_pct", "mean_abs_error_pct")} for n in NETS},
            "checks": {n: d[n]["p"]["checks"] for n in NETS}, "curves": d["ieee123"]["curves"], "cross": _crossing(d["ieee123"]["curves"]), "mark": row["ieee123"]["114"]["max_a"],
            "options": {n: [slim(o) for o in d[n]["options"]] for n in NETS}, "replay": x["replay"],
            "assumptions": d["ieee123"]["p"]["assumptions"] + der["ieee123"]["assumptions"]}
    style = re.search(r"<style>(.*?)</style>", (ROOT / "src/fpa/templates/report.html").read_text(), re.S)[1]
    html = fill("protection", (ROOT / "src/fpa/templates/protection.html").read_text()).replace("/*STYLE*/", style)
    (ROOT / "docs/protection.html").write_text(html.replace("/*DATA*/null", json.dumps(data, separators=(",", ":")).replace("</", "<\\/")))
    _markdown(x)
    return "reports/protection.md"


def _markdown(x: dict):
    d, der, t = x["d"], x["der"], {"ieee13": "IEEE 13-bus", "ieee123": "IEEE 123-bus"}
    L = ["# Short circuit and protection study: IEEE 13-bus and 123-bus", "",
         "Generated by `fpa report --study protection`. Fault currents come from OpenDSS. The IEEE feeders have no published protection, so the devices and settings here are a design example.", "",
         "## 1. Do the fault currents match IEEE?", "", "| Feeder | Fault currents compared | Largest difference | Average difference |", "|---|---|---|---|"]
    L += [f"| {t[n]} | {(v := d[n]['validation'])['points']:,} | {v['max_abs_error_pct']:.2f}% | {v['mean_abs_error_pct']:.2f}% |" for n in NETS]
    L += ["", "## 2. How large are the faults?", ""]
    for n in NETS:
        r = d[n]["p"]["rows"]
        hi, lo = max(r, key=lambda q: q["max_a"]), min(r, key=lambda q: q["max_a"])
        L += [f"### {t[n]}", "", f"![Fault map]({'fault_map_' + n}.png)", "", f"The highest bolted fault runs from {lo['max_a']:,.0f} A at bus {lo['bus']} to {hi['max_a']:,.0f} A at bus {hi['bus']}. All buses: [faults_{n}.csv](faults_{n}.csv).", ""]
    L += ["## 3. Does the protection work?", "", "| Check | " + " | ".join(t[n] for n in NETS) + " |", "|---|---|---|"]
    for k, txt in (("within_interrupting_rating", "Fault current within the 12.5 kA equipment rating (assumed)"), ("reach_ok", "Primary device sees every bolted fault with margin"),
                   ("coordinated", "Backup waits at least 0.3 s on bolted faults"), ("clear_in_time", "Every bolted fault clears within 2 s"), ("resistive_seen", "A 20 ohm ground fault is detected")):
        L.append(f"| {txt} | " + " | ".join(f"{d[n]['p']['checks'][k]} of {d[n]['p']['checks']['buses']} buses" for n in NETS) + " |")
    L += ["", "![Coordination](coordination_ieee123.png)", "", f"Below about {round(_crossing(d['ieee123']['curves'])):,} A, the ground setting of the recloser is faster than this fuse. A ground fault with some resistance can therefore trip the recloser first. The design checks bolted faults only.", "", "Operating times were also replayed in OpenDSS's own time simulation:", "", "| Feeder | Fault | Device | Calculated | OpenDSS |", "|---|---|---|---|---|"]
    L += [f"| {t[r['network']]} | {r['fault']} at bus {r['bus']} | {r['device_kind']} on {r['device']} | {r['calculated_s']:.3f} s | {r['opendss_s']:.3f} s |" for r in x["replay"]]
    L += ["", "### Relay and recloser settings", "", "| Feeder | Device | Between | Peak load | Phase pickup | Ground pickup | Phase dial | Ground dial |", "|---|---|---|---|---|---|---|---|"]
    for n in NETS:
        L += [f"| {t[n]} | {q['kind']} | {q['from']}-{q['to']} | {q['peak_a']:.0f} A | {q['phase_pickup_a']} A | {q['ground_pickup_a']} A | {q['phase_dial']} | {q['ground_dial']} |" for q in d[n]["p"]["devices"] if q["kind"] != "fuse"]
    fuses = {n: [q for q in d[n]["p"]["devices"] if q["kind"] == "fuse"] for n in NETS}
    L += ["", "### Fuses", "", "| Feeder | Lateral | Peak load | T link |", "|---|---|---|---|"] + [f"| {t[n]} | {q['from']}-{q['to']} | {q['peak_a']:.0f} A | {q['rating_a']}T |" for n in NETS for q in fuses[n]]
    L += ["", "## 4. What fixes the slow faults?", "", "Each option adds reclosers, sets every device again and replays every fault.", "", "![Options](slow_clearing_options.png)", "",
          "| Feeder | Option | Slowest bolted fault | Buses over 2 s | Coordinated | 20 ohm fault detected |", "|---|---|---|---|---|---|"]
    L += [f"| {t[n]} | {o['option']} | {o['slowest_s']:.2f} s | {len(o['slow_buses'])} | {o['checks']['coordinated']} of {o['checks']['buses']} | {o['checks']['resistive_seen']} of {o['checks']['buses']} |" for n in NETS for o in d[n]["options"]]
    L += ["", "## 5. Does the DER from step 1 still fit?", "", "Each three-phase bus gets the largest DER that passed step 1. The faults are then solved again with the DER connected, on the scheme as designed.", "",
          "| Feeder | DER type | Buses studied | Step 1 size still fits | Cuts relay current by over 10% | Relay or recloser loses reach | Can trip on backfeed |", "|---|---|---|---|---|---|---|"]
    for n in NETS:
        for k in ("inverter", "synchronous"):
            q = [r for r in der[n]["rows"] if r["kind"] == k]
            bad = lambda c: sum(not r["ok"][c] for r in q)  # noqa: B023, E731
            L.append(f"| {t[n]} | {k} | {len(q)} | {sum(r['protection_kw'] >= r['kw'] for r in q)} | {bad('cut')} | {bad('reach')} | {bad('backfeed')} |")
    L += ["", "All rows: [13-bus](der_protection_ieee13.csv), [123-bus](der_protection_ieee123.csv).", "", *provenance.markdown("protection"), "## 6. Assumptions", ""]
    L += [f"- {a}" for a in d["ieee123"]["p"]["assumptions"] + der["ieee123"]["assumptions"]]
    (OUT / "protection.md").write_text("\n".join(L) + "\n")
