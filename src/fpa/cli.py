"""fpa: run a study, print JSON. Skills and the agent call the same functions."""
from __future__ import annotations

import argparse
import json
import sys

from .config import ROOT
from .engine import NETWORKS, StudyError
from .studies.contingency import n1_scan, plan_restoration, planned_transfer, switch_13
from .studies.faults import fault_table, validate_faults
from .studies.fixes import compare_fixes
from .studies.hosting import hosting_capacity
from .studies.loadflow import run_loadflow, validate_loadflow
from .studies.model_qa import check_model
from .studies.protection import der_impact, protection, slow_clearing_options


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="fpa", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    def study(name, help_, fn, **opts):
        s = sub.add_parser(name, help=help_)
        s.add_argument("--network", default="ieee13", choices=sorted(NETWORKS))
        for flag, kw in opts.items():
            s.add_argument("--" + flag.replace("_", "-"), **kw)
        s.set_defaults(fn=fn)

    load = dict(type=float, default=1.0, help="load multiplier on the published peak")
    light = dict(type=float, default=0.35, help="minimum load as a multiple of peak")
    prof = dict(default=None, help="criteria profile from config/criteria.yaml")
    study("qa", "check the model", lambda a: check_model(a.network))
    study("validate", "compare with the published IEEE load flow", lambda a: validate_loadflow(a.network))
    study("loadflow", "load flow and criteria check", lambda a: run_loadflow(a.network, a.load_mult, a.profile), load_mult=load, profile=prof)
    study("fixes", "compare fixes for violations", lambda a: compare_fixes(a.network, a.load_mult, a.min_load_mult, a.profile),
          load_mult=load, min_load_mult=light, profile=prof)
    study("hosting", "DER hosting capacity by bus",
          lambda a: hosting_capacity(a.network, a.buses, a.min_load_mult, a.load_mult, a.pf, a.profile),
          buses=dict(nargs="*", default=None), min_load_mult=light, load_mult=load, pf=dict(type=float, default=1.0), profile=prof)
    some = dict(nargs="*", default=None)
    study("faults", "fault current at every bus", lambda a: fault_table(a.network, a.buses), buses=some)
    study("validate-faults", "compare with the published IEEE fault currents", lambda a: validate_faults(a.network))
    study("protection", "place, set and check relays, reclosers and fuses", lambda a: protection(a.network))
    study("protection-options", "compare extra reclosers for slow faults", lambda a: slow_clearing_options(a.network))
    study("der-protection", "effect of a DER on fault currents and protection", lambda a: der_impact(a.network, a.buses, a.kw, a.kinds),
          buses=some, kw=dict(type=int, default=None, help="DER size; default is the step 1 hosting limit"),
          kinds=dict(nargs="*", default=["inverter", "synchronous"], choices=["inverter", "synchronous"]))
    def restore(a):
        if a.network == "ieee13":
            return switch_13(a.load_mult)
        return plan_restoration(a.section, a.load_mult, a.external_ties) if a.section else n1_scan(a.load_mult, a.external_ties)

    study("restore", "isolate a faulted section and restore the rest", restore, section=dict(default=None, help="S1 to S5; default is all"),
          load_mult=load, external_ties=dict(action="store_true", help="allow ties to other feeders (assumed capacity)"))
    study("transfer", "move load to another path without an outage (123-bus)", lambda a: planned_transfer(a.load_mult), load_mult=load)
    def forecast(a):
        from .studies.forecast import forecast_study  # needs the optional forecast packages
        return forecast_study()[0]

    sub.add_parser("forecast", help="day-ahead load and solar forecast, and a year on both feeders (downloads public data)").set_defaults(fn=forecast)
    def cia(a):
        from .cia_report import draft
        from .studies.cia import assess, load_application
        out = assess(load_application(a.application))
        if a.draft:
            print(draft(out))
            raise SystemExit(0)
        return out

    s = sub.add_parser("cia", help="draft a connection impact assessment for one application (Ontario)")
    s.add_argument("application", help="YAML file, see examples/applications")
    s.add_argument("--draft", action="store_true", help="print the draft document instead of JSON")
    s.set_defaults(fn=cia)
    def event(a):
        from pathlib import Path

        from .events.rebuild import rebuild
        out = rebuild(a.network, Path(a.folder))
        del out["series"]
        return out

    study("event", "rebuild an outage from its records (the sample records are synthetic)", event, folder=dict(default=str(ROOT / "data/events"), help="folder with one subfolder of records per network"))
    q = sub.add_parser("ask", help="ask in plain words; Claude picks the studies (needs the agent extra and an API sign-in)")
    q.add_argument("question")
    q.add_argument("--effort", default="medium", choices=["low", "medium", "high", "xhigh", "max"])
    q.add_argument("--trace", help="write every study call and its result to this JSON file")
    q.set_defaults(fn=None)
    r = sub.add_parser("report", help="run a study end to end and write its report and page")
    r.add_argument("--study", default="planning", choices=["planning", "protection", "switching", "forecast", "cia", "events"])
    r.set_defaults(fn=None)
    a = p.parse_args(argv)
    if a.cmd == "ask":
        from .agent import main as ask_main  # needs the optional agent package
        return ask_main(a.question, a.effort, a.trace)
    if a.cmd == "report":
        if a.study == "events":
            from .event_report import event_report
            print(event_report())
            return 0
        if a.study == "cia":
            from .cia_report import cia_report
            print(cia_report())
            return 0
        if a.study == "forecast":
            from .forecast_report import forecast_report
            print(forecast_report())
            return 0
        if a.study == "switching":
            from .switching_report import switching_report
            print(switching_report())
            return 0
        if a.study == "protection":
            from .protection_report import protection_report
            print(protection_report())
            return 0
        from .report import feeder_planning_report
        print(feeder_planning_report())
        return 0
    try:
        out = a.fn(a)
    except (ValueError, KeyError, OSError, StudyError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
