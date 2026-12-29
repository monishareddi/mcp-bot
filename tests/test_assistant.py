import asyncio
import json
import os
import random
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pandas as pd
import pytest

from assistant import analysis, config, db, demo, engine, llm
from assistant.agent import UNFINISHED, Agent
from assistant.host import Host
from assistant.servers import analytics, reports, sheets, slack
from ml import load_data


def small_olist():
    """Two months of made-up orders with the same columns as the real data."""
    rng = random.Random(2)
    orders, items = [], []

    def add(day, product, price, status="delivered"):
        n = len(orders)
        orders.append((f"o{n}", f"c{n % 6}", status, f"{day} 10:00:00"))
        for line in range(1, 1 + rng.randint(1, 2)):
            items.append((f"o{n}", line, product, f"s{n % 2}", price, 9.5))
    for month, count in (("2018-06", 4), ("2018-07", 5)):
        for day in range(1, 31):
            for _ in range(count):
                add(f"{month}-{day:02}", rng.choice(["p0", "p1", "p2"]), rng.randint(20, 200) + 0.5)
    add("2018-07-15", "p0", 90000.0)
    add("2018-07-16", "p1", 77777.0, "canceled")
    return load_data.clean({
        "orders": pd.DataFrame(orders, columns=["order_id", "customer_id", "order_status",
                                                "order_purchase_timestamp"]),
        "order_items": pd.DataFrame(items, columns=["order_id", "order_item_id", "product_id",
                                                    "seller_id", "price", "freight_value"]),
        "customers": pd.DataFrame({"customer_id": [f"c{n}" for n in range(6)],
                                   "customer_state": ["SP", "RJ", "MG"] * 2}),
        "sellers": pd.DataFrame({"seller_id": ["s0", "s1"], "seller_state": ["SP", "PR"]}),
        "products": pd.DataFrame({"product_id": ["p0", "p1", "p2"],
                                  "product_category_name": ["brinquedos", "<b>", None],
                                  "product_name_lenght": 1, "product_description_lenght": 1}),
        "categories": pd.DataFrame({"product_category_name": ["brinquedos"],
                                    "product_category_name_english": ["toys"]}),
        "geolocation": pd.DataFrame({"geolocation_zip_code_prefix": [1], "geolocation_lat": [-23.0],
                                     "geolocation_lng": [-46.0]})})


