# Asks the assistant the benchmark questions and scores its answers.
# Run with: python -m benchmark.run            (20 practice questions)
#           python -m benchmark.run --set final (10 questions kept for the last score)
#
# Results are saved after every question. If it stops, run it again and it carries on.
import argparse
import asyncio
import json
import math
import time
from pathlib import Path

from assistant import config, llm
from assistant.agent import Agent
from assistant.host import Host

from .grade import is_right

QUESTIONS = Path(__file__).with_name("questions.json")


def likely_range(right, total):
    """95% range for the true score (Wilson interval). It is wide, because the test is small."""
    z, p = 1.96, right / total
    middle = (p + z * z / (2 * total)) / (1 + z * z / total)
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / (1 + z * z / total)
    return [round((middle - half) * 100), round((middle + half) * 100)]


def summarize(model, name, answers):
    right = sum(a["right"] for a in answers)
    types = {}
    for a in answers:
        entry = types.setdefault(a["type"], [0, 0])
        entry[0] += a["right"]
        entry[1] += 1
    return {"model": model, "set": name, "right": right, "asked": len(answers),
            "score_percent": round(right / len(answers) * 100) if answers else None,
            "likely_range_percent": likely_range(right, len(answers)) if answers else None,
            "average_seconds": round(sum(a["seconds"] for a in answers) / len(answers)) if answers else None,
            "by_type": {t: f"{r} of {n}" for t, (r, n) in types.items()}, "answers": answers}


async def ask(host, model, question):
    tools = []

    def note(line):
        if ": " in line:
            tools.append(line.strip())
    # a new agent for every question, and nothing that needs permission is allowed
    agent = Agent(host, model, approve=lambda *_: False, log=note)
    start = time.monotonic()
    try:
        answer = await agent.ask(question["question"])
    except llm.LLMTimeout as error:
        answer = f"(no answer: {error})"
    return {"id": question["id"], "type": question["type"], "question": question["question"],
            "right": is_right(question, answer), "answer": answer, "tools": tools,
            "seconds": round(time.monotonic() - start)}


async def run(name, model, path, questions):
    answers = []
    if path.exists():
        saved = json.loads(path.read_text(encoding="utf-8"))
        same = {q["id"]: q["question"] for q in questions}
        if saved["model"] != model.label:
            raise SystemExit(f"{path.name} has answers from {saved['model']}. Use --restart to replace them.")
        answers = [a for a in saved["answers"] if same.get(a["id"]) == a["question"]]
    done = {a["id"] for a in answers}
    problem = None
    print("Starting the servers. This can take a minute...", flush=True)
    async with Host() as host:
        if host.failed:
            raise SystemExit(f"These servers didn't start: {host.failed}")
        try:
            for question in questions:
                if question["id"] in done:
                    continue
                print(f"{len(answers) + 1}/{len(questions)} {question['question']}", flush=True)
                result = await ask(host, model, question)
                answers.append(result)
                path.parent.mkdir(exist_ok=True)
                path.write_text(json.dumps(summarize(model.label, name, answers), indent=1,
                                           ensure_ascii=False), encoding="utf-8")
                print(f"    {'right' if result['right'] else 'WRONG'} ({result['seconds']}s)", flush=True)
        except Exception as error:
            problem = error
    if problem:
        raise problem
    return summarize(model.label, name, answers)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--set", choices=["practice", "final"], default="practice")
    parser.add_argument("--restart", action="store_true", help="forget saved answers and start again")
    options = parser.parse_args()
    questions = [q for q in json.loads(QUESTIONS.read_text(encoding="utf-8")) if q["set"] == options.set]
    path = config.ROOT / "results" / f"benchmark_{options.set}.json"
    if options.restart:
        path.unlink(missing_ok=True)
    try:
        result = asyncio.run(run(options.set, llm.make(), path, questions))
    except llm.LLMError as error:
        raise SystemExit(f"\nStopped: {error}\nYour answers so far are saved. Run the same command to carry on.")
    except KeyboardInterrupt:
        raise SystemExit("\nStopped. Your answers so far are saved. Run the same command to carry on.")
    low, high = result["likely_range_percent"]
    print(f"\n{result['model']}: {result['right']} of {result['asked']} right ({result['score_percent']}%)")
    print(f"With this few questions, the true score is likely between {low}% and {high}%.")
    for kind, score in result["by_type"].items():
        print(f"  {kind:14}{score}")
    print(f"\nRead the answers in {path} to check that the scoring was fair.")


if __name__ == "__main__":
    main()
