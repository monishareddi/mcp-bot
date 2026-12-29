# MCP Sales Assistant

An assistant that answers questions like *"Analyze last month's sales and create a report."*
It finds its tools through MCP, gets the data, analyses it, writes an HTML report and can post
a summary to Slack. It uses fake demo data by default, so no accounts or paid keys are needed.

## How it works

```
You -> agent.py -> model (Ollama or Gemini) picks the tools
          |
       host.py  -> starts the MCP servers and discovers their tools
          |
   database | crm | sheets | slack | analytics | reports     (20 tools)
                                        |
                                   C++ engine
```

1. `host.py` starts every server in `servers.json` and asks each one for its tools.
2. `agent.py` sends the question and the tool list to the model.
3. The model picks tools, `host.py` runs them, and the results go back to the model.
4. This repeats until the model has an answer.

Anything that posts to Slack or changes a sheet asks for permission first.
The database tools can only read.

## Setup (Windows)

1. Install Python 3.10 or newer from python.org.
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

- The CRM is demo data only.
- The forecast is a straight line and ignores seasons.
- Small local models can pick the wrong tool, so check the report's insights. The tables and
  figures in the report are calculated by the code, not by the model.