@pytest.fixture(autouse=True)
def workspace(tmp_path, monkeypatch):
    for name in ("DATABASE_URL", "SLACK_BOT_TOKEN", "GOOGLE_SHEET_ID"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ASSISTANT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ASSISTANT_REPORTS_DIR", str(tmp_path / "reports"))
    monkeypatch.setattr(config, "DATA", tmp_path / "data")
    monkeypatch.setattr(config, "REPORTS", tmp_path / "reports")
    monkeypatch.setattr(config, "DB_FILE", tmp_path / "data" / "olist.db")
    monkeypatch.setattr(config, "LOG_FILE", tmp_path / "logs" / "tool_calls.jsonl")
    config.DATA.mkdir()
    load_data.save(small_olist(), config.DB_FILE)
    return tmp_path


def with_host(action):
    async def main():
        problem = None
        async with Host() as host:
            assert not host.failed
            try:
                return await action(host)
            except BaseException as error:
                problem = error
        raise problem
    return asyncio.run(main())


def test_cpp_and_python_engines_agree():
    if engine.BACKEND != "C++":
        pytest.skip("C++ engine is not compiled")
    rng = random.Random(1)
    values = [rng.uniform(-50, 900) for _ in range(501)] + [90000.0]
    keys = [rng.choice("abcd") for _ in values]
    assert engine.summarize(values) == pytest.approx(engine.py_summarize(values))
    assert dict(engine.group_sum(keys, values)) == pytest.approx(dict(engine.py_group_sum(keys, values)))
    assert engine.linear_fit(values) == pytest.approx(engine.py_linear_fit(values))
    fast, slow = engine.find_outliers(values, 3.5), engine.py_find_outliers(values, 3.5)
    assert [i for i, _ in fast] == [i for i, _ in slow] and 501 in [i for i, _ in fast]
    assert engine.linear_fit([1, 3, 5]) == {"slope": 2, "intercept": 1, "r2": 1}
    with pytest.raises(ValueError):
        engine.summarize([])


def test_periods():
    assert analysis.parse_period("Last month") == "2018-07"
    assert analysis.parse_period("2017-11") == "2017-11"
    assert (analysis.month_before("2018-01"), analysis.month_before("2018-03")) == ("2017-12", "2018-02")
    for bad in ("2018-13", "yesterday", ""):
        with pytest.raises(ValueError):
            analysis.parse_period(bad)
    with pytest.raises(ValueError, match="no sales in 2015|must be|no sales"):
        analysis.summary("2020-01")


def test_figures_match_plain_sql():
    count, total = db.query(
        "SELECT COUNT(DISTINCT i.order_id), SUM(i.price) FROM order_items i "
        "JOIN orders o ON o.order_id = i.order_id WHERE o.order_status <> 'canceled' "
        "AND o.order_purchase_timestamp LIKE '2018-07%'")[1][0]
    summary = analysis.summary("last_month")
    assert (summary["orders"], summary["revenue"]) == (count, round(total))
    assert summary["average_order"] == pytest.approx(total / count, abs=0.01)
    for dimension in analysis.DIMENSIONS:
        assert sum(r["revenue"] for r in analysis.compare("last_month", dimension)["rows"]) == \
            pytest.approx(total, abs=5)
        assert sum(r["share_percent"] for r in analysis.breakdown("last_month", dimension)["rows"]) == \
            pytest.approx(100, abs=0.3)
    # the huge order counts, and the cancelled one on the 16th doesn't
    assert [d["date"] for d in analysis.unusual_days("last_month")["unusual_days"]] == ["2018-07-15"]


def test_whole_year_and_orders_per_group():
    count, total = db.query("SELECT COUNT(DISTINCT order_id), SUM(revenue) FROM sales")[1][0]
    year = analysis.summary("2018")
    assert (year["orders"], year["revenue"]) == (count, round(total)) and "not a full year" in year["note"]
    assert (year["covers"], analysis.summary("2018-07")["covers"]) == ("the whole year", "one month")
    rows = analysis.breakdown("2018-07", "customer_state")["rows"]
    for row in rows:
        assert row["orders"] == db.query("SELECT COUNT(DISTINCT order_id) FROM sales WHERE month = '2018-07' "
                                         "AND customer_state = ?", (row["name"],))[1][0][0]
    with pytest.raises(ValueError):
        analysis.compare("2018", "category")
    with pytest.raises(Exception, match="month like"):
        reports.create_sales_report(["x"], "2018")


def test_incomplete_month_has_a_warning():
    connection = sqlite3.connect(config.DB_FILE)
    connection.execute("UPDATE orders SET order_purchase_timestamp = '2018-08-02' WHERE order_id = 'o1'")
    connection.commit()
    connection.close()
    assert "incomplete" in analysis.compare("2018-08", "category")["note"]
    assert "incomplete" in open(reports.create_sales_report(["x"], "2018-08")["report"], encoding="utf-8").read()
    assert "note" not in analysis.summary("2018-07")


def test_compare_months():
    result = analytics.compare_months("2018-06", "2018-07")
    assert result == analytics.compare_months("2018-07", "2018-06")  # the order doesn't matter
    before, after = (analysis.summary(m)["revenue"] for m in ("2018-06", "2018-07"))
    assert (result["earlier_revenue"], result["later_revenue"]) == (before, after)
    assert result["total_revenue"].startswith("rose by") and after > before
    with pytest.raises(Exception, match="two different"):
        analytics.compare_months("2018-06", "2018-06")
    names = [[r["name"] for r in result[k]] for k in ("fell_the_most_first", "rose_the_most_first")]
    assert not set(names[0]) & set(names[1]) and names[1][0] == "toys"


@pytest.mark.parametrize("sql", [
    "DELETE FROM orders", "DROP TABLE orders", "ATTACH DATABASE 'x.db' AS x",
    "PRAGMA query_only=0", "SELECT 1; DELETE FROM orders", "CREATE TABLE t (a)", ""])
def test_database_refuses_writes(sql):
    with pytest.raises(Exception):
        db.query(sql)
    assert db.query("SELECT COUNT(*) FROM orders")[1][0][0] > 0


def test_endless_query_is_stopped(monkeypatch):
    monkeypatch.setattr(db, "MAX_SECONDS", 0.3)
    with pytest.raises(Exception, match="interrupted"):
        db.query("WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM n) SELECT COUNT(*) FROM n")


@pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL"), reason="no PostgreSQL to test with")
def test_postgres(monkeypatch):
    local = analysis.compare("last_month", "category"), analysis.summary("last_month")
    monkeypatch.setenv("DATABASE_URL", os.environ["TEST_DATABASE_URL"])
    db.copy_to_postgres()
    assert (analysis.compare("last_month", "category"), analysis.summary("last_month")) == local
    for sql in ("DELETE FROM orders", "COMMIT; DELETE FROM orders", "SELECT 1; DROP TABLE orders"):
        with pytest.raises(Exception):
            db.query(sql)
    with pytest.raises(Exception):  # must not overwrite tables that exist
        db.copy_to_postgres()
    assert db.query("SELECT COUNT(*) FROM orders")[1][0][0] > 0


def test_missing_database_gives_a_clear_message(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DB_FILE", tmp_path / "nothing.db")
    with pytest.raises(FileNotFoundError, match="ml.load_data"):
        analysis.summary("last_month")


def test_report_is_escaped_and_shows_its_sql():
    path = reports.create_sales_report(["<script>alert(1)</script>"])["report"]
    page = open(path, encoding="utf-8").read()
    assert "<script>" not in page and "&lt;script&gt;" in page and "<td><b></td>" not in page
    assert "FROM sales WHERE month LIKE &#x27;2018-07%&#x27;" in page
    assert reports.money(1234567.4) == "R$ 1,234,567"


def test_sheets_and_slack():
    sheets.append_row("follow_ups", ["2018-07-31", "Asha", "Call West"])
    assert sheets.read_sheet("follow_ups")["rows"] == [["2018-07-31", "Asha", "Call West"]]
    for name, row in (("../crm", ["x"]), ("follow_ups", ["too few"])):
        with pytest.raises(Exception):
            sheets.append_row(name, row)
    slack.post_message("#sales", "hello")
    assert slack.read_messages("sales")["messages"][0]["text"] == "hello"
    with pytest.raises(Exception, match="No channel"):
        slack.post_message("nowhere", "hello")


def test_demo(workspace):
    asked = []
    result = with_host(lambda host: demo.run(host, approve=lambda *a: asked.append(a) or False))
    assert os.path.exists(result["report"]) and asked
    assert not (workspace / "data" / "slack_messages.jsonl").exists()  # declined, so not posted


class FakeServer:
    """Pretends to be Ollama, Gemini or Slack: sends the replies in order and keeps the requests."""
    def __init__(self, replies):
        self.requests, outer = [], self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                raw = self.rfile.read(int(self.headers["Content-Length"])).decode()
                outer.requests.append((self.path, raw, dict(self.headers)))
                status, body = replies.pop(0)
                self.send_response(status)
                self.end_headers()
                self.wfile.write(json.dumps(body).encode())

            def log_message(self, *args):
                pass
        self.http = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.http.server_port}"

    def __enter__(self):
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *details):
        self.http.shutdown()
        self.http.server_close()


