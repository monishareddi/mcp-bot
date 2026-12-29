# MCP Sales and Delivery Assistant

An assistant that answers questions like *"Analyze last month's sales and create a report."*
It finds its tools through MCP, gets the data, analyses it, writes an HTML report and can post
a summary to Slack. It also predicts how long an order takes to arrive, using a model trained on
about 71,000 real orders. No accounts or paid keys are needed to run it.

## How it works

```
You -> agent.py -> model (Ollama or Gemini) picks the tools
          |
       host.py  -> starts the MCP servers and discovers their tools
          |
   database | crm | sheets | slack | analytics | reports | predictions     (24 tools)
                                        |                      |
                                   C++ engine            LightGBM model
```

1. `host.py` starts every server in `servers.json` and asks each one for its tools.
2. `agent.py` sends the question and the tool list to the model.
3. The model picks tools, `host.py` runs them, and the results go back to the model.
4. This repeats until the model has an answer.

Anything that posts to Slack or changes a sheet asks for permission first.
The database tools can only read.

## Setup (Windows)

1. Install Python 3.11 or newer from python.org.
2. Double-click `setup.bat`. It installs the packages and runs the demo.
3. For real chat, install Ollama from https://ollama.com and run `ollama pull qwen3:8b`
4. Double-click `run.bat` and ask a question.

| Command | What it does |
|---|---|
| `run.bat` | Chat |
| `run.bat demo` | Full workflow with fixed steps and no AI model |
| `run.bat tools` | List the tools it discovered |
| `run.bat check` | Check the model and the engine |
| `run.bat seed` | Make fresh demo data (do this when a new month starts) |

## Delivery time model

Data: [Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce), about 96,000 delivered
orders from Brazil. The model was trained on orders up to April 2018, its settings were chosen on
May-June, and it was tested once on July-August (12,507 orders).

| Method | Average miss | Within 3 days |
|---|---|---|
| Usual time for the route | 4.43 days | 37.2% |
| Linear regression | 3.64 days | 52.9% |
| LightGBM | 2.89 days | 65.5% |

- Features only use what was known when the order was placed. A test checks this for the averages of past orders.
- The predicted range held the real time for 85.8% of test orders (the goal was 80%).
- **What didn't work:** a separate model for late orders. Its riskiest 10% held 22.6% of the late
  orders, but a simple rule found 32.8%, so the assistant uses the rule. On May-June it was the
  other way round (40.9% and 25.7%), so neither is reliable yet. The rule was picked after seeing
  the test results, so its score may be a little lucky.

To rebuild it, unzip the Olist CSV files into `data/olist` and run:

```
.venv\Scripts\python -m ml.load_data
.venv\Scripts\python -m ml.baseline
.venv\Scripts\python -m ml.train
.venv\Scripts\python -m ml.score
```

Then ask: *"Which orders were most at risk of being late in August 2018, and why?"*

## C++ engine (optional)

`cpp/engine.cpp` does the totals, trend line and unusual-day checks. To compile it, install
Visual Studio Build Tools with "Desktop development with C++", then run `build_engine.bat`.
Until then the project uses the same functions written in Python.

## Settings

Copy `.env.example` to `.env` to change the model or connect real services.

- **Gemini:** set `LLM_PROVIDER=gemini` and `GEMINI_API_KEY`.
- **PostgreSQL:** set `DATABASE_URL`, using a read-only user. The analytics tools expect the
  `orders` table from `assistant/seed.py`. `run.bat seed-postgres` creates it with demo data.
- **Slack:** set `SLACK_BOT_TOKEN`. The bot needs `channels:read`, `channels:history` and `chat:write`.
- **Google Sheets:** set `GOOGLE_SHEET_ID` and `GOOGLE_SERVICE_ACCOUNT_FILE`.

PostgreSQL and Google Sheets also need `pip install -r requirements-optional.txt`.

## Tests

```
.venv\Scripts\python -m pip install -r requirements-optional.txt
.venv\Scripts\python -m pytest
```

## Limits

- The sales, CRM and sheet data are made up. Only the delivery data is real.
- Predictions are only available for July-August 2018 orders.
- The forecast is a straight line and ignores seasons.
- Small local models can pick the wrong tool, so check the report's insights. The tables and
  figures in the report are calculated by the code, not by the model.
