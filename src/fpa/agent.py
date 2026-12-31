"""Ask a planning question in plain words. Claude picks the studies; OpenDSS computes every number.

The loop is written out here because each answer is checked before it is shown: a number that is
not in a study result, the question or the skill files is sent back once, then flagged.
"""
from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Literal

import anthropic
from anthropic import beta_tool
from pydantic import Field

from .config import ROOT
from .engine import StudyError

MODEL = "claude-opus-5-6"
MAX_TURNS = 12
Network = Literal["ieee13", "ieee123"]
Load = Annotated[float, Field(gt=0, le=2, description="Load as a multiple of the published peak")]
Light = Annotated[float, Field(gt=0, le=1, description="Minimum load as a multiple of peak")]
Buses = Annotated[list[str], Field(min_length=1, max_length=12, description="Bus names, for example 83 or 675")]
REPORTS = {"planning": "feeder_planning.md", "protection": "protection.md", "switching": "switching.md",
           "forecast": "forecast.md", "cia": "cia.md", "events": "events.md"}


@beta_tool
def qa(network: Network) -> str:
    """Check that a feeder model is complete and solves."""
    from .studies.model_qa import check_model
    return json.dumps(check_model(network))


@beta_tool
def validate(network: Network) -> str:
    """Compare the model with the published IEEE load flow and fault currents."""
    from .studies.faults import validate_faults
    from .studies.loadflow import validate_loadflow
    return json.dumps({"load_flow": validate_loadflow(network), "faults": validate_faults(network)})


@beta_tool
def loadflow(network: Network, load_mult: Load = 1.0) -> str:
    """Solve the load flow and list every voltage, loading and unbalance violation."""
    from .studies.loadflow import run_loadflow
    return json.dumps(run_loadflow(network, load_mult))


@beta_tool
def fixes(network: Network, load_mult: Load = 1.0, min_load_mult: Light = 0.35) -> str:
    """Compare fixes for the violations, each tested at peak and at minimum load."""
    from .studies.fixes import compare_fixes
    return json.dumps(compare_fixes(network, load_mult, min_load_mult))


@beta_tool
def hosting(network: Network, buses: Buses, min_load_mult: Light = 0.35, load_mult: Load = 1.0) -> str:
    """Find the largest DER that fits at each bus and the limit that stops it."""
    from .studies.hosting import hosting_capacity
    return json.dumps(hosting_capacity(network, buses, min_load_mult, load_mult))


@beta_tool
def faults(network: Network, buses: Buses) -> str:
    """Calculate the fault currents at the named buses."""
    from .studies.faults import fault_table
    return json.dumps(fault_table(network, buses))


@beta_tool
def protection(network: Network, buses: Buses) -> str:
    """Check the example relay, reclosers and fuses. Totals cover the whole feeder; rows cover the named buses."""
    from .studies.protection import protection as study
    out = study(network)
    known = {r["bus"] for r in out["rows"]}
    if missing := [b for b in buses if b not in known]:
        raise ValueError(f"no protection result for bus {', '.join(missing)}")
    return json.dumps(out | {"rows": [r for r in out["rows"] if r["bus"] in buses]})


@beta_tool
def protection_options() -> str:
    """Compare extra reclosers that speed up slow fault clearing on the 123-bus feeder."""
    from .studies.protection import slow_clearing_options
    return json.dumps(slow_clearing_options("ieee123"))


@beta_tool
def der_protection(network: Network, buses: Buses, kw: Annotated[int, Field(gt=0)] | None = None) -> str:
    """Check whether a DER upsets the protection, as an inverter and as a synchronous generator.

    Args:
        kw: DER size. Leave it out to use the hosting limit from the planning study.
    """
    from .studies.protection import der_impact
    return json.dumps(der_impact(network, buses, kw))