def ollama_reply(text="", *calls):
    return 200, {"message": {"role": "assistant", "content": text, "tool_calls": [
        {"function": {"name": n, "arguments": a}} for n, a in calls]}}


def test_chat_with_ollama(monkeypatch, workspace):
    post = ("slack__post_message", {"channel": "sales", "text": "done"})
    replies = [
        ollama_reply("", ("analytics__sales_summary", {}), ("made__up", {})),
        ollama_reply("", ("analytics__sales_summary", {}), ("analytics__sales_breakdown", {"dimension": "bad"})),
        ollama_reply("", ("reports__create_sales_report", {"insights": ["Revenue moved"]}), post),
        ollama_reply("<think>hmm</think>All done.")]
    with FakeServer(replies) as fake:
        monkeypatch.setenv("OLLAMA_URL", fake.url)
        asked = []
        answer = with_host(lambda host: Agent(
            host, llm.Ollama(), approve=lambda *a: asked.append(a) or False).ask("Report please"))
    assert answer == "All done." and asked == [post]
    first, last = json.loads(fake.requests[0][1]), json.loads(fake.requests[-1][1])
    assert len(first["tools"]) >= 15 and first["options"]["num_ctx"] == 16384
    results = [m["content"] for m in last["messages"] if m["role"] == "tool"]
    assert '"revenue"' in results[0] and "no tool called" in results[1]
    assert "already made" in results[2] and "must be one of" in results[3]
    assert "sales-report" in results[4] and "declined" in results[5]
    assert not (workspace / "data" / "slack_messages.jsonl").exists()
    log = [json.loads(line) for line in config.LOG_FILE.read_text(encoding="utf-8").splitlines()]
    assert [entry["status"] for entry in log] == [
        "done", "unknown tool", "repeated", "failed", "done", "declined"]
    assert log[0]["question"] == "Report please" and '"revenue"' in log[0]["result"]


