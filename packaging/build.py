"""Build the one-file program for the computer this runs on: dist/bsgator-<system>.

    uv run --with pyinstaller python packaging/build.py
"""

import platform
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
system = {"Darwin": "mac", "Windows": "windows", "Linux": "linux"}[platform.system()]
chip = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"
name = f"bsgator-{system}-{chip}"
subprocess.run([sys.executable, "-m", "PyInstaller", "--onefile", "--clean", "--noconfirm", "--log-level", "WARN",
                "--name", name, "--collect-data", "bankstatementgator", "--collect-data", "pdfminer",
                "--specpath", str(root / "build"), "--workpath", str(root / "build"), "--distpath", str(root / "dist"),
                str(root / "packaging" / "entry.py")], check=True)
print(name)
