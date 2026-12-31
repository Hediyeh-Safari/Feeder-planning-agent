"""Real hourly load and weather, fetched from the official sources and kept in data/cache (not in the repository).

Load: IESO, hourly consumption by forward sortation area (postal area), residential and small business under 50 kW.
Weather: NASA POWER, air temperature (MERRA-2) and solar irradiance (CERES SYN1deg).
All times are Eastern Standard Time, hour beginning, with no daylight saving shift.
"""
from __future__ import annotations

import csv
import io
import json
import re
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

from ..config import ROOT, criteria

CACHE = ROOT / "data/cache"
IESO = "https://reports-public.ieso.ca/public/HourlyConsumptionByFSA/"
POWER = "https://nasa-power.s3.us-west-2.amazonaws.com/"


def _get(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=180) as r:
        return r.read()


def _month(name: str, fsa: str) -> dict[tuple[str, int], float]:
    z = zipfile.ZipFile(io.BytesIO(_get(IESO + name)))
    out: dict[tuple[str, int], float] = {}
    with z.open(next(n for n in z.namelist() if n.endswith(".csv"))) as fh:
        for r in csv.reader(io.TextIOWrapper(fh)):
            if r and r[0] == fsa:
                k = (r[1], int(r[2]))
                out[k] = out.get(k, 0.0) + float(r[5])
    return out


def fetch_load() -> pd.Series:
    c = criteria()["forecast"]
    p = CACHE / f"load_{c['fsa']}.csv"
    if not p.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        names = sorted(set(re.findall(r"PUB_HourlyConsumptionByFSA_(\d{6})_v\d+\.zip", _get(IESO).decode())))
        listing = _get(IESO).decode()
        names = [max(re.findall(rf"PUB_HourlyConsumptionByFSA_{m}_v\d+\.zip", listing)) for m in names if c["first_month"] <= m <= c["last_month"]]
        with ThreadPoolExecutor(4) as pool:
            rows = {k: v for d in pool.map(lambda n: _month(n, c["fsa"]), names) for k, v in d.items()}
        s = pd.Series({pd.Timestamp(d) + pd.Timedelta(hours=h - 1): v for (d, h), v in rows.items()}).sort_index()  # published as hour ending
        s.to_csv(p, header=False)
    s = pd.read_csv(p, index_col=0, header=None, parse_dates=True).iloc[:, 0]
    return s.rename("load")


def _power(product: str, var: str, lat: float, lon: float) -> pd.Series:
    import numcodecs

    base = f"{POWER}{product}/temporal/power_{product}_hourly_temporal_utc.zarr/"
    meta = json.loads(_get(base + ".zmetadata"))["metadata"]
    z = meta[f"{var}/.zarray"]
    codec = numcodecs.get_codec(z["compressor"])

    def axis(n):
        a = meta[f"{n}/.zarray"]
        raw = _get(f"{base}{n}/0")
        return np.frombuffer(numcodecs.get_codec(a["compressor"]).decode(raw) if a["compressor"] else raw, a["dtype"])

    i, j = (int(abs(axis(n) - x).argmin()) for n, x in (("lat", lat), ("lon", lon)))
    ct, ci, cj = z["chunks"]
    start = pd.Timestamp(re.search(r"since (.*)", meta["time/.zattrs"]["units"])[1])
    parts = []
    for k in range(int((pd.Timestamp("2011-12-30") - start) / pd.Timedelta(hours=1)) // ct, (z["shape"][0] - 1) // ct + 1):
        try:
            raw = codec.decode(_get(f"{base}{var}/{k}.{i // ci}.{j // cj}"))
        except urllib.error.HTTPError:  # chunk for a future period, not written yet
            continue
        for f in reversed(z["filters"] or []):
            raw = numcodecs.get_codec(f).decode(raw)
        parts.append(pd.Series(np.frombuffer(raw, "<f4").reshape(ct, ci, cj)[:, i % ci, j % cj].astype(float), index=start + pd.to_timedelta(np.arange(k * ct, (k + 1) * ct), "h")))
    return pd.concat(parts).dropna()


def fetch_weather() -> pd.DataFrame:
    p = CACHE / "weather.csv"
    if not p.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        c = criteria()["forecast"]
        t = _power("merra2", "T2M", *c["temperature_cell"])
        g = _power("syn1deg", "ALLSKY_SFC_SW_DWN", *c["solar_cell"])
        w = pd.DataFrame({"temp": t, "ghi": g}).dropna()
        w.index = w.index - pd.Timedelta(hours=5)
        w["2012":].to_csv(p)
    return pd.read_csv(p, index_col=0, parse_dates=True)


def load_data() -> pd.DataFrame:
    """Hourly load (percent of its own highest hour), temperature and irradiance."""
    s = fetch_load()
    d = fetch_weather().join(s, how="inner")
    if len(d) != len(s) or d.isna().any().any():
        raise ValueError("load and weather do not cover the same hours")
    return d
