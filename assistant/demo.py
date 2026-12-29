# Runs the full workflow with fixed steps, so it works without any AI model.
import json

from .agent import ask_in_terminal
from .servers.reports import money, percent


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
    changes = await call("analytics__compare_with_previous_month", dimension="category")
    unusual = await call("analytics__find_unusual_days")

    insights = [
        f"Revenue was {money(summary['revenue'])} from {summary['orders']:,} orders, "
        f"{percent(changes['change_percent'])} against {changes['previous_month']}.",
        f"The top category was {top['name'].replace('_', ' ')}, with {top['share_percent']}% of revenue."]
    for label, key in (("fall", "biggest_falls"), ("rise", "biggest_rises")):
        if changes[key]:
            row = changes[key][0]
            insights.append(f"The biggest {label} was in {row['name'].replace('_', ' ')}: "
                            f"{money(row['previous'])} to {money(row['revenue'])}.")
    if unusual["unusual_days"]:
        insights.append("Unusual days: " + ", ".join(d["date"] for d in unusual["unusual_days"]) + ".")
    report = await call("reports__create_sales_report", insights=insights)

    message = f"Sales report for {summary['month']}:\n" + "\n".join(f"- {i}" for i in insights)
    arguments = {"channel": "sales", "text": message}
    if approve("slack__post_message", arguments):
        await call("slack__post_message", **arguments)
    print("\n" + message + f"\n\nReport saved: {report['report']}")
    return report
