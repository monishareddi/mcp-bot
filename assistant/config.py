import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
DATA = Path(os.environ.get("ASSISTANT_DATA_DIR") or ROOT / "data")
REPORTS = Path(os.environ.get("ASSISTANT_REPORTS_DIR") or ROOT / "reports")
DB_FILE = DATA / "olist.db"
LOG_FILE = ROOT / "logs" / "tool_calls.jsonl"
