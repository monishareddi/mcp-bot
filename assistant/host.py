# Starts all the servers in servers.json and finds out which tools they have.
import json
import os
import sys
from contextlib import AsyncExitStack

from mcp import Client, StdioServerParameters

from . import config

MAX_RESULT = 12000


def tidy_schema(schema):
    # the auto generated titles only make the prompt longer
    if isinstance(schema, list):
        return [tidy_schema(s) for s in schema]
    if not isinstance(schema, dict):
        return schema
    return {k: ({n: tidy_schema(p) for n, p in v.items()} if k == "properties" else tidy_schema(v))
            for k, v in schema.items() if k != "title"}


class Host:
    def __init__(self, config_file=None):
        self.config_file = config_file or config.ROOT / "servers.json"
        self.tools = {}    # "server__tool" -> (client, tool)
        self.failed = {}   # server -> reason
        self._stack = AsyncExitStack()

    async def __aenter__(self):
        await self._stack.__aenter__()
        for name, entry in json.loads(self.config_file.read_text(encoding="utf-8")).items():
            try:
                client = await self._stack.enter_async_context(Client(self._command(entry)))
                await self._discover(name, client)
            except Exception as error:  # one broken server should not stop the others
                self.failed[name] = str(error) or type(error).__name__
        return self

    async def __aexit__(self, *details):
        return await self._stack.__aexit__(*details)

    def _command(self, entry):
        # Each server is given only the secrets that it lists under "env".
        wanted = [*entry.get("env", []), "ASSISTANT_DATA_DIR", "ASSISTANT_REPORTS_DIR"]
        env = {k: os.environ[k] for k in wanted if os.environ.get(k)}
        if "module" in entry:
            env["PYTHONUTF8"] = "1"
            command, args = sys.executable, ["-m", entry["module"]]
        else:
            command, args = entry["command"], entry.get("args", [])
        return StdioServerParameters(command=command, args=args, env=env, cwd=str(config.ROOT))

    async def _discover(self, name, client):
        cursor = None
        while True:
            page = await client.list_tools(cursor=cursor)
            for tool in page.tools:
                self.tools[f"{name}__{tool.name}"] = (client, tool)
            cursor = page.next_cursor
            if not cursor:
                return

    def definitions(self):
        return [{"type": "function", "function": {
            "name": name, "description": " ".join((tool.description or "").split()),
            "parameters": tidy_schema(tool.input_schema)}}
            for name, (_, tool) in self.tools.items()]

    def needs_approval(self, name):
        hints = self.tools[name][1].annotations
        if hints is None:
            return True
        return not (hints.read_only_hint or hints.open_world_hint is False)

    async def call(self, name, arguments):
        """Returns (text, whether it failed)."""
        try:
            result = await self.tools[name][0].call_tool(name=self.tools[name][1].name,
                                                         arguments=arguments)
        except Exception as error:
            return f"The tool failed: {error}", True
        text = "\n".join(getattr(c, "text", f"[{c.type}]") for c in result.content)
        if len(text) > MAX_RESULT:
            text = text[:MAX_RESULT] + "\n[cut short: ask for less data]"
        return text, bool(result.is_error)
