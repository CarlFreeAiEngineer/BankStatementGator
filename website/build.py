#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# ///
"""Build the try-it page into website/dist: the gator itself, plus a Python that runs inside a web page.

    uv run website/build.py            build it
    uv run website/build.py --serve    build it, then show it at http://localhost:8438/

Everything the page needs is put in that one folder, so the page never has to
fetch anything from anybody else, and its own rules forbid it to.
"""

import base64
import functools
import hashlib
import http.server
import io
import json
import shutil
import subprocess
import sys
import tarfile
import tomllib
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT, OUT = HERE.parent, HERE / "dist"
KEEP = ROOT / "build" / "website"
PYODIDE = "314.0.8"  # Python for web pages, https://pyodide.org
PYODIDE_SHA512 = "74Wq1kXOC+CCEzAfxuRAO701nAcCMLjf8NrwvWpu8S41dVMXwXmLQ05dYB+F4e46AdnGo0oq7YHSVUpHsoarLQ=="
FROM_PYODIDE = ["cryptography", "pillow", "charset-normalizer"]  # what the PDF reader needs, built for web pages
FROM_PYPI = ["pdfplumber", "pdfminer-six"]


def fetch(url, algorithm, wanted):
    """Download once, and refuse anything that is not exactly the file we expect."""
    path = KEEP / url.rsplit("/", 1)[1]
    if not path.exists():
        KEEP.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(url, timeout=120) as r:
            path.write_bytes(r.read())
    data = path.read_bytes()
    if hashlib.new(algorithm, data).hexdigest() != wanted:
        path.unlink()
        sys.exit(f"{url} is not the file we expected")
    return data


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "py").mkdir(parents=True)
    for name in ("index.html", "worker.js"):
        shutil.copy(HERE / name, OUT)
    shutil.copy(ROOT / "images" / "hero.jpg", OUT)

    tgz = fetch(f"https://registry.npmjs.org/pyodide/-/pyodide-{PYODIDE}.tgz", "sha512", base64.b64decode(PYODIDE_SHA512).hex())
    with tarfile.open(fileobj=io.BytesIO(tgz)) as tar:
        for name in ("pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"):
            (OUT / "py" / name).write_bytes(tar.extractfile(f"package/{name}").read())

    packages = json.loads((OUT / "py" / "pyodide-lock.json").read_text("utf-8"))["packages"]
    todo, done = list(FROM_PYODIDE), set()
    while todo:
        name = todo.pop()
        if name not in done:
            done.add(name)
            p = packages[name]
            todo += p["depends"]
            (OUT / "py" / p["file_name"]).write_bytes(
                fetch(f"https://cdn.jsdelivr.net/pyodide/v{PYODIDE}/full/{p['file_name']}", "sha256", p["sha256"]))

    wheels = []
    for p in tomllib.loads((ROOT / "uv.lock").read_text("utf-8"))["package"]:
        if p["name"] in FROM_PYPI:
            wheel = next(w for w in p["wheels"] if w["url"].endswith("-none-any.whl"))
            name = wheel["url"].rsplit("/", 1)[1]
            (OUT / "py" / name).write_bytes(fetch(wheel["url"], "sha256", wheel["hash"].removeprefix("sha256:")))
            wheels.append(name)
    subprocess.run(["uv", "build", "--wheel", "-q", "-o", str(OUT / "py"), str(ROOT)], check=True)
    wheels += [w.name for w in (OUT / "py").glob("bankstatementgator-*.whl")]
    (OUT / "py" / ".gitignore").unlink(missing_ok=True)
    if len(wheels) != len(FROM_PYPI) + 1:
        sys.exit(f"expected {len(FROM_PYPI) + 1} wheels, got {wheels}")
    size = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file())
    (OUT / "py" / "wheels.json").write_text(json.dumps({"packages": FROM_PYODIDE, "wheels": wheels}), "utf-8")
    print(f"Built {OUT}, {size / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
    if "--serve" in sys.argv:
        print("http://localhost:8438/")
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=OUT)
        handler.extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, ".mjs": "text/javascript", ".wasm": "application/wasm"}
        http.server.ThreadingHTTPServer(("127.0.0.1", 8438), handler).serve_forever()
