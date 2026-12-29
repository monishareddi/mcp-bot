import argparse
import asyncio
import json
import os
import sys
import urllib.request

from . import config, db, demo, engine, llm
from .agent import Agent
from .host import Host


async def chat(host, question):
    model = llm.make()
    agent = Agent(host, model)
    print(f"Model: {model.label}")
    if question:
        print("\n" + await agent.ask(question))
        return
    print('Try: "Analyze last month\'s sales and create a report." Type "exit" to stop.')
    while True:
        try:
            question = (await asyncio.to_thread(input, "\nYou: ")).strip()
        except EOFError:
            return
        if question.lower() in ("exit", "quit"):
            return
        if question:
            try:
                print("\nAssistant: " + await agent.ask(question))
            except llm.LLMError as error:
                print(f"\n{error}")


def check():
    print(f"Python {sys.version.split()[0]}\nEngine: {engine.BACKEND}")
    for name, command in (("olist.db", "ml.load_data"), ("predictions.db", "ml.score")):
        ready = (config.DATA / name).exists()
        print(f"{name}: {'ready' if ready else f'missing. Run: python -m {command}'}")
    model = llm.make()
    print(f"Model: {model.label}")
    if isinstance(model, llm.Ollama):
        try:
            with urllib.request.urlopen(f"{model.url}/api/tags", timeout=5) as response:
                names = [m["name"] for m in json.load(response)["models"]]
        except OSError:
            raise llm.LLMError("Ollama isn't running. Install it from https://ollama.com and open it.")
        if not {model.model, f"{model.model}:latest"} & set(names):
            raise llm.LLMError(f"The model isn't downloaded yet. Run: ollama pull {model.model}")
        print("Ollama is running and the model is downloaded.")


async def run_command(options):
    # An error that leaves "async with Host()" gets wrapped in an ExceptionGroup,
    # so keep it and raise it again after the servers are closed.
    problem = None
    async with Host() as host:
        try:
            await run_with_tools(host, options)
        except Exception as error:
            problem = error
    if problem:
        raise problem


async def run_with_tools(host, options):
    for name, reason in host.failed.items():
        print(f"Warning: the {name} server didn't start: {reason}")
    servers = {name.split("__")[0] for name in host.tools}
    print(f"Discovered {len(host.tools)} tools on {len(servers)} servers. Engine: {engine.BACKEND}")
    if options.command == "tools":
        for name, (_, tool) in host.tools.items():
            print(f"  {name}{' (asks first)' if host.needs_approval(name) else ''}")
    elif options.command == "demo":
        await demo.run(host)
    else:
        await chat(host, " ".join(options.question))


def main():
    parser = argparse.ArgumentParser(prog="python -m assistant")
    parser.add_argument("command", nargs="?", default="chat",
                        choices=["chat", "ask", "demo", "tools", "check", "copy-to-postgres"])
    parser.add_argument("question", nargs="*")
    options = parser.parse_args()
    if options.command == "ask" and not options.question:
        parser.error('ask needs a question, such as: ask "How were sales last month?"')
    try:
        if options.command == "copy-to-postgres":
            if not os.environ.get("DATABASE_URL"):
                raise llm.LLMError("Set DATABASE_URL in .env first")
            db.copy_to_postgres()
            print("Copied the Olist tables to PostgreSQL.")
        elif options.command == "check":
            check()
        else:
            asyncio.run(run_command(options))
    except llm.LLMError as error:
        sys.exit(str(error))
    except KeyboardInterrupt:
        sys.exit("\nStopped.")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
