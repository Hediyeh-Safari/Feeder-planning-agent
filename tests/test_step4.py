"""Step 4: forecast and yearly study. Made-up weather and load, so no download is needed."""
import json
import re

import numpy as np
import pandas as pd
import pytest

from fpa.config import ROOT
from fpa.engine import Feeder
from fpa.studies.loadflow import run_loadflow
from fpa.studies.yearly import add_rooftop, run_hours

pytest.importorskip("sklearn")
pytest.importorskip("pvlib")
pytest.importorskip("holidays")
from fpa.forecast.model import LOAD_X, features, pv_output  # noqa: E402
from fpa.studies.forecast import minimum_load, warnings_table  # noqa: E402


@pytest.fixture(scope="module")
def made_up():
    ix = pd.date_range("2025-06-01", "2025-06-30 23:00", freq="h")
    h = ix.hour.to_numpy()
    return pd.DataFrame({"temp": 20 + 5 * np.sin((h - 9) / 24 * 2 * np.pi), "ghi": np.clip(900 * np.sin((h - 4.5) / 15 * np.pi), 0, None) * ((h > 4) & (h < 20)),
                         "load": 100 + 30 * np.sin((h - 10) / 24 * 2 * np.pi) + np.arange(len(ix)) * 0.01}, index=ix)


def test_pv_is_zero_at_night_and_never_above_rating(made_up):
    pv = pv_output(made_up)
    assert pv[made_up.ghi == 0].max() == 0
    assert 0.5 < pv.max() <= 1
    assert 10 <= pv["2025-06-15"].idxmax().hour <= 13  # solar noon at Toronto is about 12:20 EST


def test_day_ahead_features_use_no_load_from_the_forecast_day(made_up):
    changed = made_up.copy()
    changed.loc["2025-06-20", "load"] *= 3
    a, b = features(made_up)[LOAD_X], features(changed)[LOAD_X]
    pd.testing.assert_frame_equal(a.loc["2025-06-20"], b.loc["2025-06-20"])
    assert not a.loc["2025-06-21"].equals(b.loc["2025-06-21"])


def test_minimum_load_and_warnings():
    ix = pd.date_range("2025-06-01", periods=4, freq="h")
    r = minimum_load(pd.Series([0.2, 0.5, 0.4, 1.0], ix), pd.Series([0, 0.5, 0.8, 0.1], ix))
    assert (r["any_hour"], r["pv_above_half"], r["pv_size_no_reverse"]) == (0.2, 0.4, 0.5)
    assert warnings_table(np.array([1, 1, 0, 0]), np.array([1, 0, 1, 0])) == {"overload_hours": 2, "warned_in_advance": 1, "missed": 1, "false_alarms": 1}


@pytest.mark.parametrize("net", ["ieee13", "ieee123"])
def test_hourly_run_matches_single_load_flow_and_balances_pv(net):
    r = run_hours(net, [1.0], [0.0], 0)
    lf = run_loadflow(net)["results"]
    assert r["source_kw"][0] == pytest.approx(lf["source_kw"], abs=0.5)
    assert r["loading_pct"][0] == pytest.approx(lf["max_line_loading_pct"], abs=0.1)
    load = sum(Feeder(net).base_kw.values()) * 0.4
    sun = run_hours(net, [0.4], [1.0], 3000)
    assert sun["source_kw"][0] < 0
    assert sun["source_kw"][0] - sun["loss_kw"][0] + 3000 == pytest.approx(load, rel=0.02)  # voltage-dependent loads explain the rest


def test_rooftop_shares_add_up():
    assert sum(s for _, s in add_rooftop(Feeder("ieee123"))) == pytest.approx(1)


def test_page_and_report_agree():
    page = (ROOT / "docs/forecast.html").read_text()
    o = json.loads(re.search(r"const D=(\{.*?\}),O=D\.o;", page, re.S)[1].replace("<\\/", "</"))["o"]
    md = (ROOT / "reports/forecast.md").read_text()
    assert f"| Model | {o['load_forecast']['scores']['model']['mape_pct']:.1f}% |" in md
    assert o["load_forecast"]["scores"]["model"]["mape_pct"] < o["load_forecast"]["scores"]["same hour yesterday"]["mape_pct"]
    for n in ("ieee13", "ieee123"):
        f = o["feeder"][n]
        assert f"{f['pv_kw_never_reverse']:,} kW on" in md
        assert f["pv"][0]["hours_reverse"] == 0 and [r["hours_reverse"] for r in f["pv"]] == sorted(r["hours_reverse"] for r in f["pv"])
        assert f["pv"][0]["max_loading_pct"] == run_loadflow(n)["results"]["max_line_loading_pct"]
