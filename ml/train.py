# Stage 2: trains the models and measures them on the newest orders.
# Run with: python -m ml.train
#
# Settings were chosen on the validation months (May-June 2018).
# The test months (July-August 2018) are only used for the final scores.
import json

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .baseline import baselines, scores
from .data import load_deliveries, split
from .features import FEATURES, add_features
from .load_data import DB_FILE, ROOT

MODELS = ROOT / "models"
SETTINGS = {"learning_rate": 0.05, "num_leaves": 63, "min_data_in_leaf": 100,
            "feature_fraction": 0.8, "bagging_fraction": 0.8, "bagging_freq": 1,
            "seed": 1, "deterministic": True, "force_row_wise": True, "verbose": -1}
LOW, HIGH = 0.1, 0.9  # the range should hold about 80% of orders


def fit(train, val, target, **settings):
    """Trains until the validation score stops improving."""
    return lgb.train({**SETTINGS, **settings}, lgb.Dataset(train[FEATURES], target(train)), 800,
                     valid_sets=[lgb.Dataset(val[FEATURES], target(val))],
                     callbacks=[lgb.early_stopping(50, verbose=False)])


def log_days(orders):
    # a few orders took over 100 days, and the log stops them from taking over
    return np.log1p(orders["actual_days"])


def widen_by(low, high, actual):
    """How much to widen the ranges so that 80% of validation orders fall inside
    (conformal calibration). The answer is negative if the ranges are too wide."""
    miss = np.maximum(low - actual, actual - high)
    level = min(1.0, np.ceil((len(miss) + 1) * (HIGH - LOW)) / len(miss))
    return float(np.quantile(miss, level, method="higher"))


def improvement_range(purchased, model_error, baseline_error, rounds=1000):
    """95% range for the improvement. Whole days are resampled, because orders
    from the same day are affected by the same problems."""
    daily = pd.DataFrame({"day": purchased.dt.date, "model": model_error.abs(),
                          "baseline": baseline_error.abs()}).groupby("day").sum().to_numpy()
    rng = np.random.default_rng(1)
    picks = daily[rng.integers(0, len(daily), (rounds, len(daily)))].sum(axis=1)
    return [round(float(v), 1) for v in np.percentile((1 - picks[:, 0] / picks[:, 1]) * 100, [2.5, 97.5])]


def late_scores(late, risk):
    top = np.argsort(-np.asarray(risk), kind="stable")[:len(late) // 10]
    late = np.asarray(late)
    return {"average_precision": round(float(average_precision_score(late, risk)), 3),
            "roc_auc": round(float(roc_auc_score(late, risk)), 3),
            "late_orders_found_in_riskiest_10_percent": round(float(late[top].sum() / late.sum() * 100), 1)}


def main(db_file=DB_FILE):
    train, val, test = split(add_features(load_deliveries(db_file), db_file))

    linear = make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), LinearRegression())
    linear.fit(train[FEATURES], log_days(train))
    models = {
        "days": fit(train, val, log_days, objective="l1"),
        "low": fit(train, val, log_days, objective="quantile", alpha=LOW),
        "high": fit(train, val, log_days, objective="quantile", alpha=HIGH),
        "late": fit(train, val, lambda orders: orders["late"].astype(int), objective="binary"),
    }

    def days(name, orders):
        return pd.Series(np.expm1(models[name].predict(orders[FEATURES])), orders.index)

    extra = widen_by(days("low", val), days("high", val), val["actual_days"])
    results = {"trees": {name: model.num_trees() for name, model in models.items()}}
    for name, part in (("validation", val), ("test", test)):
        simple = baselines(train, part)
        predicted = days("days", part)
        low, high = (days("low", part) - extra).clip(lower=0), days("high", part) + extra
        route, model = scores(part["actual_days"], simple["route_median"]), scores(part["actual_days"], predicted)
        results[name] = {
            "orders": len(part),
            "route_baseline": route,
            "linear_regression": scores(part["actual_days"], pd.Series(
                np.expm1(linear.predict(part[FEATURES])), part.index)),
            "lightgbm": model,
            "error_cut_percent": round((1 - model["mae_days"] / route["mae_days"]) * 100, 1),
            "error_cut_95_percent_range": improvement_range(
                part["purchased"], predicted - part["actual_days"], simple["route_median"] - part["actual_days"]),
            "range_holds_percent": round(float(part["actual_days"].between(low, high).mean() * 100), 1),
            "range_width_days": round(float((high - low).median()), 1),
            "late_percent": round(float(part["late"].mean() * 100), 1),
            "late_rule": late_scores(part["late"], simple["route_median"] - part["promised_days"]),
            "late_model": late_scores(part["late"], models["late"].predict(part[FEATURES])),
        }
    # average size of each feature's SHAP value: how much it moves a typical prediction
    shap = np.abs(models["days"].predict(test[FEATURES], pred_contrib=True)[:, :-1]).mean(axis=0)
    results["top_features"] = [FEATURES[i] for i in np.argsort(-shap)[:8]]

    MODELS.mkdir(exist_ok=True)
    for name, model in models.items():
        (MODELS / f"{name}.txt").write_text(model.model_to_string(), encoding="utf-8")
    (MODELS / "settings.json").write_text(json.dumps({"features": FEATURES, "widen_by": extra}, indent=2),
                                          encoding="utf-8")
    text = json.dumps(results, indent=2)
    (ROOT / "results" / "model.json").write_text(text, encoding="utf-8")
    print(text)
    print("Models saved. Now run: python -m ml.score")


if __name__ == "__main__":
    main()
