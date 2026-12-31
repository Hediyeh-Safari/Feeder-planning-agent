"""Day-ahead load and solar forecast from real data, then a full year on both feeders in OpenDSS."""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..config import criteria
from ..forecast.data import fetch_weather, load_data
from ..forecast.model import backtest_load, backtest_pv, pv_output, simulate_peaks
from .contingency import load_sweep
from .hosting import hosting_capacity
from .loadflow import run_loadflow
from .yearly import run_year

NETS = ("ieee13", "ieee123")
PV_KW = (0, 1000, 2000, 3000, 4000)


def minimum_load(load: pd.Series, pv: pd.Series) -> dict:
    """The lowest load as a fraction of the peak, at any hour and while the sun is up, and the PV size that never exceeds load."""
    sun = pv > 0.02
    r = (load / pv)[sun]
    return {"any_hour": round(float(load.min()), 3), "any_hour_at": str(load.idxmin()), "pv_above_half": round(float(load[pv > 0.5].min()), 3),
            "pv_size_no_reverse": round(float(r.min()), 3), "pv_size_no_reverse_at": str(r.idxmin())}


def warnings_table(actual: np.ndarray, warned: np.ndarray) -> dict:
    a, w = actual > 0, warned > 0
    return {"overload_hours": int(a.sum()), "warned_in_advance": int((a & w).sum()), "missed": int((a & ~w).sum()), "false_alarms": int((~a & w).sum())}


def restoration_limit(step: float = 0.01) -> dict:
    """Highest load level at which the step 3 plan for a fault in S2 works with today's settings, and with a higher recloser setting."""
    ok = full = 0.0
    for r in load_sweep("S2", levels=tuple(np.round(np.arange(0.70, 1.0001, step), 3))):
        if r["restored_pct"] == 100:
            full = max(full, r["load_mult"])
            if not r["protection_trips"]:
                ok = max(ok, r["load_mult"])
    return {"works_as_set_up_to": ok, "works_with_higher_setting_up_to": full}


def forecast_study(d: pd.DataFrame | None = None, weather: pd.DataFrame | None = None) -> tuple[dict, dict]:
    """Returns (summary, hourly tables). The feeder's published peak load stands for the highest hour of the test year."""
    c = criteria()["forecast"]
    d = load_data() if d is None else d
    weather = fetch_weather() if weather is None else weather
    load_r, load_t = backtest_load(d)
    pv_r, pv_t = backtest_pv(d)
    peaks = simulate_peaks(d, weather)
    top = float(load_t.actual.max())
    shape = (load_t.actual / top).rename("load")
    pv = pv_output(d)[c["test_start"]:]
    low = minimum_load(shape, pv)
    year, feeder = {}, {}
    for n in NETS:
        rows = []
        for kw in PV_KW:
            y = run_year(n, shape, pv, kw)
            year[(n, kw)] = pd.DataFrame(y, index=shape.index)
            rows.append({"pv_kw": kw, "hours_over_rating": int(y["over"].sum()), "hours_outside_voltage": int(y["volt"].sum()), "hours_reverse": int((y["source_kw"] < 0).sum()),
                         "energy_from_grid_mwh": round(float(y["source_kw"].clip(0).sum()) / 1000), "energy_sent_back_mwh": round(float(-y["source_kw"].clip(max=0).sum()) / 1000),
                         "losses_mwh": round(float(y["loss_kw"].sum()) / 1000, 1), "peak_kw": round(float(y["source_kw"].max())), "lowest_kw": round(float(y["source_kw"].min())), "max_loading_pct": round(float(y["loading_pct"].max()), 1)})
        old = hosting_capacity(n, ["all"])
        new = hosting_capacity(n, ["all"], min_load_mult=low["any_hour"])
        rev = lambda h: min(r["limit_by_criterion_kw"]["reverse_flow"] for r in h["rows"])  # noqa: E731
        free = lambda h: {r["bus"]: r["hosting_if_reverse_flow_allowed_kw"] for r in h["rows"]}  # noqa: E731
        a, b = free(old), free(new)
        sun = pv > 0.02
        s0 = year[(n, 0)].source_kw
        feeder[n] = {"pv": rows, "no_reverse_kw_assumed_35pct": rev(old), "no_reverse_kw_measured_minimum": rev(new),
                     "pv_kw_never_reverse": int((s0 / pv)[sun].min() // 10 * 10),  # losses fall as PV grows, so this is checked by solving below
                     "buses_with_other_limits_changed": sum(abs(a[k] - b[k]) > 20 for k in a), "buses": len(a)}
        y = run_year(n, shape, pv, feeder[n]["pv_kw_never_reverse"])
        while (y["source_kw"] < 0).any():
            feeder[n]["pv_kw_never_reverse"] -= 10
            y = run_year(n, shape, pv, feeder[n]["pv_kw_never_reverse"])
    base = year[("ieee123", 0)]
    warn = {}
    for name, col in (("model", "model"), ("upper band (P90)", "p90"), ("same hour yesterday", "same hour yesterday"), ("same hour last week", "same hour last week")):
        warn[name] = warnings_table(base.over.to_numpy(), run_year("ieee123", load_t[col] / top, pv * 0, 0)["over"])
    lim = restoration_limit()
    share = lambda x: round(100 * float((shape <= x).mean()), 1)  # noqa: E731
    lim |= {"hours_pct_as_set": share(lim["works_as_set_up_to"]), "hours_pct_with_higher_setting": share(lim["works_with_higher_setting_up_to"])}
    levels = {}
    for k in ("p50", "p90"):
        m = peaks[k] / top
        levels[k] = {"share_of_test_year_peak": round(m, 3), **{n: run_loadflow(n, round(m, 4))["results"]["max_line_loading_pct"] for n in NETS}}
    out = {"study": "forecast", "area": c["fsa"], "from": str(d.index[0]), "to": str(d.index[-1]), "hours": len(d), "missing_hours": int(pd.date_range(d.index[0], d.index[-1], freq="h").size - len(d)),
           "test_from": str(shape.index[0]), "test_to": str(shape.index[-1]), "area_peak_kw": round(top), "load_forecast": load_r, "solar_forecast": pv_r, "peak_simulation": peaks | {"feeder": levels},
           "minimum_load": low, "feeder": feeder, "overload_warning": warn, "restoration": lim,
           "assumptions": ["The IEEE feeders come with one peak load and no yearly data. The highest hour of the test year is set equal to that published peak",
                           "All loads follow the same hourly shape, at a constant power factor",
                           "The area data covers homes and small businesses under 50 kW, not large customers",
                           "The main forecast uses the weather that really happened in place of a weather forecast, so its error is a best case",
                           "Solar output is modelled from satellite irradiance, not metered. PV is spread over the feeder in proportion to load",
                           f"PV faces south at {c['pv_tilt_deg']} degrees, DC/AC ratio {c['pv_dc_ac']}, {c['pv_loss_pct']}% system losses",
                           "The weather model cannot forecast loads far outside what the four years contain"]}
    return out, {"load": load_t, "pv": pv_t, "pv_shape": pv, "shape": shape, "year": year}
