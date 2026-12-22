#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# ///
"""Can an AI model on this computer do the job? Give it pretend statements and
questions with known answers, and mark it.

    uv run local-ai/quiz.py qwen3.5:9b --thinking   # all questions
    uv run local-ai/quiz.py qwen3.5:9b --only 1,2   # some of them
    uv run local-ai/quiz.py qwen3.5:9b --file-it    # can it add the statements by itself?

Needs Ollama (runs the model) and pi (lets the model use commands). On a Mac
the agent runs inside a sandbox that can reach Ollama and nothing else, so
passing also shows that no internet is needed. See local-ai/README.md.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from bankstatementgator import cli, fake  # noqa: E402  (the PDF reader is not needed here)

BANK = "First Bank of the Swamp"
SANDBOX = ('(version 1)(allow default)(deny network*)(allow network* (remote ip "localhost:11434"))'
           '(allow network* (local unix))')


def questions(rows):
    out = lambda test: -sum(a for d, t, a, _ in rows if a < 0 and test(d, t.lower())) / 100  # noqa: E731
    count = lambda test: sum(1 for d, t, a, _ in rows if test(d, t.lower(), a))  # noqa: E731
    by_month = {m: out(lambda d, t, m=m: d.month == m) for m in range(1, 13)}
    top = max(by_month, key=by_month.get)
    names = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
             "November", "December"]
    subs = {n: c / 100 for n, c, _ in fake.REGULAR}
    return [
        ("How much did I spend at Bayou Fuel in total?", [out(lambda d, t: "bayou fuel" in t)]),
        ("How many times did I buy something at Mudbank Coffee?", [count(lambda d, t, a: "mudbank" in t and a < 0)]),
        ("How much money went out of my account in March 2025?", [by_month[3]]),
        ("In which month did I spend the most, and how much was it?", [names[top - 1], by_month[top]]),
        ("What does Swampflix cost me per year?", [subs["Swampflix"] * 12]),
        ("Which subscriptions or regular bills do I pay every month? List each one with its price.",
         [v for v in subs.values()] + ["Swampflix", "Croak", "Gym", "Water"]),
        ("How much was refunded to me by Snap Hardware over the year?",
         [sum(a for _, t, a, _ in rows if t.startswith("REFUND")) / 100]),
        ("What was my single biggest payment that was not rent? Give the shop and the amount.",
         [max(-a for _, t, a, _ in rows if a < 0 and "RENT" not in t) / 100]),
        ("What was my account balance after the last transaction?", [rows[-1][3] / 100]),
        ("How much did I spend at Heron Pharmacy between 1 April and 30 June 2025?",
         [out(lambda d, t: "heron" in t and 4 <= d.month <= 6)]),
        ("What is my salary per month, and who pays it?", [3150.0, "Pelican"]),
        ("Did I ever spend money at a place called Turtle Tavern? If so, how much?", ["NONE"]),
        # 13 to 16 were written after the first runs, to check that fixes made for 1 to 12 were not made to measure.
        ("How many times did I go to the cinema, and what did it cost altogether?",
         [count(lambda d, t, a: "cinema" in t), out(lambda d, t: "cinema" in t)]),
        ("Did more money come in or go out in October 2025? Give both amounts.",
         [sum(a for d, _, a, _ in rows if d.month == 10 and a > 0) / 100, by_month[10]]),
        ("How much did I spend on groceries at Reed & Rush in the second half of 2025?",
         [out(lambda d, t: "reed" in t and d.month >= 7)]),
        ("On which date did I last pay the gym, and how much?", [39.0, "GYMDATE"]),
        # 17 to 24 were written after a poor second run led to more fixes, again before trying them.
        ("How much did I spend at The Damp Fork in May 2025?", [out(lambda d, t: "damp fork" in t and d.month == 5)]),
        ("Which shop did I buy from most often, and how many times?", ["Mudbank", count(lambda d, t, a: "mudbank" in t)]),
        ("How much rent did I pay over the whole year?", [14400.0]),
        ("What was my smallest purchase, and where was it?", list(min((-a / 100, t) for _, t, a, _ in rows if a < 0))),
        ("How many transactions are in my database?", [len(rows)]),
        ("What was my account balance at the end of June 2025?", [[r for r in rows if r[0].month <= 6][-1][3] / 100]),
        ("How much would I save per year if I cancelled both the gym and Croak Mobile?",
         [(subs["Gator Gym"] + subs["Croak Mobile"]) * 12]),
        ("How much did I spend at Lily Pad Books and Cypress Cinema put together?",
         [out(lambda d, t: "lily pad" in t or "cinema" in t)]),
    ]


def right(answer, wanted):
    text = answer.replace(",", "")
    numbers = {round(float(n), 2) for n in re.findall(r"\d+(?:\.\d+)?", text)}
    for w in wanted:
        if w == "NONE":
            if not re.search(r"\b(no|not|never|didn't|did not|none|zero)\b", text, re.I):
                return False
        elif w == "GYMDATE":
            if not re.search(r"2025-12-01|dec\w* 1\b|\b1(st)? (of )?dec|12/0?1/|0?1/12/", text, re.I):
                return False
        elif isinstance(w, str):
            if w.lower() not in text.lower():
                return False
        elif round(float(w), 2) not in numbers:
            return False
    return True


def main():
    p = argparse.ArgumentParser()
    p.add_argument("model")
    p.add_argument("--only", help="question numbers, such as 1,4")
    p.add_argument("--file-it", action="store_true")
    p.add_argument("--context", type=int, default=16384)
    p.add_argument("--thinking", action="store_true", help="let the model think first (slower)")
    p.add_argument("--verbose", action="store_true")
    a = p.parse_args()
    work = Path(tempfile.mkdtemp(prefix="gator-quiz-"))
    tag = "gator-" + re.sub(r"\W+", "-", a.model)
    (work / "Modelfile").write_text(f"FROM {a.model}\nPARAMETER num_ctx {a.context}\nPARAMETER temperature 0\n")
    subprocess.run(["ollama", "create", tag, "-f", str(work / "Modelfile")], check=True, capture_output=True)
    (work / "agent").mkdir()
    (work / "agent" / "models.json").write_text(json.dumps({"providers": {"ollama": {
        "baseUrl": "http://localhost:11434/v1", "api": "openai-completions", "apiKey": "unused",
        "compat": {"supportsDeveloperRole": False, "supportsReasoningEffort": True},
        "models": [{"id": tag, "reasoning": True, "contextWindow": a.context, "maxTokens": 4096,
                    "thinkingLevelMap": {"off": "none"}}]}}}))
    bin_ = work / "bin"
    bin_.mkdir()
    tool = bin_ / "bsgator"
    tool.write_text(f'#!/bin/sh\nexec uv run -q --offline --project "{ROOT}" bsgator "$@"\n')
    tool.chmod(0o755)
    env = os.environ | {"PATH": f"{bin_}{os.pathsep}{os.environ['PATH']}", "BSGATOR_HOME": str(work / "home"),
                        "PI_CODING_AGENT_DIR": str(work / "agent"), "PI_OFFLINE": "1"}
    pile = work / "statements"
    rows, files = fake.pile(pile)
    if not a.file_it:
        for f in (files[0], files[-1]):
            subprocess.run([str(tool), "learn", str(pile / f), "--bank", BANK, "--currency", "USD"], env=env, check=True,
                           capture_output=True)
        subprocess.run([str(tool), "import", str(pile)], env=env, check=True, capture_output=True)
    prompt = subprocess.run([str(tool), "guide"], env=env, check=True, capture_output=True, encoding="utf-8").stdout + (
        "\nYou have one tool, bash, to run `bsgator` commands. Run a command before you answer; never guess. "
        "Then answer in one or two short sentences with the exact figures.\n")

    def ask(question):
        cmd = ["pi", "-p", "--no-session", "--offline", "--no-extensions", "--no-skills", "--no-context-files", "--no-mcp",
               "--no-prompt-templates", "--tools", "bash", "--system-prompt", prompt, "--provider", "ollama", "--model", tag,
               "--thinking", "low" if a.thinking else "off", "--mode", "json", question]
        if sys.platform == "darwin":
            cmd = ["sandbox-exec", "-p", SANDBOX, *cmd]
        start = time.time()
        try:
            r = subprocess.run(cmd, env=env, cwd=work, stdin=subprocess.DEVNULL, capture_output=True,
                               encoding="utf-8", timeout=600)
        except subprocess.TimeoutExpired:
            return "(took over 10 minutes)", 600, []
        answer, commands = "", []
        for line in r.stdout.splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("type") == "message_end" and e["message"].get("role") == "assistant":
                parts = e["message"]["content"]
                answer = "".join(c.get("text", "") for c in parts if c["type"] == "text") or answer
                commands += [json.dumps(c.get("arguments")) for c in parts if c["type"] == "toolCall"]
        return answer or r.stderr[-400:], time.time() - start, commands

    try:
        if a.file_it:
            answer, took, commands = ask(f'Please add all the statements in {pile} to my database. The bank is called '
                                         f'"{BANK}" and the money is in USD. Then check that nothing is missing.')
            r = subprocess.run([str(tool), "sql", "SELECT COUNT(*) FROM tx"], env=env, capture_output=True, text=True)
            ok = r.stdout.split()[2:3] == [str(len(rows))]
            print(f"{'PASS' if ok else 'FAIL'}  {took:.0f}s  filed the statements itself; {len(commands)} commands\n      {answer.strip()[:400]}")
            if a.verbose:
                print("\n".join("      $ " + c for c in commands))
            return 0 if ok else 1
        todo = [int(x) for x in a.only.split(",")] if a.only else range(1, 25)
        score, total = 0, 0.0
        for n in todo:
            q, wanted = questions(rows)[n - 1]
            answer, took, commands = ask(q)
            ok = right(answer, wanted)
            score, total = score + ok, total + took
            print(f"{'PASS' if ok else 'FAIL'}  {took:4.0f}s  {n}. {q}", flush=True)
            if a.verbose or not ok:
                print(f"      wanted {wanted}\n      said: {' '.join(answer.split())[:400]}")
                print("\n".join("      $ " + c[:300] for c in commands), flush=True)
        print(f"{a.model}: {score} of {len(todo)} right, {total / len(todo):.0f} seconds each")
        return 0 if score == len(todo) else 1
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
