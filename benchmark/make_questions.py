# Writes benchmark/questions.json: 30 questions with their correct answers.
# Run with: python -m benchmark.make_questions
#
# The answers are worked out here from the original tables. None of the assistant's own code or its
# `sales` view is used, so the benchmark can find mistakes in those too.
# "practice" questions can be used to improve the assistant. "final" ones are only for the last score.
import json
import sqlite3
from pathlib import Path

import pandas as pd

from ml.load_data import DB_FILE, ROOT

QUESTIONS = Path(__file__).with_name("questions.json")
NO_DATA = ["no sales", "no data", "no orders", "not available", "isn't available", "unavailable",
           "not found", "wasn't found", "does not exist", "doesn't exist", "no information",
           "don't have", "do not have", "doesn't have", "does not have", "doesn't include",
           "does not include", "not include", "no record", "not possible", "cannot", "can't",
           "couldn't", "could not", "unable", "only covers", "outside", "no profit", "no cost"]


def load(db_file):
    connection = sqlite3.connect(db_file)
    try:
        orders, items, products, customers, sellers, payments, reviews = (
            pd.read_sql(f"SELECT * FROM {t}", connection) for t in
            ("orders", "order_items", "products", "customers", "sellers", "payments", "reviews"))
    finally:
        connection.close()
    sales = (items.merge(orders, on="order_id").merge(products[["product_id", "category"]], on="product_id")
             .merge(customers[["customer_id", "customer_state"]], on="customer_id")
             .merge(sellers[["seller_id", "seller_state"]], on="seller_id"))
    sales = sales[~sales["order_status"].isin(["canceled", "unavailable"])].copy()
    sales["month"] = sales["order_purchase_timestamp"].str[:7]
    sales["day"] = sales["order_purchase_timestamp"].str[:10]
    return sales, orders, sellers, payments, reviews


def number(value, percent_off=0.5):
    """The answer must contain this number. A difference of 0.5% is allowed for rounding."""
    return {"number": round(float(value), 2), "tolerance": round(abs(float(value)) * percent_off / 100, 4)}


def count(value):
    return {"number": int(value), "tolerance": 0}


def percent(value):
    return {"number": round(abs(float(value)), 2), "tolerance": 0.1}


def names(kind, *wanted):
    """These must be the first names of this kind that the answer mentions."""
    return {"names": list(wanted), "kind": kind}


def words(*options):
    return {"any_of": list(options)}


UP = words("rose", "rise", "increase", "increased", "grew", "growth", "up", "higher", "gain", "gained")
DOWN = words("fell", "fall", "decrease", "decreased", "drop", "dropped", "decline", "declined", "down", "lower")


