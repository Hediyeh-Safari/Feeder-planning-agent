"""Cross-check: replay one fault in OpenDSS's own time simulation, with its own Fuse and Relay objects."""
from __future__ import annotations

import opendssdirect as dss

from .protection import Scheme, relay_time


def replay(network: str, bus: str, kind: str, phases: tuple[int, ...], scheme: Scheme | None = None) -> dict:
    """Operating time of the primary device: this repo's calculation against OpenDSS in dynamic mode."""
    s = scheme or Scheme(network)
    f, name = s.f, s.chain[bus][-1]
    d = s.devices[name]
    ours = s.time(name, s.fault(bus, kind, phases)["seen"])
    m = [1.05 * 1.02**k for k in range(180)]
    f.cmd(f"new tcc_curve.vi npts={len(m)} c_array={m} t_array={[relay_time(x, 1.0) for x in m]}")
    if d["kind"] == "fuse":
        f.cmd(f"new fuse.dut monitoredobj=line.{name} monitoredterm=1 fusecurve=tlink ratedcurrent={d['rating_a']} delay=0")
    else:
        f.cmd(f"new relay.dut monitoredobj=line.{name} monitoredterm=1 type=current phasecurve=vi groundcurve=vi phasetrip={d['phase_pickup_a']} "
              f"groundtrip={d['ground_pickup_a']} tdphase={d['phase_dial']} tdground={d['ground_dial']} shots=1 delay=0")
    if kind == "LG":
        f.cmd(f"new fault.replay phases=1 bus1={bus}.{phases[0]} bus2={bus}.0 r=0.00001")
    elif kind == "LL":
        f.cmd(f"new fault.replay phases=1 bus1={bus}.{phases[0]} bus2={bus}.{phases[1]} r=0.00001")
    else:
        raise ValueError("replay handles LG and LL faults")
    step = 0.001
    f.cmd("set controlmode=time")
    f.cmd(f"set mode=dynamic stepsize={step} number=1")
    t, start = 0.0, None
    while t < 10:
        f.cmd("solve")
        t += step
        dss.Circuit.SetActiveElement(f"line.{name}")
        if any(dss.CktElement.IsOpen(1, p + 1) for p in range(dss.CktElement.NumPhases())):
            start = t
            break
    return {"study": "replay", "network": network, "bus": bus, "fault": kind, "device": name, "device_kind": d["kind"],
            "calculated_s": round(ours, 3), "opendss_s": None if start is None else round(start, 3)}