@beta_tool
def restore(network: Network, section: Literal["S1", "S2", "S3", "S4", "S5"] | None = None,
            load_mult: Load = 1.0, external_ties: bool = False) -> str:
    """Isolate a faulted section and restore the rest.

    Args:
        section: 123-bus only. Leave it out to scan all five sections.
        external_ties: Allow ties to other feeders. Their capacity is an assumption, so use only when asked.
    """
    from .studies.contingency import n1_scan, plan_restoration, switch_13
    if network == "ieee13":
        if section:
            raise ValueError("the 13-bus feeder has no sections; leave section out")
        return json.dumps(switch_13(load_mult))
    return json.dumps(plan_restoration(section, load_mult, external_ties) if section else n1_scan(load_mult, external_ties))


@beta_tool
def transfer(load_mult: Load = 1.0) -> str:
    """Move load to another path on the 123-bus feeder without an outage."""
    from .studies.contingency import planned_transfer
    return json.dumps(planned_transfer(load_mult))


@beta_tool
def cia(application: Literal["001-solar-2500", "002-battery-500", "003-solar-25-single-phase", "004-incomplete"]) -> str:
    """Draft an Ontario connection impact assessment for one of the made-up sample applications."""
    from .studies.cia import assess, load_application
    return json.dumps(assess(load_application(ROOT / "examples/applications" / f"{application}.yaml")))


@beta_tool
def event(network: Network) -> str:
    """Rebuild the sample outage on a feeder from its synthetic records."""
    from .events.rebuild import rebuild
    out = rebuild(network, ROOT / "data/events")
    del out["series"]
    return json.dumps(out)


@beta_tool
def read_report(name: Literal["planning", "protection", "switching", "forecast", "cia", "events"]) -> str:
    """Read a finished report. Use it for the yearly forecast, which takes minutes to rerun, and for whole-feeder tables."""
    return (ROOT / "reports" / REPORTS[name]).read_text()


TOOLS = [qa, validate, loadflow, fixes, hosting, faults, protection, protection_options, der_protection,
         restore, transfer, cia, event, read_report]


def system_prompt() -> str:
    skills = [p.read_text() for p in sorted((ROOT / "skills").glob("*/SKILL.md"))]
    return """You answer distribution planning questions for an engineer, using two IEEE test feeders.

Each tool runs a study in OpenDSS. Choose the studies, then explain the results.
- Take every number from a tool result. Do no arithmetic and do not answer from memory.
- Write numbers as digits, as the tool gives them. You may round to fewer decimals, or change kW to MW, A to kA and a fraction to a percent.
- If no tool can answer the question, say so.
- Start with the answer. Then give the numbers behind it and the assumptions that matter. Keep it under 200 words.
- Say when data is synthetic, a sample or an assumption. Results are for screening and need an engineer's review.

The skills below say when to run each study and what to report. Their `fpa` commands match your tools:
`fpa der-protection` is the tool `der_protection`, and so on. You cannot run other commands.

""" + "\n\n".join(skills)


NUMBER = re.compile(r"(?<![A-Za-z_\d.])(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?(?!\d)(\s?(?:%|percent\b|MW|MVA|Mvar|kA|kV\b))?(?![a-c]\b)")
KILO = ("MW", "MVA", "Mvar", "kA", "kV")


def _numbers(text: str) -> list[tuple[str, float, int, str]]:
    """(as written, value, decimals, unit) for each number that is not part of a name such as S2 or l115."""
    return [(m[0].strip(), float(m[1].replace(",", "") + (m[2] or "")), len(m[2] or ".") - 1, (m[3] or "").strip())
            for m in NUMBER.finditer(text)]


def unsupported(answer: str, sources: list[str]) -> list[str]:
    """Numbers in the answer that no source contains, allowing for rounding and a change of unit."""
    known = {v for s in sources for _, v, _, _ in _numbers(s)}
    answer = re.sub(r"(?m)^\s*\d+[.)]\s", "", answer)  # list numbering
    answer = re.sub(r"\b(13|123)[- ]bus\b", "", answer)
    bad = []
    for text, v, places, unit in _numbers(answer):
        half = 0.5 * 10 ** -places + 1e-9
        scale = 100 if unit in ("%", "percent") else 1e-3 if unit in KILO else 1
        if not any(abs(k - v) <= half or abs(k * scale - v) <= half for k in known):
            bad.append(text)
    return list(dict.fromkeys(bad))


