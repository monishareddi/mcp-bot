"""CSV files in data/sheets by default; Google Sheets if GOOGLE_SHEET_ID is set."""
import csv
import os
from typing import Any

from mcp.server import MCPServer

from .. import config
from .common import READ, SHARED_WRITE, friendly

mcp = MCPServer("sheets", log_level="WARNING")


def google():
    if not os.environ.get("GOOGLE_SHEET_ID"):
        return None
    import gspread
    client = gspread.service_account(filename=os.environ["GOOGLE_SERVICE_ACCOUNT_FILE"])
    return client.open_by_key(os.environ["GOOGLE_SHEET_ID"])


def local_sheets():
    folder = config.DATA / "sheets"
    if not (folder / "follow_ups.csv").exists():
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "follow_ups.csv").write_text("date,owner,action\n", encoding="utf-8")
    return {p.stem: p for p in sorted(folder.glob("*.csv"))}


def local_sheet(name):
    sheets = local_sheets()
    if name not in sheets:
        raise ValueError(f"No sheet called {name}. Sheets: {', '.join(sheets)}")
    return sheets[name]


def read_rows(name):
    book = google()
    if book:
        return book.worksheet(name).get_all_values()
    with open(local_sheet(name), newline="", encoding="utf-8") as f:
        return list(csv.reader(f))


@mcp.tool(annotations=READ)
@friendly
def list_sheets() -> dict[str, Any]:
    """List the spreadsheet tabs."""
    book = google()
    return {"sheets": [w.title for w in book.worksheets()] if book else list(local_sheets())}


@mcp.tool(annotations=READ)
@friendly
def read_sheet(name: str) -> dict[str, Any]:
    """Read a sheet. 'follow_ups' is the list of actions to take."""
    rows = read_rows(name)
    return {"sheet": name, "header": rows[0] if rows else [], "rows": rows[1:201],
            "more_rows_exist": len(rows) > 201}


@mcp.tool(annotations=SHARED_WRITE)
@friendly
def append_row(name: str, values: list[str]) -> dict[str, Any]:
    """Add one row to the end of a sheet, with one value per column."""
    rows = read_rows(name)
    if rows and len(values) != len(rows[0]):
        raise ValueError(f"{name} needs {len(rows[0])} values: {', '.join(rows[0])}")
    book = google()
    if book:
        book.worksheet(name).append_row(values, value_input_option="RAW")
    else:
        with open(local_sheet(name), "a", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow(values)
    return {"added_to": name, "values": values}


if __name__ == "__main__":
    mcp.run()
