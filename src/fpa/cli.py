"""fpa: run a study, print JSON. Skills and the agent call the same functions."""
from __future__ import annotations

import argparse
import json
import sys

from .engine import NETWORKS, StudyError
from .studies.fixes import compare_fixes
from .studies.hosting import hosting_capacity
from .studies.loadflow import run_loadflow, validate_loadflow
from .studies.model_qa import check_model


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
    r = sub.add_parser("report", help="run step 1 end to end and write reports/feeder_planning.md")
    r.set_defaults(fn=None)
    a = p.parse_args(argv)
    if a.cmd == "report":
        from .report import feeder_planning_report
        print(feeder_planning_report())
        return 0
    try:
        out = a.fn(a)
    except (ValueError, StudyError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
