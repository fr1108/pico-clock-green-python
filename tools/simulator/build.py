#!/usr/bin/env python3
"""Builds the browser simulator, then open it with a local web server:

    python tools/simulator/build.py out
    python -m http.server -d out
"""
import json
import shutil
import sys
from pathlib import Path
from urllib.request import urlopen

RUNTIME = "https://cdn.jsdelivr.net/npm/@micropython/micropython-webassembly-pyscript@1.29.0-6/"

here = Path(__file__).resolve().parent
top = here.parent.parent
out = Path(sys.argv[1] if len(sys.argv) > 1 else "out")
out.mkdir(parents=True, exist_ok=True)

files = {f"ledbox/{p.name}": p.read_text() for p in sorted((top / "ledbox").glob("*.py"))}
files["sim.py"] = (here / "sim.py").read_text()
(out / "firmware.json").write_text(json.dumps(files))
for name in ("index.html", "sample.json"):
    shutil.copy(here / name, out / name)
for name in ("micropython.mjs", "micropython.wasm"):
    if not (out / name).exists():
        with urlopen(RUNTIME + name) as r:
            (out / name).write_bytes(r.read())
print("Built", out)
