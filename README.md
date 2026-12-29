# MCP Sales and Delivery Assistant

An assistant that answers questions about a real online shop dataset, such as *"Analyze last month's
sales and create a report"* or *"Which orders were most at risk of being late?"* It finds its tools
through MCP, gets the data, analyses it, writes an HTML report and can post a summary to Slack.
It also predicts how long an order takes to arrive, using a model trained on about 71,000 orders.

It runs on your own computer with a free model, so no accounts or paid keys are needed.

Data: [Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce), about 99,000 orders from
Brazil, September 2016 to August 2018. "Last month" means July 2018. August 2018 is incomplete
(orders fade out after the 21st as the data collection ends), so the tools add a warning to it.

![Sales report for July 2018](docs/sales-report.png)

## How it works

```
You -> agent.py -> model (Ollama or Gemini) picks the tools
          |
       host.py  -> starts the MCP servers and discovers their tools
          |
   database | sheets | slack | analytics | reports | predictions     (19 tools)
                                 |                       |
                             C++ engine            LightGBM model
```

1. `host.py` starts every server in `servers.json` and asks each one for its tools.
2. `agent.py` sends the question and the tool list to the model.
3. The model picks tools, `host.py` runs them, and the results go back to the model.
4. This repeats until the model has an answer.

- The model never does the maths. The numbers come from the code and the trained model.
- The database can only be read. Posting to Slack or adding a sheet row asks for permission first.
- Every tool call is saved in `logs/tool_calls.jsonl`, and each report shows the SQL it used.
- "Revenue" always means item prices without freight, leaving out cancelled and unavailable orders.
  It is defined once, in the `sales` view in `ml/load_data.py`.

## Setup (Windows)

1. Install Python 3.11 or newer from python.org.
2. Download the Olist dataset from Kaggle and unzip the CSV files into `data\olist`.
3. Double-click `setup.bat`. It installs the packages, loads the data, trains the models and runs a demo.
4. For real chat, install Ollama from https://ollama.com and run `ollama pull qwen3:8b`
5. Double-click `run.bat` and ask a question.

| Command | What it does |
|---|---|
| `run.bat` | Chat |
| `run.bat demo` | Full sales workflow with fixed steps and no AI model |
| `run.bat tools` | List the tools it discovered |
| `run.bat check` | Check the data, the model and the engine |

## Delivery time model

The model was trained on orders up to April 2018, its settings were chosen on May-June, and it was
tested once on July-August (12,507 orders).

| Method | Average miss | Within 3 days |
|---|---|---|
| Usual time for the route | 4.43 days | 37.2% |
| Linear regression | 3.64 days | 52.9% |
| LightGBM | 2.89 days | 65.5% |

- Error cut against the route baseline: 34.8%. Without the incomplete days after 21 August it is
  about 34% (2.95 against 4.44 days).
- Features only use what was known when the order was placed. A test checks this for the averages of past orders.
- The predicted range held the real time for 85.8% of test orders (the goal was 80%).
- **What didn't work:** a separate model for late orders. Its riskiest 10% held 22.6% of the late
  orders, but a simple rule found 32.8%, so the assistant uses the rule. On May-June it was the
  other way round (40.9% and 25.7%), so neither is reliable yet. The rule was picked after seeing
  the test results, so its score may be a little lucky.

`setup.bat` does all of this. To run the steps yourself:

```
.venv\Scripts\python -m ml.load_data
.venv\Scripts\python -m ml.baseline
.venv\Scripts\python -m ml.train
.venv\Scripts\python -m ml.score
```

Then ask: *"Which orders were most at risk of being late in August 2018, and why?"*

## Benchmark

`benchmark/questions.json` has 30 business questions with known answers. The sales answers are worked
out from the original tables, without using the assistant's code. Two questions can't be answered from
the data, and the right reply is to say so. 20 questions are for finding and fixing problems, and
10 are kept for the final score.

```
.venv\Scripts\python -m benchmark.run
.venv\Scripts\python -m benchmark.run --set final
```

Results with `qwen3:8b` on a Kaggle GPU (about 2 seconds per question):

| Run | Right |
|---|---|
| Practice, before any fixes | 14 of 20 |
| Practice, after the first fixes | 19 of 20 |
| Practice, after the second fix | 20 of 20 |
| **Final questions, asked once** | **9 of 10** |

What the practice questions showed, and what was changed:

- **Comparing months (2 wrong):** the model picked the wrong pair of months, so the tool now asks for both.
- **Questions that need SQL (4 wrong):** the model never ran a query. The query tool now lists every
  table, whole years work without SQL, and an answer such as "let me check that" is sent back once.
- **Month or year (1 wrong, caused by the first fixes):** the bot mixed up December 2017 with the whole
  of 2017, so the tools now say which of the two they covered.

The one final question marked wrong asked if an order would take more or less than 30 days, and how many
days exactly. The bot gave the right number (17.4 days) but never said "less", so it stays marked wrong.

The final score is the one to trust, because the fixes were based on the practice questions. It is still
a small test: with 10 questions, the true score is likely between 60% and 98%. The final questions are
also similar in style to the practice ones.

`benchmark/kaggle_benchmark.ipynb` runs the benchmark on Kaggle's free GPU.

Scoring looks for the expected numbers and names in each answer. The full answers are saved in
`results`, so the scoring can be checked by hand.

## C++ engine (optional)

`cpp/engine.cpp` does the totals, trend line and unusual-day checks. To compile it, install
Visual Studio Build Tools with "Desktop development with C++", then run `build_engine.bat`.
Until then the project uses the same functions written in Python.

## Settings

Copy `.env.example` to `.env` to change the model or connect real services.

- **Gemini:** set `LLM_PROVIDER=gemini` and `GEMINI_API_KEY`.
- **PostgreSQL:** set `DATABASE_URL` and run `run.bat copy-to-postgres` once to copy the tables.
  After that, use a read-only user.
- **Slack:** set `SLACK_BOT_TOKEN`. The bot needs `channels:read`, `channels:history` and `chat:write`.
  Without it, messages are saved to a local file.
- **Google Sheets:** set `GOOGLE_SHEET_ID` and `GOOGLE_SERVICE_ACCOUNT_FILE`. Without them, CSV files
  in `data/sheets` are used.

PostgreSQL and Google Sheets also need `pip install -r requirements-optional.txt`.

## Tests

```
.venv\Scripts\python -m pip install -r requirements-optional.txt
.venv\Scripts\python -m pytest
```

## Limits

- The data ends in 2018, and predictions are only available for July-August 2018 orders.
- Small local models can pick the wrong tool or explain a number wrongly, so check important answers.
- The Google Sheets connection has not been tested with a real account.
