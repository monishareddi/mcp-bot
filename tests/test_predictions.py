import json

import lightgbm as lgb
import numpy as np
import pandas as pd
import pytest

from assistant import config
from assistant.servers import predictions
from ml import score
from ml.features import FEATURES


@pytest.fixture
def ready(tmp_path, monkeypatch):
    rng = np.random.default_rng(5)
    n = 400
    orders = pd.DataFrame({f: rng.uniform(0, 10, n) for f in FEATURES})
    orders["actual_days"] = 2 + 3 * orders["distance_km"]
    orders["promised_days"] = rng.uniform(1, 60, n)
    orders = orders.assign(order_id=[f"{i:032x}" for i in range(n)], seller_state="SP",
                           customer_state="RJ", late=orders["actual_days"] > orders["promised_days"],
                           purchased=pd.Timestamp("2018-07-20") + pd.to_timedelta(np.arange(n) % 30, "D"))
    orders.loc[0, "seller_past_days"] = np.nan
    models = tmp_path / "models"
    models.mkdir()
    for name in ("days", "low", "high"):
        model = lgb.train({"verbose": -1, "objective": "l1"},
                          lgb.Dataset(orders[FEATURES], np.log1p(orders["actual_days"])), 60)
        (models / f"{name}.txt").write_text(model.model_to_string(), encoding="utf-8")
    (models / "settings.json").write_text(json.dumps({"features": FEATURES, "widen_by": 1.0}))
    table = score.score(orders, orders, models)
    score.save(table, tmp_path / "predictions.db")
    monkeypatch.setattr(config, "DATA", tmp_path)
    monkeypatch.setattr(config, "ROOT", tmp_path)
    predictions.load_model.cache_clear()
    yield table
    predictions.load_model.cache_clear()


def test_predict(ready):
    result = predictions.predict_delivery(" " + ready["order_id"][3].upper())
    assert result["predicted_days"] == pytest.approx(ready["actual_days"][3], abs=3)
    low, high = result["likely_range_days"]
    assert low < result["predicted_days"] < high
    with pytest.raises(Exception, match="Order not found"):
        predictions.predict_delivery("' OR 1=1 --")


def test_explanation_finds_the_real_reason_and_adds_up(ready):
    order = ready.iloc[ready["distance_km"].argmax()]
    result = predictions.explain_prediction(order["order_id"])
    assert result["reasons"][0]["what"] == "distance in km" and "longer" in result["reasons"][0]["effect"]
    model, features = predictions.load_model()
    effects = model.predict([order[features].astype(float).tolist()], pred_contrib=True)[0]
    assert np.expm1(effects.sum()) == pytest.approx(order["predicted_days"])
    predictions.explain_prediction(ready["order_id"][0])  # has a missing value


def test_risky_orders(ready):
    result = predictions.find_risky_orders(5)["orders"]
    assert [o["order_id"] for o in result] == list(ready.nsmallest(5, "spare_days")["order_id"])
    august = predictions.find_risky_orders(500, "2018-08")["orders"]
    assert len(august) == 50 and all(o["purchased"].startswith("2018-08") for o in august)
    with pytest.raises(Exception, match="month must be"):
        predictions.find_risky_orders(5, "%")


def test_missing_predictions_give_a_clear_message(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    with pytest.raises(Exception, match="ml.score"):
        predictions.find_risky_orders()


def test_every_feature_has_a_label_and_real_results_load():
    assert set(predictions.LABELS) == set(FEATURES)
    assert predictions.model_performance()["average_miss_days"]["lightgbm"] > 0
