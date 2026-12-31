"""Step 5 report: drafts one assessment per application, an overview and the interactive page. Data comes from study results only."""
from __future__ import annotations

import json
import re

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from . import provenance
from .config import ROOT
from .engine import Feeder
from .studies.cia import assess, cite, load_application, rules, study_days
from .visual import INK, RAMP, TITLE, coordinates, fill

OUT = ROOT / "reports"
WORD = {"met": "Met", "not met": "Not met", "condition": "Condition", "engineer": "Engineer decides"}
OUTCOME = {"change needed": "Change needed", "conditions": "Can connect with conditions", "acceptable": "Can connect", "incomplete": "Return to applicant", "micro": "Micro process"}


def _where(c: dict) -> str:
    return f"[{c['document']}]({c['url']}), s. {c['section']}" if c["url"] and not c["section"].startswith(("Appendix", "slide")) else f"[{c['document']}]({c['url']}), {c['section']}" if c["url"] else c["document"]


def _table(checks):
    return ["| Check | Result | Limit | Status | Rule from |", "|---|---|---|---|---|"] + [
        f"| {c['check']} | {c['value']}{'. ' + c['note'] if c['note'] else ''} | {c['limit']} | **{WORD[c['status']]}** | {_where(c)} |" for c in checks]


def draft(r: dict) -> str:
    a, t = r["application"], r["route"]
    L = [f"# DRAFT connection impact assessment, {a['id']}", "", "> Made-up application on a public IEEE test feeder. A draft for an engineer to review, not a decision.", "",
         f"**{OUTCOME[r['outcome']]}.** {r['summary']}", "", "## 1. The request", "", "| | |", "|---|---|",
         f"| Applicant | {a['applicant']} |", f"| Connection point | bus {a['bus']}, phase {a['phases']}, {TITLE[a['network']]}, {t['feeder_kv']} kV |",
         f"| Size | {a['kw']:,} kW {a['technology']}, {a['units']} unit{'s' if a['units'] > 1 else ''} |", f"| Size class | {t['category']}{', simplified assessment' if t['simplified'] else ''} |", f"| Studied by | {', '.join(t['studies'])} |", "",
         "## 2. Is the application complete?", "", "| Item | Received | Rule from |", "|---|---|---|"]
    L += [f"| {c['item']} | {'yes' if c['ok'] else '**missing**'} | {_where(c)} |" for c in r["completeness"]]
    L += ["", "## 3. Dates", "", "| Date | Step | Rule from |", "|---|---|---|"] + [f"| {d['date']} | {d['what']} | {d.get('section', '')} |" for d in r["dates"]]
    if r["checks"]:
        L += ["", f"## 4. Checks at {a['kw']:,} kW", "", f"Solved in OpenDSS at peak load and at {100 * r['light_load']:.0f}% of peak, the light load that step 4 found in real Ontario data for this kind of DER.", "", *_table(r["checks"])]
    if r["options"]:
        L += ["", "## 5. What would work?", "", "| Option | Checks not met | Left to an engineer |", "|---|---|---|"] + [f"| {o['option']} | {', '.join(o['still_not_met']) or 'none'} | {', '.join(o['engineer']) or 'none'} |" for o in r["options"]]
        L += ["", f"### Checks at {r['options'][-1]['kw']:,} kW", "", *_table(r["options"][-1]["checks"])]
    if r.get("conditions"):
        L += ["", "## Conditions", ""] + [f"- {c}" for c in r["conditions"]]
    if r["checks"]:
        L += ["", "## For the engineer to decide", ""] + [f"- [ ] {x}" for x in r["engineer_decides"]] + ["", "Reviewed by: ____________________  P.Eng. no.: __________  Date: __________"]
    return "\n".join(L) + "\n"


def _figure(r: dict):
    c = {k: [] for k in ("a", "b")}
    lim = {"largest_unit": 4, "whole_trip": 4}
    num = lambda x: float(re.sub("[^0-9.]", "", x["value"].split(" to ")[-1].split("%")[0]))  # noqa: E731
    size = [(r["application"]["kw"], r["checks"]), (r["options"][-1]["kw"], r["options"][-1]["checks"])]
    labels = []
    for k in ("voltage", "largest_unit", "whole_trip"):
        labels.append({"voltage": "Voltage rise above 1.00 pu\n(limit 6%)", "largest_unit": "Largest unit connects\n(limit 4%)", "whole_trip": "Whole site trips\n(limit 4%)"}[k])
        for key, (_, ch) in zip("ab", size):
            q = next(x for x in ch if x["id"] == k)
            c[key].append(100 * (num(q) - 1) / 6 * 100 if k == "voltage" else num(q) / lim[k] * 100)
    fig, ax = plt.subplots(figsize=(9, 3.6), dpi=150)
    for i in range(3):
        for key, dy, col, (kw, _) in zip("ab", (0.2, -0.2), (RAMP[4], RAMP[1]), size):
            ax.barh(2 - i + dy, c[key][i], height=0.34, color=col, label=f"{kw:,} kW" if i == 0 else None)
            ax.text(c[key][i] + 1.5, 2 - i + dy, f"{c[key][i]:.0f}%", va="center", fontsize=9.5, color=INK, bbox=dict(facecolor="white", edgecolor="none", pad=1), zorder=5)
    ax.axvline(100, color="#f47230", lw=2, zorder=1)
    ax.text(100, 2.62, "Limit", ha="center", fontsize=9.5, color=INK)
    ax.set_yticks([2, 1, 0], labels, color=INK)
    ax.set_xlim(0, 135)
    ax.set_xticks([])
    ax.tick_params(length=0)
    ax.spines[:].set_visible(False)
    ax.set_title(f"How much of each limit is used, {r['application']['kw']:,} kW solar at bus {r['application']['bus']}", loc="left", fontsize=12, color=INK, pad=20)
    ax.legend(loc="upper center", bbox_to_anchor=(0.4, 0), ncol=2, frameon=False, labelcolor=INK)
    fig.savefig(OUT / "cia_limits.png", bbox_inches="tight", facecolor="white")
    plt.close(fig)


