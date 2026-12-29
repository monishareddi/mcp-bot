"""Saves messages to data/slack_messages.jsonl; uses real Slack if SLACK_BOT_TOKEN is set."""
import json
import os
import urllib.parse
import urllib.request
from datetime import datetime
from typing import Any

from mcp.server import MCPServer

from .. import config
from .common import READ, SHARED_WRITE, friendly

mcp = MCPServer("slack", log_level="WARNING")
API = "https://slack.com/api/"
DEMO_CHANNELS = ["general", "sales"]


def live():
    return bool(os.environ.get("SLACK_BOT_TOKEN"))


def call(method, **fields):
    request = urllib.request.Request(
        API + method, data=urllib.parse.urlencode(fields).encode(),
        headers={"Authorization": f"Bearer {os.environ['SLACK_BOT_TOKEN']}"})
    with urllib.request.urlopen(request, timeout=20) as response:
        body = json.load(response)
    if not body.get("ok"):
        raise RuntimeError(f"Slack said: {body.get('error')}")
    return body


def channels():
    if not live():
        return {name: name for name in DEMO_CHANNELS}
    found, cursor = {}, ""
    while True:
        body = call("conversations.list", limit=200, exclude_archived="true", cursor=cursor)
        found.update({c["name"]: c["id"] for c in body["channels"]})
        cursor = body.get("response_metadata", {}).get("next_cursor", "")
        if not cursor:
            return found


def channel_id(name):
    found = channels()
    name = name.lstrip("#")
    if name not in found:
        raise ValueError(f"No channel called {name}. Channels: {', '.join(list(found)[:30])}")
    return found[name]


@mcp.tool(annotations=READ)
@friendly
def list_channels() -> dict[str, Any]:
    """List the Slack channels."""
    return {"mode": "live" if live() else "demo", "channels": list(channels())}


@mcp.tool(annotations=READ)
@friendly
def read_messages(channel: str) -> dict[str, Any]:
    """Read the 20 newest messages in a channel, newest first."""
    target = channel_id(channel)
    if live():
        messages = call("conversations.history", channel=target, limit=20)["messages"]
        return {"messages": [{"user": m.get("user", ""), "text": m.get("text", "")} for m in messages]}
    path = config.DATA / "slack_messages.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    messages = [m for m in map(json.loads, lines) if m["channel"] == target]
    return {"messages": messages[::-1][:20]}


@mcp.tool(annotations=SHARED_WRITE)
@friendly
def post_message(channel: str, text: str) -> dict[str, Any]:
    """Post a message to a Slack channel."""
    target = channel_id(channel)
    if live():
        call("chat.postMessage", channel=target, text=text)
        return {"posted_to": channel}
    config.DATA.mkdir(parents=True, exist_ok=True)
    entry = {"channel": target, "time": datetime.now().isoformat(timespec="seconds"), "text": text}
    with open(config.DATA / "slack_messages.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return {"posted_to": channel, "mode": "demo: saved to a local file, not sent to Slack"}


if __name__ == "__main__":
    mcp.run()
