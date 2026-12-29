"""Runs the real code.py against pretend hardware and a pretend internet.

    python tests/test_device.py
Needs: pip install adafruit-blinka-displayio adafruit-circuitpython-display-text \
                   adafruit-circuitpython-requests
"""

import http.server
import json
import os
import pathlib
import runpy
import socket
import ssl
import sys
import threading
import time
import types

os.environ["BLINKA_OS_AGNOSTIC"] = "1"
DEVICE = pathlib.Path(__file__).parent.parent / "device"
sys.path.insert(0, str(DEVICE))

from test_core import LONDON, NEW_YORK, item, reply  # noqa: E402

log = {"planes": 0, "say": []}


class Internet(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def answer(self, status, body):
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/callsign"):
            return self.answer(200, json.dumps(reply(LONDON, NEW_YORK)).encode())
        log["planes"] += 1
        if log["planes"] == 2:
            return self.answer(200, b"")  # adsb.fi really does this now and then
        if log["planes"] == 3:
            return self.answer(429, b"slow down")
        planes = [item(hex="a%d" % n, lat=51.48 + n / 50) for n in range(40)]
        self.answer(200, json.dumps({"ac": planes}).encode())

    def do_POST(self):
        assert self.path == "/api" and self.headers["Content-Type"] == "application/json"
        log["say"].append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.answer(200, b"{}")


def fake(name, **contents):
    module = types.ModuleType(name)
    module.__dict__.update(contents)
    sys.modules[name] = module
    return module


class Stop(Exception):
    pass


def run():
    http.server.ThreadingHTTPServer.handle_error = lambda *_: None
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Internet)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    address = "127.0.0.1:%d" % server.server_port

    import radar_net
    radar_net.PLANES_URL = "http://" + address + "/planes/%.4f/%.4f/%d"
    radar_net.ROUTE_URL = "http://" + address + "/callsign/%s"
    radar_net.RadarNet.__init__.__defaults__ = ("", radar_net.PLANES_URL, radar_net.ROUTE_URL)

    clock = {"ns": 10**9}
    state = {"refreshes": 0, "switch": True, "root": None}

    class Display:
        root_group = None

        def refresh(self):
            state["refreshes"] += 1
            state["root"] = self.root_group
            clock["ns"] += 80_000_000  # pretend each frame takes 80 ms
            if state["refreshes"] == 500:
                state["switch"] = False
            if state["refreshes"] == 1200:
                raise Stop()

    class Pin:
        def __init__(self, _):
            pass

        def switch_to_input(self, pull):
            pass

        @property
        def value(self):
            return state["switch"]

    def reset():
        raise AssertionError("should not have restarted")

    fake("board", **{"GP%d" % n: n for n in range(23)})
    fake("digitalio", DigitalInOut=Pin, Pull=types.SimpleNamespace(UP=1))
    fake("picodvi", Framebuffer=lambda *a, **k: None)
    fake("framebufferio", FramebufferDisplay=lambda fb, auto_refresh: Display())
    fake("microcontroller", reset=reset)
    fake("wifi", radio=types.SimpleNamespace(connected=True, hostname=""))
    import displayio
    displayio.release_displays = lambda: None
    import gc
    gc.mem_free = lambda: 0
    import adafruit_connection_manager
    adafruit_connection_manager.get_radio_socketpool = lambda _: socket
    adafruit_connection_manager.get_radio_ssl_context = lambda _: ssl.create_default_context()
    time.monotonic_ns = lambda: clock["ns"]
    os.environ.update(CIRCUITPY_WIFI_SSID="x", RADAR_LATITUDE="51.47",
                      RADAR_LONGITUDE="-0.45", LEDBOX_HOST=address)
    try:
        runpy.run_path(str(DEVICE / "code.py"), run_name="__main__")
    except Stop:
        pass
    return state


state = run()
assert log["planes"] >= 6, log
assert log["say"] == [{"say": "BA117 London to New York, Boeing 777-300ER, 4,725 ft"}], log
assert state["root"] is not None
texts = [getattr(part, "text", "") for part in state["root"]]
assert "BA117" in texts and "London\n to\nNew York" in texts, texts
assert "NO SIGNAL" not in texts
assert any("8nm radius" in t for t in texts), texts
print("ok: code.py ran", state["refreshes"], "frames,", log["planes"], "downloads")