def _overview(rs):
    L = ["# DER connection assessment for Ontario: four sample applications", "",
         "Generated by `fpa report --study cia`. The four applications are made up. The rules are real, and each check links to the document and section behind it. OpenDSS solves every electrical value. The tool drafts; an engineer decides.", "",
         "| Application | Request | Size class | Result | Draft |", "|---|---|---|---|---|"]
    for r in rs:
        a = r["application"]
        L.append(f"| {a['id']} | {a['kw']:,} kW {a['technology']}, bus {a['bus']}, {TITLE[a['network']]} | {r['route']['category']} | **{OUTCOME[r['outcome']]}.** {r['summary']} | [open](cia/{a['id']}.md) |")
    L += ["", "![Use of each limit](cia_limits.png)", "", "## Size classes and time limits", "", "| Class | Feeder below 15 kV | Feeder at 15 kV or more | Studied by | Time for the study |", "|---|---|---|---|---|",
          "| Micro | 12 kW or less | 12 kW or less | no study | micro process |",
          f"| Small | up to 500 kW | up to 1 MW | distributor | {study_days('small')} days, {study_days('small', reinforcement=True)} if the system needs reinforcement |",
          f"| Mid-sized | over 500 kW to 10 MW | over 1 MW to 10 MW | distributor and transmitter | {study_days('mid-sized', upstream=True)} days with the transmitter |",
          f"| Large | over 10 MW | over 10 MW | distributor, transmitter and IESO | {study_days('large', upstream=True)} days with the transmitter |", "",
          "Source: OEB DER Connection Procedures, version 3, s. 5.1 and 5.6. Days are counted from a complete application.", "",
          "## The rules used", "", "| Rule | Source |", "|---|---|"]
    L += [f"| {v['text']} | {_where(cite(k))}{', ' + cite(k)['date'] if cite(k)['date'] else ''} |" for k, v in rules()["rules"].items()]
    L += ["", "Transfer trip: the thresholds come from a 2022 Hydro One presentation, because that section could not be read in the 2026 requirements. Confirm it before use.", "",
          *provenance.markdown("cia"), "## Not covered", "", "- Grounding, temporary overvoltage, harmonics, flicker from clouds, and islanding detection", "- Other DER already connected or in the queue. The IEEE feeders have none", "- Costs, and the transmitter's and IESO's own studies"]
    (OUT / "cia.md").write_text("\n".join(L) + "\n")


def cia_report() -> str:
    rs = [assess(load_application(p)) for p in sorted((ROOT / "examples/applications").glob("*.yaml"))]
    (OUT / "cia").mkdir(exist_ok=True)
    for r in rs:
        (OUT / f"cia/{r['application']['id']}.md").write_text(draft(r))
    _figure(rs[0])
    _overview(rs)
    g = {}
    for n in ("ieee13", "ieee123"):
        f, xy = Feeder(n), coordinates(n)
        g[n] = {"title": TITLE[n], "src": "650" if n == "ieee13" else "150", "b": {b: xy[b] for b in f.bus_phases() if b in xy and b != "sourcebus"},
                "l": [[e["from"], e["to"], len(e["phases"])] for e in f.branches() if e["from"] in xy and e["to"] in xy and e["from"] != "sourcebus"]}
    data = {"runs": rs, "g": g, "word": WORD, "outcome": OUTCOME}
    style = re.search(r"<style>(.*?)</style>", (ROOT / "src/fpa/templates/report.html").read_text(), re.S)[1]
    html = fill("cia", (ROOT / "src/fpa/templates/cia.html").read_text()).replace("/*STYLE*/", style)
    (ROOT / "docs/cia.html").write_text(html.replace("/*DATA*/null", json.dumps(data, separators=(",", ":")).replace("</", "<\\/")))
    return "reports/cia.md"
