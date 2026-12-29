import numpy as np
import pandas as pd
import pytest

from ml.features import distance_km, past_average
from ml.train import late_scores, widen_by


def test_distance():
    # Sao Paulo to Rio de Janeiro is about 360 km
    assert distance_km(-23.55, -46.63, -22.91, -43.17) == pytest.approx(360, abs=5)
    assert distance_km(1.0, 1.0, 1.0, 1.0) == 0


@pytest.mark.parametrize("keys,days", [(["seller"], None), (["seller"], 10), ([], 10), (["seller", "state"], None)])
def test_past_average_never_sees_the_future(keys, days):
    rng = np.random.default_rng(3)
    start = pd.Timestamp("2018-01-01")
    orders = pd.DataFrame({"purchased": start + pd.to_timedelta(rng.integers(0, 60, 150), "D"),
                           "took": rng.integers(1, 30, 150).astype(float),
                           "seller": rng.choice(["a", "b", "c"], 150), "state": rng.choice(["x", "y"], 150)})
    orders["done"] = orders["purchased"] + pd.to_timedelta(orders["took"], "D")
    orders.loc[::10, "done"] = pd.NaT
    count, average = past_average(orders, "done", "took", keys, days)
    for i, order in orders.iterrows():  # the slow but obvious way
        known = orders[orders["done"] < order["purchased"]]
        if days:
            known = known[known["done"] >= order["purchased"] - pd.Timedelta(days=days)]
        for key in keys:
            known = known[known[key] == order[key]]
        assert count[i] == len(known)
        assert average[i] == pytest.approx(known["took"].mean(), nan_ok=True)


def test_widen_by_reaches_80_percent():
    actual = pd.Series(np.arange(1.0, 101.0))
    low, high = pd.Series(40.0, actual.index), pd.Series(60.0, actual.index)
    extra = widen_by(low, high, actual)
    assert actual.between(low - extra, high + extra).mean() == pytest.approx(0.8, abs=0.03)


def test_late_scores():
    late = [True] + [False] * 19
    assert late_scores(late, [9] + [1] * 19)["late_orders_found_in_riskiest_10_percent"] == 100
    assert late_scores(late, [0] + [1] * 19)["roc_auc"] == 0