def test_unfinished_answer_gets_one_nudge(monkeypatch):
    query = ("database__run_query", {"sql": "SELECT COUNT(*) FROM sellers"})
    replies = [ollama_reply("I need to run a query. Let me do that now."), ollama_reply("", query),
               ollama_reply("There are 2. Let me check more.")]
    with FakeServer(replies) as fake:
        monkeypatch.setenv("OLLAMA_URL", fake.url)
        answer = with_host(lambda host: Agent(host, llm.Ollama()).ask("How many sellers?"))
    assert answer.startswith("There are 2") and len(fake.requests) == 3
    assert not UNFINISHED.search("Let me know if you need more.")


def test_failed_turn_is_forgotten(monkeypatch):
    with FakeServer([(404, {"error": "missing"})]) as fake:
        monkeypatch.setenv("OLLAMA_URL", fake.url)

        async def action(host):
            agent = Agent(host, llm.Ollama())
            with pytest.raises(llm.LLMError, match="ollama pull"):
                await agent.ask("hi")
            return len(agent.history)
        assert with_host(action) == 1


def test_gemini_retries_and_keeps_signatures(monkeypatch):
    call = {"id": "c1", "type": "function", "function": {"name": "t", "arguments": '{"a": 1}'},
            "extra_content": {"google": {"thought_signature": "abc"}}}
    message = {"role": "assistant", "content": None, "tool_calls": [call]}
    with FakeServer([(429, {}), (200, {"choices": [{"message": message}]})]) as fake:
        monkeypatch.setenv("GEMINI_API_KEY", "test")
        monkeypatch.setattr(llm.Gemini, "URL", fake.url)
        monkeypatch.setattr(llm.Gemini, "WAITS", (0,))
        reply = llm.Gemini().chat([], [])
    assert reply.calls[0].arguments == {"a": 1} and reply.calls[0].id == "c1"
    assert reply.message["tool_calls"][0]["extra_content"]["google"]["thought_signature"] == "abc"


def test_live_slack(monkeypatch):
    found = {"ok": True, "channels": [{"name": "sales", "id": "C1"}]}
    with FakeServer([(200, found), (200, {"ok": True}), (200, found),
                     (200, {"ok": False, "error": "not_in_channel"})]) as fake:
        monkeypatch.setenv("SLACK_BOT_TOKEN", "test")
        monkeypatch.setattr(slack, "API", fake.url + "/")
        slack.post_message("sales", "hi there")
        with pytest.raises(Exception, match="not_in_channel"):
            slack.post_message("sales", "again")
    assert fake.requests[1][:2] == ("/chat.postMessage", "channel=C1&text=hi+there")
