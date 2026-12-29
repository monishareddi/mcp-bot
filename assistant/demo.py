# Runs the full workflow with fixed steps, so it works without any AI model.
import json

from .agent import ask_in_terminal
from .servers.reports import percent, rupees


async def run(host, approve=ask_in_terminal):
    async def call(name, /, **arguments):
        text, failed = await host.call(name, arguments)
        if failed:
            raise RuntimeError(f"{name}: {text}")
        print(f"  {name}: done")
        return json.loads(text)

    print("\nRequest: Analyze last month's sales and create a report.")
    print("(Demo mode: fixed steps, no AI model.)\n")
    summary = await call("analytics__sales_summary")
    regions = await call("analytics__compare_with_previous_month", dimension="region")
    unusual = await call("analytics__find_unusual_days")
    targets = await call("sheets__read_sheet", name="targets")
    pipeline = await call("crm__pipeline_summary")

    target = float(dict(targets["rows"])[summary["month"]])
    weakest = regions["rows"][0]
    proposals = pipeline["stages"].get("Proposal", {"deals": 0, "value": 0})
    insights = [
        f"Revenue was {rupees(summary['revenue'])} from {summary['orders']} orders, "
        f"{percent(regions['change_percent'])} against {regions['previous_month']}.",
        f"That is {summary['revenue'] / target * 100:.0f}% of the {rupees(target)} target.",
        f"{weakest['name']} had the weakest change: {percent(weakest['change_percent'])}.",
        f"Deals at the proposal stage: {proposals['deals']}, worth {rupees(proposals['value'])}.",
    ]
    if unusual["unusual_days"]:
        top = max(unusual["unusual_days"], key=lambda d: d["revenue"])
        insights.append(f"{top['date']} stood out, with {rupees(top['revenue'])} in one day.")
    report = await call("reports__create_sales_report", insights=insights)

    message = f"Sales report for {summary['month']}:\n" + "\n".join(f"- {i}" for i in insights)
    arguments = {"channel": "sales", "text": message}
    if approve("slack__post_message", arguments):
        await call("slack__post_message", **arguments)
    print("\n" + message + f"\n\nReport saved: {report['report']}")
    return report
