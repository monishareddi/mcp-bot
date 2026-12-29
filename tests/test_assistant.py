import asyncio
import json
import os
import random
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from assistant import analysis, config, db, demo, engine, llm, seed
from assistant.agent import Agent
from assistant.host import Host
from assistant.servers import reports, sheets, slack

TODAY = date.today()


@pytest.fixture(autouse=True)
def workspace(tmp_path, monkeypatch):
    for name in ("DATABASE_URL", "SLACK_BOT_TOKEN", "GOOGLE_SHEET_ID"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ASSISTANT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ASSISTANT_REPORTS_DIR", str(tmp_path / "reports"))
    monkeypatch.setattr(config, "DATA", tmp_path / "data")
    monkeypatch.setattr(config, "REPORTS", tmp_path / "reports")
    monkeypatch.setattr(config, "DB_FILE", tmp_path / "data" / "sales.db")
    seed.seed()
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
    assert analysis.parse_period("last_month", date(2027, 1, 5)) == (
        "2026-12", date(2026, 12, 1), date(2027, 1, 1))
    assert analysis.parse_period("Last month", date(2026, 12, 29))[0] == "2026-11"
    assert analysis.parse_period("2024-02")[1:] == (date(2024, 2, 1), date(2024, 3, 1))
    for bad in ("2026-13", "yesterday", ""):
        with pytest.raises(ValueError):
            analysis.parse_period(bad)


def test_figures_match_plain_sql():
    label = analysis.parse_period("last_month")[0]
    count, total = db.query("SELECT COUNT(*), SUM(revenue) FROM orders WHERE order_date LIKE ?",
                            (label + "%",))[1][0]
    summary = analysis.summary("last_month")
    assert (summary["orders"], summary["revenue"]) == (count, round(total))
    for dimension in analysis.DIMENSIONS:
        assert sum(r["revenue"] for r in analysis.compare("last_month", dimension)["rows"]) == \
            pytest.approx(total, abs=5)
    assert label + "-18" in [d["date"] for d in analysis.unusual_days("last_month")["unusual_days"]]
    assert analysis.compare("last_month", "region")["rows"][0]["name"] == "West"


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
    local = analysis.compare("last_month", "region")
    monkeypatch.setenv("DATABASE_URL", os.environ["TEST_DATABASE_URL"])
    seed.seed_postgres()
    assert analysis.compare("last_month", "region") == local
    assert analysis.unusual_days("last_month")["unusual_days"]
    for sql in ("DELETE FROM orders", "COMMIT; DELETE FROM orders", "SELECT 1; DROP TABLE orders"):
        with pytest.raises(Exception):
            db.query(sql)
    with pytest.raises(Exception):  # must not overwrite tables that exist
        seed.seed_postgres()
    assert db.query("SELECT COUNT(*) FROM orders")[1][0][0] > 0


def test_report_is_escaped_and_formatted():
    path = reports.create_sales_report(["<script>alert(1)</script>"])["report"]
    page = open(path, encoding="utf-8").read()
    assert "<script>" not in page and "&lt;script&gt;" in page
    assert reports.rupees(1234567) == "₹12,34,567" and reports.rupees(-950) == "-₹950"


def test_sheets_and_slack():
    sheets.append_row("follow_ups", [str(TODAY), "Asha", "Call West"])
    assert sheets.read_sheet("follow_ups")["rows"] == [[str(TODAY), "Asha", "Call West"]]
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
