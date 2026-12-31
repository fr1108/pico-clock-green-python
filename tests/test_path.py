"""The walk through one signal's path, against a make-believe chip. Run like test_radio.py."""
import os
import random
import struct
import sys

here = os.getcwd()
sys.path[:0] = [here + "/tests", here + "/native/radio"]
import test_radio as t  # which also runs its own tests

import network

import listen
import path
import radio_probe
from ledbox import settings

t.Chip.table = t.real
MAC = b"\xa4\xb1\xc2\x03\x04\x05"
joins = []


class Clock:
    """`time`, running fast: a 20 ms wait is one beacon."""

    now = 0xFFFFF

    def ticks_ms(self):
        return Clock.now

    def ticks_diff(self, a, b):
        return a - b

    def sleep_ms(self, ms):
        Clock.now += 100 if ms == 20 else ms
        if ms == 20 and t.chip.listening:
            t.chip.beacon()

    def sleep(self, s):
        Clock.now += 1000 * s


class Chip(t.Chip):
    effect = 3
    silent = False

    def __init__(self):
        super().__init__()
        self.memory = bytearray(0x1280)
        struct.pack_into("<I", self.memory, 0x1000, listen.MAGIC)
        self.listening = False
        self.drift = 0

    def write(self, at, data):
        self.memory[at:at + len(data)] = data

    def copy(self, at, out):
        out[:] = self.memory[at:at + len(out)]

    def beacon(self):
        if self.silent:
            return
        self.drift += random.randint(-1, 1) / 10
        wobble = 1.5 + (self.effect if shown[-1:] == ["Walk"] else 0)
        _, heard, noted, n = struct.unpack_from("<4I", self.memory, 0x1000)
        assert n == 1 and self.memory[0x1010:0x1016] == MAC
        strength = max(-90, min(-20, int(-55 + self.drift + (random.random() - random.random()) * wobble * 2.4)))
        struct.pack_into("<BbBBI", self.memory, 0x1070 + 8 * (noted % 64), 0, strength, 2, 0x80, Clock.now * 1000 & 0xFFFFFFFF)
        struct.pack_into("<2I", self.memory, 0x1004, heard + 1, noted + 1)


W = network.WLAN
network.hostname = lambda name: None
W.scan = lambda self: [(b"next door", b"123456", 5, -30, 0, 0), (settings.WIFI_NAME.encode(), b"\0\1\2\3\4\5", 1, -89, 0, 0),
                       (settings.WIFI_NAME.encode(), MAC, 5, -50, 0, 0)]
W.ioctl = lambda self, cmd, buf: setattr(t.chip, "listening", buf[0] == 1)
scan = W.scan
W.disconnect = lambda self: None
W.connect = lambda self, name, key, bssid=None: joins.append(bssid)
path.time = listen.time = Clock()
shown = []
real_probe = radio_probe.Probe


def watched(radio, strength, nudge, show, log, feed):
    return real_probe(radio, strength, nudge, lambda word: (shown.append(word), show(word)), log, feed)


radio_probe.Probe = watched
stopped = []
t.Box._timer = t.Module(deinit=lambda: stopped.append(1))


class Server:
    """Someone asks for something silly, then for both files."""

    def __init__(self):
        self.asks = [b"GET /config.py HTTP/1.1\r\n", b"", b"GET /path.log HTTP/1.1\r\n", b"GET /path.csv HTTP/1.1\r\n"]

    def __getattr__(self, name):
        return lambda *a: None

    def accept(self):
        if not self.asks:
            raise OSError(110)
        return Client(self.asks.pop(0)), None


class Client:
    def __init__(self, ask):
        self.ask, self.got = ask, b""

    def settimeout(self, s):
        pass

    def recv(self, n):
        return self.ask

    def write(self, data):
        self.got += bytes(data)

    def close(self):
        served.append((self.ask, self.got))


served = []
import socket

plain = socket.socket
socket.SOCK_STREAM, socket.SOL_SOCKET, socket.SO_REUSEADDR = 1, 1, 1
socket.socket = lambda *a: Server() if a == (0, 1) else plain(*a)
os.chdir(t.FOLDER)


def run():
    del shown[:], served[:]
    t.chip = sys.modules["radio"] = Chip()
    with open("boot.py", "w") as f:
        f.write("")
    with open("path.box", "w") as f:
        f.write("a4:b1:c2:03:04:05\n")
    log = t.run(path.run, "path.log")
    assert "boot.py" not in os.listdir()
    assert not t.chip.listening and stopped and not stopped.clear()
    return log


log = run()
print(log)
assert "RESULT: it noticed someone walking" in log and joins[-1] == MAC, log
assert shown == ["SET"] + ["SIT", "Walk", "Walk", "SIT"] * 3 + ["YES"], shown
assert b"404" in served[0][1] and b"RESULT: it noticed" in served[2][1] and len(served[3][1]) > 10000
assert os.stat("path.csv")[6] > 10000
Chip.effect = 0
wrong = sum("RESULT: it noticed" in run() for _ in range(6))
assert wrong <= 1, wrong
Chip.silent = True
assert "STOPPED: only 0 beacons" in run() and shown[-1] == "BAD"
W.scan = lambda self: scan(self)[:2]  # the router is there, but not the right box
joined = len(joins)
assert "can't find the Wi-Fi box" in run() and shown == ["BAD"] and len(joins) == joined
W.scan = scan
W.isconnected = lambda self: joins[-1:] == [None]  # only the router lets it in
W.status = lambda self, what=None: -50 if what else -1
assert "can't join the Wi-Fi box" in run() and shown == ["BAD"], shown

joined = len(joins)
W.isconnected = lambda self: len(joins) >= joined + 3  # it gets in at the third try
Chip.silent = False
assert "RESULT" in run() and len(joins) == joined + 3
W.isconnected = lambda self: True

# Something that only grows, such as drift, isn't someone walking: neither order wins every round
growing = [[1 + i / 10] * 9 for i in range(12)]
assert path.verdict(growing)[0] == 3 and not path.verdict(growing)[2]
m = path.Movement(20)
for i, v in enumerate((-50, -53, -51, -58, -50, -49, -50, -51, -50, -52)):
    m.add(3000 + 100 * i, v)
m.add(100, -90)  # still sitting down
assert len(m.spreads()) == 1 and abs(m.spreads()[0] - radio_probe.spread((-50, -53, -51, -58, -50, -49, -50, -51, -50, -52))[1]) < 1e-3

# Three starts at most, in case the power keeps going
with open(here + "/native/radio/path_boot.py") as f:
    boot = f.read()
starts = []
sys.modules["path"] = t.Module(run=lambda: starts.append(1))
open("boot.py", "w").close()
for _ in range(4):
    exec(boot, {})
assert len(starts) == 3 and "boot.py" not in os.listdir() and "path.starts" not in os.listdir()
print("ok")
