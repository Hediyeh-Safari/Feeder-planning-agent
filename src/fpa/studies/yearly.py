"""One year, hour by hour, through OpenDSS: how often is a limit reached, and how often does power flow backwards?"""
from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context

import numpy as np

from ..engine import Feeder
from .loadflow import violations


def add_rooftop(f: Feeder) -> list[tuple[str, float]]:
    """PV spread over the feeder in proportion to load, at the same terminals as each load. Returns (name, share)."""
    total, out = sum(f.base_kw.values()), []
    for x in f.loads():
        n = f"pv_{x['id']}"
        nodes = ".".join(map(str, x["phases"]))
        conn = "delta" if x["delta"] else "wye"
        ph = 3 if len(x["phases"]) == 3 else 1
        f.edit(f"new generator.{n} phases={ph} bus1={x['bus']}.{nodes} kv={x['kv']} conn={conn} kw=0.001 pf=1 model=1 vminpu=0.7 vmaxpu=1.3")
        out.append((n, f.base_kw[x["id"]] / total))
    return out


def run_hours(network: str, load, pv, pv_kw: float) -> dict[str, np.ndarray]:
    """load: fraction of the IEEE peak load per hour. pv: fraction of PV rating per hour."""
    f = Feeder(network)
    gens = add_rooftop(f) if pv_kw else []
    keys = ("source_kw", "loss_kw", "loading_pct", "vmin", "vmax", "over", "volt")
    out = {k: np.zeros(len(load)) for k in keys}
    for i, (m, g) in enumerate(zip(load, pv)):
        f.scale_load(float(m))
        for n, share in gens:
            f.cmd(f"generator.{n}.kw={max(pv_kw * share * g, 1e-6):.6f}")
        s = f.solve()
        v = violations(s)
        out["source_kw"][i], out["loss_kw"][i], out["loading_pct"][i] = s.source_kw, s.loss_kw, s.max_loading[0]
        out["vmin"][i], out["vmax"][i] = s.vmin[0], s.vmax[0]
        out["over"][i] = any("overload" in x["type"] for x in v)
        out["volt"][i] = any("voltage" in x["type"] for x in v)
    return out


def run_year(network: str, load, pv, pv_kw: float, chunks: int = 4) -> dict[str, np.ndarray]:
    """Same as run_hours, split across processes because OpenDSS holds one circuit per process."""
    a, b = np.array_split(np.asarray(load, float), chunks), np.array_split(np.asarray(pv, float), chunks)
    with ProcessPoolExecutor(max_workers=min(chunks, os.cpu_count() or 1), mp_context=get_context("spawn")) as pool:
        parts = list(pool.map(run_hours, [network] * chunks, a, b, [pv_kw] * chunks))
    return {k: np.concatenate([p[k] for p in parts]) for k in parts[0]}
