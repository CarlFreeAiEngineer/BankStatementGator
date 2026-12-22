#!/usr/bin/env python3
"""Talk about your money with an AI that runs on this computer.

    python3 local-ai/chat.py                 # chat, using qwen3.5:9b
    python3 local-ai/chat.py --model NAME    # another Ollama model
    python3 local-ai/chat.py "How much did I spend on coffee?"   # one question

Needs Ollama, pi, and the bsgator command; see local-ai/README.md. On a Mac the
AI runs in a sandbox that can reach the model on this computer and nothing
else, so it could not send your data away if it tried.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

SANDBOX = ('(version 1)(allow default)(deny network*)(allow network* (remote ip "localhost:11434"))'
           '(allow network* (local unix))')

p = argparse.ArgumentParser(description="Talk about your money with an AI that runs on this computer.")
p.add_argument("question", nargs="*")
p.add_argument("--model", default="qwen3.5:9b")
p.add_argument("--context", type=int, default=16384, help="how much the model can keep in mind (more needs more memory)")
p.add_argument("--fast", action="store_true", help="answer without thinking first: quicker, but wrong more often")
a = p.parse_args()

for need, where in (("ollama", "https://ollama.com/download"), ("pi", "https://pi.dev"), ("bsgator", "the README")):
    if not shutil.which(need):
        sys.exit(f"The {need} command was not found. Get it from {where}.")
home = Path(os.environ.get("BSGATOR_HOME", "~/BankStatementGator")).expanduser()
work = home / "local-ai"
work.mkdir(parents=True, exist_ok=True)
tag = "gator-" + re.sub(r"\W+", "-", a.model)
(work / "Modelfile").write_text(f"FROM {a.model}\nPARAMETER num_ctx {a.context}\nPARAMETER temperature 0\n", "utf-8")
if subprocess.run(["ollama", "show", a.model], capture_output=True).returncode:
    sys.exit(f"First download the model (this needs the internet once):  ollama pull {a.model}")
subprocess.run(["ollama", "create", tag, "-f", str(work / "Modelfile")], check=True, capture_output=True)
(work / "models.json").write_text(json.dumps({"providers": {"ollama": {
    "baseUrl": "http://localhost:11434/v1", "api": "openai-completions", "apiKey": "unused",
    "compat": {"supportsDeveloperRole": False, "supportsReasoningEffort": True},
    "models": [{"id": tag, "reasoning": True, "contextWindow": a.context, "maxTokens": 4096,
                "thinkingLevelMap": {"off": "none"}}]}}}), "utf-8")
guide = subprocess.run(["bsgator", "guide"], capture_output=True, encoding="utf-8", check=True).stdout
prompt = guide + ("\nYou have one tool, bash, to run `bsgator` commands. Run a command before you answer; never guess. "
                  "Then answer in one or two short sentences with the exact figures.\n")
cmd = ["pi", "--no-session", "--offline", "--no-extensions", "--no-skills", "--no-context-files", "--no-mcp",
       "--no-prompt-templates", "--tools", "bash", "--system-prompt", prompt, "--provider", "ollama", "--model", tag,
       "--thinking", "off" if a.fast else "low"]
if a.question:
    cmd += ["-p", " ".join(a.question)]
if sys.platform == "darwin":
    cmd = ["sandbox-exec", "-p", SANDBOX, *cmd]
else:
    print("Note: only on a Mac does this block the internet for the AI. Unplug it if you want to be sure.")
env = os.environ | {"PI_CODING_AGENT_DIR": str(work), "PI_OFFLINE": "1"}
sys.exit(subprocess.run(cmd, env=env, cwd=work, stdin=subprocess.DEVNULL if a.question else None).returncode)
