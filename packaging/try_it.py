"""Run a finished program through the whole demo and check the count.

    python packaging/try_it.py dist/bsgator-mac-arm64
"""

import subprocess
import sys
import tempfile
from pathlib import Path

program = sys.argv[1:]
program[-1] = str(Path(program[-1]).resolve())
with tempfile.TemporaryDirectory() as tmp:
    pile, bank = Path(tmp) / "swamp", ["--bank", "First Bank of the Swamp", "--currency", "USD"]

    def run(*args):
        r = subprocess.run([*program, "--home", str(Path(tmp) / "home"), *map(str, args)], capture_output=True,
                           encoding="utf-8")
        assert r.returncode == 0, r.stdout + r.stderr
        return r.stdout

    run("demo", pile)
    run("learn", pile / "statement-jan-to-may.pdf", *bank)
    run("learn", pile / "export-final-FINAL.csv", *bank)
    run("import", pile)
    out = run("check")
    assert "678 transactions" in out and "no holes" in out, out
    run("guide"), run("recipe-help"), run("formats"), run("report")
print("The gator works.")