@dataclass
class Answer:
    text: str
    calls: list[dict] = field(default_factory=list)
    unsupported: list[str] = field(default_factory=list)


def _run(block, say) -> tuple[dict, dict]:
    tool = next((t for t in TOOLS if t.name == block.name), None)
    say(f"  {block.name} {json.dumps(block.input)}")
    try:
        if tool is None:
            raise ValueError(f"no tool named {block.name}")
        out, failed = tool.call(block.input), False
    except (ValueError, KeyError, OSError, StudyError) as e:
        out, failed = f"error: {e}", True
        say(f"    {out}")
    return ({"type": "tool_result", "tool_use_id": block.id, "content": out, "is_error": failed},
            {"tool": block.name, "input": block.input, "failed": failed, "result": out})


def ask(question: str, client=None, effort: str = "medium", say=lambda s: print(s, file=sys.stderr)) -> Answer:
    client = client or anthropic.Anthropic()
    system = system_prompt()
    messages: list[dict] = [{"role": "user", "content": question}]
    calls: list[dict] = []
    corrected = False
    for _ in range(MAX_TURNS):
        r = client.beta.messages.create(
            model=MODEL, max_tokens=16000, system=system, tools=TOOLS, messages=messages,
            thinking={"type": "adaptive"}, output_config={"effort": effort}, cache_control={"type": "ephemeral"},
            betas=["server-side-fallback-2026-07-01"], fallbacks="default")
        if r.stop_reason not in ("tool_use", "end_turn"):
            raise StudyError(f"the model stopped early: {r.stop_reason}")
        messages.append({"role": "assistant", "content": r.content})
        if r.stop_reason == "tool_use":
            done = [_run(b, say) for b in r.content if b.type == "tool_use"]
            messages.append({"role": "user", "content": [d[0] for d in done]})
            calls += [d[1] for d in done]
            continue
        text = "\n".join(b.text for b in r.content if b.type == "text").strip()
        bad = unsupported(text, [question, system] + [c["result"] for c in calls if not c["failed"]])
        if not bad or corrected:
            return Answer(text, calls, bad)
        corrected = True
        say(f"  number check: {', '.join(bad)} not found in any result, asking again")
        messages.append({"role": "user", "content": f"Automatic number check: {', '.join(bad)} is not in any tool result. "
                         "Run the study that gives it, or leave it out. Then write the full answer again."})
    raise StudyError(f"no answer after {MAX_TURNS} turns")


def main(question: str, effort: str = "medium", trace: str | None = None) -> int:
    try:
        a = ask(question, effort=effort)
    except StudyError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except TypeError as e:
        if "authentication method" not in str(e):
            raise
        print("error: not signed in. Run `ant auth login` or set ANTHROPIC_API_KEY. See the README.", file=sys.stderr)
        return 2
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as e:
        print(f"error: sign-in refused: {e}", file=sys.stderr)
        return 2
    except anthropic.RateLimitError:
        print("error: rate limited, try again later", file=sys.stderr)
        return 2
    except anthropic.APIStatusError as e:
        print(f"error: the API answered {e.status_code}: {e.message}", file=sys.stderr)
        return 2
    except anthropic.APIConnectionError as e:
        print(f"error: could not reach the API: {e}", file=sys.stderr)
        return 2
    print(a.text)
    if trace:
        Path(trace).write_text(json.dumps({"question": question, "model": MODEL, "calls": a.calls, "answer": a.text,
                                           "unsupported_numbers": a.unsupported}, indent=2))
    if a.unsupported:
        print(f"\nWARNING: not found in any study result: {', '.join(a.unsupported)}. Do not use these numbers.")
        return 3
    return 0
