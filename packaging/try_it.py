"""Run a finished program through the whole demo and check the count.

    python packaging/try_it.py dist/bsgator-mac-arm64
"""

import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from bankstatementgator import fake  # noqa: E402  (pretend statements; needs nothing installed)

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
    run("import", pile, *bank)
    out = run("check")
    assert "678 transactions" in out and "no holes" in out, out
    run("guide"), run("recipe-help"), run("formats"), run("report"), run("links")
    out = run("categories")
    assert "| coffee |" in out and "| fuel |" in out, out
    run("sort", "Mudbank Coffee", "--as", "swamp treats")
    out = run("categories")
    assert "| swamp treats |" in out and "| coffee |" not in out, out
    fake.write_ofx(Path(tmp) / "a.qfx", [("CHECKING", "12345678", list(enumerate(fake.ledger())))])
    run("--home", Path(tmp) / "home2", "import", Path(tmp) / "a.qfx", "--bank", "First Bank of the Swamp")
print("The gator works.")
