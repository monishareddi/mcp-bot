"""Demo CRM. To use a real one, replace load() with calls to its API."""
import json
from typing import Any

from mcp.server import MCPServer

from .. import config, seed
from .common import READ, friendly

mcp = MCPServer("crm", log_level="WARNING")


def load():
    seed.ensure()
    return json.loads((config.DATA / "crm.json").read_text(encoding="utf-8"))


@mcp.tool(annotations=READ)
@friendly
def search_customers(text: str = "") -> dict[str, Any]:
    """Find customers by company, region or segment. Empty text lists them all."""
    found = [c for c in load()["customers"]
             if text.lower() in f"{c['company']} {c['region']} {c['segment']}".lower()]
    return {"count": len(found), "customers": found}


@mcp.tool(annotations=READ)
@friendly
def get_customer(customer_id: int) -> dict[str, Any]:
    """Get one customer and their deals."""
    crm = load()
    for customer in crm["customers"]:
        if customer["id"] == customer_id:
            return {**customer, "deals": [d for d in crm["deals"] if d["customer_id"] == customer_id]}
    raise ValueError(f"No customer with id {customer_id}")


@mcp.tool(annotations=READ)
@friendly
def list_deals(stage: str = "") -> dict[str, Any]:
    """List deals, optionally by stage: Lead, Qualified, Proposal, Won or Lost."""
    deals = [d for d in load()["deals"] if not stage or d["stage"].lower() == stage.lower()]
    return {"count": len(deals), "deals": deals}


@mcp.tool(annotations=READ)
@friendly
def pipeline_summary() -> dict[str, Any]:
    """Count and total value of deals at each stage."""
    stages = {}
    for deal in load()["deals"]:
        entry = stages.setdefault(deal["stage"], {"deals": 0, "value": 0})
        entry["deals"] += 1
        entry["value"] += deal["value"]
    return {"stages": stages}


if __name__ == "__main__":
    mcp.run()
