#!/usr/bin/env python3
"""Run BankStatementGator straight from a copy of this folder:

    python3 bsgator.py import my-statements

The first run sets up a private corner (.gator-env) in this folder and
downloads the PDF reader into it. That needs the internet once. After that it
works unplugged. Needs Python 3.11 or newer and nothing else. No Python?
Download the ready-made program instead; see README.md.
"""

import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENV = HERE / ".gator-env"
PYTHON = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
READY = ENV / "ready"

if sys.version_info < (3, 11):
    sys.exit("This needs Python 3.11 or newer, and this is " + sys.version.split()[0] + ".\n"
             "Easier: download the ready-made program. See README.md.")
if not READY.exists():
    print("First run: setting up. This needs the internet once.", file=sys.stderr)
    import venv

    venv.create(ENV, with_pip=True, clear=True)
    subprocess.run([str(PYTHON), "-m", "pip", "install", "-q", "--disable-pip-version-check", "-e", str(HERE)], check=True)
    READY.touch()
ME = f"{'py' if os.name == 'nt' else 'python3'} {sys.argv[0]}"
sys.exit(subprocess.run([str(PYTHON), "-m", "bankstatementgator.cli", *sys.argv[1:]],
                        env=os.environ | {"BSGATOR_ME": ME}).returncode)
