#!/usr/bin/env python3
"""Builds the browser simulator, then open it with a local web server:

    pip install ziglang
    python tools/simulator/build.py out
    python -m http.server -d out
"""
import json
import shutil
import subprocess
import sys
from base64 import b64encode
from pathlib import Path
from urllib.request import urlopen

RUNTIME = "https://cdn.jsdelivr.net/npm/@micropython/micropython-webassembly-pyscript@1.29.0-6/"

here = Path(__file__).resolve().parent
top = here.parent.parent
out = Path(sys.argv[1] if len(sys.argv) > 1 else "out")
out.mkdir(parents=True, exist_ok=True)

files = {f"ledbox/{p.name}": p.read_text() for p in sorted((top / "ledbox").glob("*.py"))}
for name in ("sim.py", "llm.py"):
    files[name] = (here / name).read_text()
(out / "firmware.json").write_text(json.dumps(files))
for name in ("index.html", "gallery.html", "ghost.html", "changes.html", "clock.html", "faces.html", "sample.json"):
    shutil.copy(here / name, out / name)
native = top / "native" / "llm"
# As JSON, because some web hosts won't serve a .bin to everyone.
(out / "model.json").write_text(json.dumps(b64encode((native / "model.bin").read_bytes()).decode()))
# Zig is a C compiler that can target browsers: pip install ziglang
subprocess.run([
    sys.executable, "-m", "ziglang", "cc", "-target", "wasm32-wasi", "-mexec-model=reactor", "-O3", "-s",
    f"-I{native}", str(native / "engine.c"), str(here / "wasm.c"), "-o", str(out / "llm.wasm"),
], check=True)
for name in ("micropython.mjs", "micropython.wasm"):
    if not (out / name).exists():
        with urlopen(RUNTIME + name) as r:
            (out / name).write_bytes(r.read())
print("Built", out)
