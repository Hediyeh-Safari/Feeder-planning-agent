"""Day-ahead load and solar forecasts, tested on 12 months the model has not seen, and a weather-based peak simulation."""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..config import criteria

# Calendar and weather. The earlier-hours columns were picked on October 2024 to September 2025, the year before the test year.
SHAPE_X = ["hour", "dow", "holiday", "doy_sin", "doy_cos", "temp", "temp_2h_ago", "temp_6", "temp_24", "temp_72", "ghi", "ghi_6"]
LOAD_X = SHAPE_X + ["lag24", "lag168", "day_mean", "day_max"]


def pv_output(w: pd.DataFrame) -> pd.Series:
    """AC output of a south-facing PV system, as a fraction of its AC rating. Modelled from satellite irradiance, not metered."""
    import pvlib

    c = criteria()["forecast"]
    lat, lon = c["solar_cell"]
    mid = w.index + pd.Timedelta(minutes=30)
    sun = pvlib.solarposition.get_solarposition(mid.tz_localize("Etc/GMT+5"), lat, lon)
    sun.index = w.index
    split = pvlib.irradiance.erbs(w.ghi, sun.zenith, w.index)
    poa = pvlib.irradiance.get_total_irradiance(c["pv_tilt_deg"], 180, sun.apparent_zenith, sun.azimuth, split["dni"], w.ghi, split["dhi"])["poa_global"].fillna(0)
    cell = pvlib.temperature.faiman(poa, w.temp)
    dc = pvlib.pvsystem.pvwatts_dc(poa, cell, c["pv_dc_ac"], -0.004) * (1 - c["pv_loss_pct"] / 100)
    return dc.clip(0, 1).rename("pv")


def features(d: pd.DataFrame) -> pd.DataFrame:
    import holidays

    ix = d.index
    hol = holidays.Canada(subdiv="ON", years=range(ix[0].year, ix[-1].year + 1))
    x = pd.DataFrame({"hour": ix.hour, "dow": ix.day_of_week, "holiday": [t in hol for t in ix.date]}, index=ix)
    a = 2 * np.pi * ix.day_of_year / 365.25
    x["doy_sin"], x["doy_cos"] = np.sin(a), np.cos(a)
    x["temp"], x["ghi"] = d.temp, d.ghi
    x["temp_24"], x["temp_72"] = d.temp.rolling(24, min_periods=1).mean(), d.temp.rolling(72, min_periods=1).mean()
    x["temp_2h_ago"] = d.temp.shift(2).bfill()
    x["temp_6"], x["ghi_6"] = d.temp.rolling(6, min_periods=1).mean(), d.ghi.rolling(6, min_periods=1).mean()
    if "load" in d:
        x["lag24"], x["lag168"] = d.load.shift(24), d.load.shift(168)
        g = d.load.groupby(ix.normalize())
        x["day_mean"] = g.mean().shift(1).reindex(ix.normalize()).to_numpy()  # yesterday's average and peak
        x["day_max"] = g.max().shift(1).reindex(ix.normalize()).to_numpy()
    return x.astype(float)


def _gbm(**kw):
    from sklearn.ensemble import HistGradientBoostingRegressor

    return HistGradientBoostingRegressor(max_iter=400, learning_rate=0.05, max_leaf_nodes=31, l2_regularization=1.0, random_state=0, early_stopping=False, **kw)


def _scores(y, p) -> dict:
    e = p - y
    day = lambda s: s.groupby(s.index.normalize()).max()  # noqa: E731
    return {"mape_pct": round(100 * float((e.abs() / y).mean()), 2), "mae_pct_of_peak": round(100 * float(e.abs().mean() / y.max()), 2),
            "daily_peak_mape_pct": round(100 * float((day(p) / day(y) - 1).abs().mean()), 2), "bias_pct": round(100 * float(e.mean() / y.mean()), 2)}


