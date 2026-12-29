# Stage 3: saves the test orders and their predictions so that the assistant can use them.
# Run with: python -m ml.score (after python -m ml.train)
#
# Only July-August 2018 is saved. The model learned from the older orders,
# so its predictions for those would look better than they really are.
import json
import os
import sqlite3

import lightgbm as lgb
import numpy as np

from .baseline import baselines
from .data import load_deliveries, split
from .features import FEATURES, add_features
from .load_data import DB_FILE, ROOT
from .train import MODELS

PREDICTIONS = ROOT / "data" / "predictions.db"


def score(train, orders, models=MODELS):
    settings = json.loads((models / "settings.json").read_text(encoding="utf-8"))

    def days(name):
        model = lgb.Booster(model_str=(models / f"{name}.txt").read_text(encoding="utf-8"))
        return np.expm1(model.predict(orders[settings["features"]]))

    out = orders[["order_id", "customer_state", "seller_state", "actual_days", *FEATURES]].copy()
    out["purchased"] = orders["purchased"].dt.strftime("%Y-%m-%d")
    out["late"] = orders["late"].astype(int)
    out["predicted_days"] = days("days")
    out["low_days"] = np.maximum(days("low") - settings["widen_by"], 0)
    out["high_days"] = days("high") + settings["widen_by"]
    # The simple rule found more late orders than the ML model did, so the rule is used here.
    # Few spare days between the usual time for the route and the promise means high risk.
    out["route_days"] = baselines(train, orders)["route_median"]
    out["spare_days"] = orders["promised_days"] - out["route_days"]
    return out


def save(table, path):
    temp = path.with_suffix(".tmp")
    for old in (temp, temp.with_name(temp.name + "-journal")):
        old.unlink(missing_ok=True)
    connection = sqlite3.connect(temp)
    try:
        table.to_sql("predictions", connection, index=False)
        connection.execute("CREATE UNIQUE INDEX idx_order ON predictions(order_id)")
        connection.commit()
    finally:
        connection.close()
    os.replace(temp, path)


def main(db_file=DB_FILE, output=PREDICTIONS):
    train, _, test = split(add_features(load_deliveries(db_file), db_file))
    table = score(train, test)
    save(table, output)
    print(f"Saved {len(table):,} predictions to {output}")


if __name__ == "__main__":
    main()