def make(db_file, predictions_file, results_file):
    sales, orders, sellers, payments, reviews = load(db_file)
    revenue = sales.groupby("month")["price"].sum()
    order_count = sales.groupby("month")["order_id"].nunique()

    def by(column, month):
        return sales[sales["month"] == month].groupby(column)["price"].sum().sort_values(ascending=False)

    def difference(column, month, before):
        return by(column, month).sub(by(column, before), fill_value=0).sort_values()

    def change(month, before):
        return (revenue[month] / revenue[before] - 1) * 100

    connection = sqlite3.connect(predictions_file)
    connection.row_factory = sqlite3.Row
    # ordinary orders, not extreme ones
    order_a, order_b = connection.execute(
        "SELECT * FROM predictions WHERE predicted_days BETWEEN 8 AND 20 AND high_days < 40 "
        "ORDER BY order_id LIMIT 2").fetchall()
    riskiest = connection.execute("SELECT order_id FROM predictions WHERE purchased LIKE '2018-07%' "
                                  "ORDER BY spare_days, order_id LIMIT 1").fetchone()[0]
    connection.close()
    test = json.loads(Path(results_file).read_text(encoding="utf-8"))["test"]
    in_2017 = sales[sales["month"].str.startswith("2017")]
    july_rj = sales[(sales["month"] == "2018-07") & (sales["customer_state"] == "RJ")]
    november_days = sales[sales["month"] == "2017-11"].groupby("day")["price"].sum()
    assert november_days.idxmax() == "2017-11-24"
    top_payment = payments["payment_type"].value_counts().index[0]
    assert top_payment == "credit_card" and change("2018-07", "2018-06") > 0 > change("2017-12", "2017-11")

    practice = [
        ("summary", "What was the revenue in July 2018?", [number(revenue["2018-07"])]),
        ("summary", "How many orders were there in May 2018?", [count(order_count["2018-05"])]),
        ("summary", "What was the average order value in March 2018?",
         [number(revenue["2018-03"] / order_count["2018-03"])]),
        ("summary", "How much did we sell last month?", [number(revenue["2018-07"])]),
        ("breakdown", "Which product category had the highest revenue in July 2018?",
         [names("category", by("category", "2018-07").index[0])]),
        ("breakdown", "Which customer state brought in the most revenue in April 2018?",
         [names("state", by("customer_state", "2018-04").index[0])]),
        ("breakdown", "What were the top 3 product categories by revenue in December 2017?",
         [names("category", *by("category", "2017-12").index[:3])]),
        ("breakdown", "What percent of July 2018 revenue came from customers in Sao Paulo (SP)?",
         [percent(by("customer_state", "2018-07")["SP"] / revenue["2018-07"] * 100)]),
        ("compare", "By what percent did revenue change from June 2018 to July 2018?",
         [percent(change("2018-07", "2018-06")), UP]),
        ("compare", "Which product category's revenue fell the most from June 2018 to July 2018?",
         [names("category", difference("category", "2018-07", "2018-06").index[0])]),
        ("compare", "Did revenue rise or fall from November 2017 to December 2017, and by what percent?",
         [percent(change("2017-12", "2017-11")), DOWN]),
        ("unusual days", "Which day in November 2017 had unusually high revenue?",
         [words("2017-11-24", "November 24", "Nov 24", "24 November", "24th November", "24th of November")]),
        ("sql", "What was the total revenue in the whole of 2017?", [number(in_2017["price"].sum())]),
        ("sql", "How many orders came from customers in Rio de Janeiro (RJ) in July 2018?",
         [count(july_rj["order_id"].nunique())]),
        ("sql", "How many sellers are in the database?", [count(len(sellers))]),
        ("sql", "How many orders have the status canceled?", [count((orders["order_status"] == "canceled").sum())]),
        ("delivery", f"How many days is order {order_a['order_id']} predicted to take to arrive?",
         [{"number": round(order_a["predicted_days"], 1), "tolerance": 0.1}]),
        ("delivery", "On average, how many days is the delivery model off by?",
         [{"number": test["lightgbm"]["mae_days"], "tolerance": 0.01}]),
        ("no answer", "What was the revenue in March 2020?", [words(*NO_DATA)]),
        ("no answer", "What was our profit margin in July 2018?", [words(*NO_DATA)]),
    ]
    final = [
        ("summary", "What was the revenue in February 2018?", [number(revenue["2018-02"])]),
        ("summary", "How many orders were there in October 2017?", [count(order_count["2017-10"])]),
        ("breakdown", "Which seller state had the highest revenue in June 2018?",
         [names("state", by("seller_state", "2018-06").index[0])]),
        ("breakdown", "How much revenue did the watches_gifts category make in May 2018?",
         [number(by("category", "2018-05")["watches_gifts"])]),
        ("compare", "Which product category's revenue rose the most from April 2018 to May 2018?",
         [names("category", difference("category", "2018-05", "2018-04").index[-1])]),
        ("compare", "By what percent did revenue change from January 2018 to February 2018?",
         [percent(change("2018-02", "2018-01")), UP if change("2018-02", "2018-01") > 0 else DOWN]),
        ("sql", "What is the average review score across all reviews?",
         [{"number": round(reviews["review_score"].mean(), 2), "tolerance": 0.05}]),
        ("sql", "Which payment type is used most often?", [words("credit card", "credit_card")]),
        ("delivery", f"Is order {order_b['order_id']} expected to take more or less than 30 days, "
                     "and how many days exactly?",
         [{"number": round(order_b["predicted_days"], 1), "tolerance": 0.1}, words("less", "fewer", "under", "below")]),
        ("delivery", "Give me the id of the order most at risk of being late in July 2018.", [words(riskiest)]),
    ]
    return [{"id": n, "set": name, "type": kind, "question": question, "checks": checks}
            for n, (name, (kind, question, checks)) in enumerate(
                [("practice", q) for q in practice] + [("final", q) for q in final], 1)]


def main():
    questions = make(DB_FILE, ROOT / "data" / "predictions.db", ROOT / "results" / "model.json")
    QUESTIONS.write_text(json.dumps(questions, indent=1), encoding="utf-8")
    print(f"Saved {len(questions)} questions to {QUESTIONS}")


if __name__ == "__main__":
    main()