def backtest_load(d: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
    """Each month of the test year is forecast by a model trained only on the data before it."""
    start = pd.Timestamp(criteria()["forecast"]["test_start"])
    x, y = features(d), d.load
    stale = d.copy()  # what a forecaster knows with no weather forecast: yesterday's weather
    stale["temp"], stale["ghi"] = d.temp.shift(24).bfill(), d.ghi.shift(24).bfill()
    xs = features(stale)
    out = pd.DataFrame({"actual": y, "same hour yesterday": x.lag24, "same hour last week": x.lag168})[start:]
    for m in pd.period_range(start, d.index[-1], freq="M"):
        tr, te = x.index < m.start_time, (x.index >= m.start_time) & (x.index <= m.end_time)
        ok = tr & x.notna().all(axis=1).to_numpy()
        f = _gbm().fit(x.loc[ok, LOAD_X], y[ok])
        t = x.index[te]
        out.loc[t, "model"] = f.predict(x.loc[te, LOAD_X])
        out.loc[t, "model, no weather forecast"] = f.predict(xs.loc[te, LOAD_X])
        for q in (0.1, 0.9):
            out.loc[t, f"p{int(100 * q)}"] = _gbm(loss="quantile", quantile=q).fit(x.loc[ok, LOAD_X], y[ok]).predict(x.loc[te, LOAD_X])
    raw = float(((out.actual >= out.p10) & (out.actual <= out.p90)).mean())
    # The raw band is too narrow. Each month it is widened by what the earlier test months missed (split conformal).
    miss = np.maximum(out.p10 - out.actual, out.actual - out.p90) / out.model
    for m in pd.period_range(start, d.index[-1], freq="M")[1:]:
        past, now = out.index < m.start_time, (out.index >= m.start_time) & (out.index <= m.end_time)
        w = float(miss[past].quantile(0.8)) * out.model[now]
        out.loc[now, "p10"], out.loc[now, "p90"] = out.p10[now] - w, out.p90[now] + w
    names = ["same hour yesterday", "same hour last week", "model, no weather forecast", "model"]
    r = {n: _scores(out.actual, out[n]) for n in names}
    cover = float(((out.actual >= out.p10) & (out.actual <= out.p90)).mean())
    top, hit = out.actual.idxmax(), out.model.idxmax()
    return {"scores": r, "hours": len(out), "p10_p90_coverage_pct": round(100 * cover, 1), "coverage_before_correction_pct": round(100 * raw, 1), "peak_hour": str(top), "forecast_at_peak_error_pct": round(100 * float(out.model[top] / out.actual[top] - 1), 1),
            "forecast_peak_hour": str(hit), "by_month": {str(k): round(100 * float(v), 2) for k, v in ((out.model - out.actual).abs() / out.actual).groupby(out.index.to_period("M")).mean().items()}}, out


def backtest_pv(d: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
    """Day-ahead solar without a cloud forecast. Yesterday repeated, against a model that knows the sun's path and yesterday's clouds."""
    start = pd.Timestamp(criteria()["forecast"]["test_start"])
    pv = pv_output(d)
    ix = pv.index
    train = pv[ix < start]  # the clear-day shape comes from the training years only
    top = train.groupby([train.index.dayofyear // 10, train.index.hour]).max()
    env = pd.Series([top.get((a, b), 0.0) for a, b in zip(ix.day_of_year // 10, ix.hour)], index=ix)
    day = pv.groupby(ix.normalize()).sum() / env.groupby(ix.normalize()).sum()
    x = pd.DataFrame({"hour": ix.hour, "env": env, "doy": ix.day_of_year, "clear1": day.shift(1).reindex(ix.normalize()).to_numpy(), "clear2": day.shift(2).reindex(ix.normalize()).to_numpy(),
                      "dt": d.temp.shift(24)}, index=ix).fillna(0.0)
    out = pd.DataFrame({"actual": pv, "yesterday": pv.shift(24)})[start:]
    tr, te = ix < start, ix >= start
    out["model"] = np.where(env[te] > 0, _gbm().fit(x[tr], pv[tr]).predict(x[te]), 0).clip(0, 1)
    sun = env[te] > 0.02
    err = {n: round(100 * float((out[n] - out.actual)[sun].abs().mean()), 1) for n in ("yesterday", "model")}
    return {"daylight_mae_pct_of_rating": err, "capacity_factor_pct": round(100 * float(pv.mean()), 1)}, out


def simulate_peaks(d: pd.DataFrame, weather: pd.DataFrame) -> dict:
    """What would the yearly peak be under other weather? Follows the IESO idea of replaying past weather years with day shifts."""
    c = criteria()["forecast"]
    x = features(d)
    f = _gbm().fit(x[SHAPE_X], d.load)
    base = pd.date_range("2025-10-01", "2026-09-30 23:00", freq="h")  # calendar of the newest study year
    fit = pd.Series(f.predict(x[SHAPE_X]), index=x.index)
    peaks = {}
    for y in range(c["weather_years"][0], c["weather_years"][1]):
        w = weather[f"{y}-09-15":f"{y + 1}-10-15"]
        for k in range(-c["shift_days"], c["shift_days"] + 1):
            src = pd.DatetimeIndex([t.replace(year=y + (t.year - 2025)) if not (t.month == 2 and t.day == 29) else t.replace(year=y, day=28) for t in base]) + pd.Timedelta(days=k)
            q = pd.DataFrame({"temp": w.temp.reindex(src).to_numpy(), "ghi": w.ghi.reindex(src).to_numpy()}, index=base)
            peaks[(y, k)] = float(f.predict(features(q)[SHAPE_X]).max())
    p = pd.Series(peaks)
    by_year = p.groupby(level=0).median()
    fy = d.load.groupby((d.index + pd.DateOffset(months=3)).year)
    return {"runs": len(p), "p50": float(p.quantile(0.5)), "p90": float(p.quantile(0.9)), "low": float(p.min()), "high": float(p.max()),
            "p90_over_p50": round(float(p.quantile(0.9) / p.quantile(0.5)), 3), "by_weather_year": {f"{k}-{str(k + 1)[2:]}": round(float(v), 1) for k, v in by_year.items()},
            "actual_peaks": {int(k): round(float(v), 1) for k, v in fy.max().items()},
            "model_peaks": {int(k): round(float(v), 1) for k, v in fit.groupby((fit.index + pd.DateOffset(months=3)).year).max().items()}}
