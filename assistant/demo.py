# Runs the full workflow with fixed steps, so it works without any AI model.
import json

from .agent import ask_in_terminal
from .analysis import month_before
from .servers.reports import money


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
    top = (await call("analytics__sales_breakdown", dimension="category"))["rows"][0]
    month = summary["period"]
    changes = await call("analytics__compare_months", earlier_month=month_before(month), later_month=month)
    unusual = await call("analytics__find_unusual_days")

    insights = [
        f"Revenue was {money(summary['revenue'])} from {summary['orders']:,} orders. "
        f"It {changes['total_revenue']} against {changes['earlier_month']}.",
        f"The top category was {top['name'].replace('_', ' ')}, with {top['share_percent']}% of revenue."]
    for label, key in (("fall", "fell_the_most_first"), ("rise", "rose_the_most_first")):
        if changes[key]:
            row = changes[key][0]
            insights.append(f"The biggest {label} was in {row['name'].replace('_', ' ')}: "
                            f"{money(row['from'])} to {money(row['to'])}.")
    if unusual["unusual_days"]:
        insights.append("Unusual days: " + ", ".join(d["date"] for d in unusual["unusual_days"]) + ".")
    report = await call("reports__create_sales_report", insights=insights)

    message = f"Sales report for {month}:\n" + "\n".join(f"- {i}" for i in insights)
    arguments = {"channel": "sales", "text": message}
    if approve("slack__post_message", arguments):
        await call("slack__post_message", **arguments)
    print("\n" + message + f"\n\nReport saved: {report['report']}")
    return report
