import pandas as pd
import pytest

from ml import load_data
from ml.baseline import baselines, scores
from ml.data import load_deliveries, split


@pytest.fixture
def database(tmp_path):
    def order(n, bought, arrived, promised, status="delivered"):
        return {"order_id": f"o{n}", "customer_id": f"c{n}", "order_status": status,
                "order_purchase_timestamp": bought, "order_delivered_customer_date": arrived,
                "order_estimated_delivery_date": promised}
    orders = pd.DataFrame([
        order(1, "2018-01-01 12:00:00", "2018-01-11 12:00:00", "2018-01-11 00:00:00"),
        order(2, "2018-05-01 00:00:00", "2018-05-05 00:00:00", "2018-05-04 00:00:00"),
        order(3, "2018-07-01 00:00:00", "2018-07-03 00:00:00", "2018-07-20 00:00:00"),
        order(4, "2018-07-02 00:00:00", None, "2018-07-20 00:00:00", "canceled"),
        order(5, "2016-10-01 00:00:00", "2016-10-09 00:00:00", "2016-10-20 00:00:00")])
    tables = load_data.clean({
        "orders": orders,
        "customers": pd.DataFrame({"customer_id": [f"c{n}" for n in range(1, 6)], "customer_state": "RJ"}),
        "order_items": pd.DataFrame({"order_id": ["o1", "o1", "o2"], "order_item_id": [2, 1, 1],
                                     "product_id": "p1", "seller_id": ["s2", "s1", "s1"]}),
        "sellers": pd.DataFrame({"seller_id": ["s1", "s2"], "seller_state": ["SP", "MG"]}),
        "products": pd.DataFrame({"product_id": ["p1", "p2", "p3"],
                                  "product_category_name": ["brinquedos", "novo", None],
                                  "product_name_lenght": 1, "product_description_lenght": 1}),
        "categories": pd.DataFrame({"product_category_name": ["brinquedos"],
                                    "product_category_name_english": ["toys"]}),
        "geolocation": pd.DataFrame({"geolocation_zip_code_prefix": [1, 1, 2],
                                     "geolocation_lat": [-23.0, 45.0, 45.0],
                                     "geolocation_lng": [-46.0, 9.0, 9.0]})})
    assert list(tables["products"]["category"]) == ["toys", "novo", "unknown"]
    assert tables["zip_locations"].values.tolist() == [[1, -23.0, -46.0]]
    load_data.save(tables, tmp_path / "olist.db")
    return tmp_path / "olist.db"


def test_deliveries_and_time_split(database):
    orders = load_deliveries(database)
    assert list(orders["order_id"]) == ["o1", "o2", "o3"]  # no cancelled or 2016 orders
    assert list(orders["actual_days"]) == [10, 4, 2]
    assert list(orders["late"]) == [False, True, False]  # arriving on the promised day is on time
    assert orders["seller_state"][0] == "SP"  # seller of the first item, and no repeated orders
    assert [list(part["order_id"]) for part in split(orders)] == [["o1"], ["o2"], ["o3"]]


def test_baselines_only_learn_from_training_orders():
    train = pd.DataFrame({"actual_days": [10.0] * 30 + [4.0] * 31, "promised_days": 20.0,
                          "seller_state": "SP", "customer_state": ["RJ"] * 30 + ["SP"] * 31})
    new = pd.DataFrame({"actual_days": [99.0, 99.0], "promised_days": [20.0, 30.0],
                        "seller_state": ["SP", "XX"], "customer_state": ["RJ", "RJ"]}, index=[7, 9])
    result = baselines(train, new)
    assert list(result["overall_median"]) == [4, 4]
    assert list(result["olist_promise_without_padding"]) == [4, 14]
    assert list(result["route_median"]) == [10, 4]  # an unknown route uses the overall median


def test_scores():
    result = scores(pd.Series([10.0, 10.0]), pd.Series([12.0, 6.0]))
    assert result == {"mae_days": 3.0, "average_error_days": -1.0, "within_3_days_percent": 50.0}
