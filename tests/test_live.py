"""The live version and the check on the lights, against test_path.py's make-believe chip. Run like test_radio.py."""
import test_path as p

import json
import os
import random
import sys

sys.modules["path"] = p.path  # test_path.py leaves a stand-in there
import live
import path
import radio_probe

t = p.t


class Clock(p.Clock):
    """As test_path.py's, for a loop that only waits 2 ms: a beacon every 102 ms, and an answer to each packet."""

    due = 0

    def sleep_ms(self, ms):
        p.Clock.now += ms
        if t.chip.listening and p.Clock.now >= Clock.due:
            Clock.due = p.Clock.now + 102
            t.chip.beacon()


live.time = Clock()
sent = []


class Udp:
    def sendto(self, data, to):
        sent.append(to)
        c = t.chip
        if c.listening and Clock.answers:
            noted = p.struct.unpack_from("<I", c.memory, 0x1008)[0]
            p.struct.pack_into("<BbBBI", c.memory, 0x1070 + 8 * (noted % 64), 0, -57 + random.randint(-1, 1), 48, 0x94, p.Clock.now * 1000 & 0xFFFFFFFF)
            p.struct.pack_into("<I", c.memory, 0x1008, noted + 1)
            c.notes = noted + 1


Clock.answers = False
udp = p.socket.socket
p.socket.socket = lambda *a: Udp() if a == (0, 0) else udp(*a)
live.time.localtime = lambda: (2026, 12, 31, 18, p.Clock.now // 60000 % 60, 0, 3, 365)
p.W.scan, p.W.isconnected = p.scan, lambda self: True
p.Chip.silent = False
t.Box.load_clock = lambda self: None
os.chdir(t.FOLDER)
if "devices.csv" in os.listdir():  # left by a test that was stopped
    os.remove("devices.csv")

# The clock and the page do the same sums: these came from core.js, given the same beacons
random.seed(5)
line, since = live.Path(), live.Since()
told = []
for i in range(600):
    line.add(since(4294000000 + i * 102400 & 0xFFFFFFFF), -50 - (i * 7919 % 5) - (i * 31 % 9 if 200 <= i < 400 else 0))
    if i in (150, 380, 590):
        told.append("%.3f %.3f %.3f" % (line.spread, line.quiet, line.chance))
assert told == ["1.414 1.593 0.060", "2.928 1.518 0.987", "1.414 1.489 0.088"], told
assert 61300 < line.now < 61400  # the chip's own count went back to 0 on the way

shapes = []
p.Chip.effect = 0
walking = False
p.shown.clear()


class Asks(p.Server):
    def __init__(self):
        self.asks = [b"GET /readings HTTP/1.1\r\n", b"GET /config.py HTTP/1.1\r\n", b"GET /stream HTTP/1.1\r\n", b"GET /stream HTTP/1.1\r\n", b"GET /here?x=1.25&y=3.4 HTTP/1.1\r\n", b"GET /here?x=no HTTP/1.1\r\n"]
        self.wait = 3000

    def accept(self):
        self.wait -= 1
        if self.wait > 0:
            raise OSError(11)
        return super().accept()


p.Server = Asks


def write(self, data):
    self.got += bytes(data)
    return len(data)


p.Client.write = write
p.Client.setsockopt = lambda self, *a: options.append(a)


def recv(self, n):
    """A browser's request, which comes in pieces."""
    asked = getattr(self, "rest", None)
    if random.random() < 0.8:
        raise OSError(11)  # not here yet
    if asked is None:
        asked = self.ask + b"User-Agent: " + b"x" * 900 + b"\r\n\r\n"
    self.rest = asked[n:]
    if not self.rest:
        drained.append(1)
    return asked[:n]


p.Client.recv = recv
p.socket.TCP_NODELAY = 64
options, drained = [], []


def go(work, name):
    del p.served[:]
    t.chip = sys.modules["radio"] = p.Chip()
    log = t.run(work, name)
    assert not t.chip.listening
    return log


# Someone walks for 20 seconds in every two minutes
beacon = p.Chip.beacon


def sometimes(self):
    p.shown[:] = ["Walk" if p.Clock.now // 1000 % 120 < 20 else "SIT"]
    beacon(self)


p.Chip.beacon, p.Chip.effect = sometimes, 3
log = go(lambda: live.run(minutes=12), "live.log")
print(log)
noticed = int(log.split("RESULT: ")[1].split()[0])
assert 5 <= noticed <= 9, noticed
answer = p.served[0][1].split(b"\r\n\r\n")[1]
answer = json.loads(answer)
assert b"Allow-Origin: *" in p.served[0][1] and [l["id"] for l in answer["lines"]] == ["main"] and len(answer["lines"][0]["readings"]) == 40 and b"404" in p.served[1][1]
assert ": here 1.25,3.40" in log and log.count("here") == 1

# A speaker as well, which only answers pings, and sometimes with something else
SPEAKER = b"\x02\0\0\0\0\x09"
pings = []


class Raw:
    def sendto(self, data, to):
        pings.append(to)
        c = t.chip
        assert to == ("10.0.0.9", 0) and c.memory[0x1018:0x101E] == SPEAKER
        for kind, speed in ((0x94, 48), (0x88, 4)):
            p.struct.pack_into("<BbBBI", c.memory, 0x1070 + 8 * (c.notes % 64), 1, -64 + random.randint(-3, 3), speed, kind, p.Clock.now * 1000 & 0xFFFFFFFF)
            c.notes += 1
        p.struct.pack_into("<I", c.memory, 0x1008, c.notes)


def both(self):
    """The same chip, for two devices."""
    p.struct.pack_into("<BbBBI", self.memory, 0x1070 + 8 * (self.notes % 64), 0, random.randint(-53, -47), 2, 0x80, p.Clock.now * 1000 & 0xFFFFFFFF)
    self.notes += 1
    p.struct.pack_into("<I", self.memory, 0x1008, self.notes)


p.Chip.notes, p.Chip.beacon = 0, both
Clock.answers = True
sock = p.socket.socket
p.socket.socket = lambda *a: Raw() if a == (0, 3, 1) else sock(*a)
with open("devices.csv", "w") as f:
    f.write("Speaker,02:00:00:00:00:09,10.0.0.9\n")
log = go(lambda: live.run(minutes=1), "live.log")
print(log)
streams = [got for ask, got in p.served if b"/stream" in ask]
assert len(streams) == 2 and min(map(len, streams)) > 60000  # a phone and a laptop at once
assert options[-1] == (6, 64, 1) and len(drained) >= len(p.served)
stream = streams[0].split(b"\r\n\r\n")[1].decode().split("\n")
assert stream.pop(0) == "#main,spk"
kinds = [sum(line[:1] == k for line in stream) for k in "mbs"]
print("streamed", kinds)
assert kinds[0] > 4000 and kinds[1] > 400 and kinds[2] > 400 and all(-67 <= int(line.split(",")[1]) <= -47 for line in stream if line)
answer = json.loads(p.served[0][1].split(b"\r\n\r\n")[1])
assert [l["id"] for l in answer["lines"]] == ["main", "spk"] and "Second line: Speaker" in log and " 0 pings" in log
assert len(pings) > 400
assert all(-67 <= v <= -61 for _, v in answer["lines"][1]["readings"])
os.remove("devices.csv")
log = go(live.rates, "rates.log")
print(log)
assert "RESULT: 200 a second" in log
Clock.answers = False
assert "RESULT: 0 a second" in go(live.rates, "rates.log")
p.Chip.beacon = sometimes
p.Chip.silent = True
assert "STOPPED: nothing from" in go(lambda: live.run(minutes=2), "live.log")
p.Chip.silent = False

p.Chip.effect = 0
said = [go(live.lights, "lights.log") for _ in range(4)]
print(said[0])
assert sum("RESULT: LIGHTS MATTER" in s for s in said) <= 1
rows = lambda: radio_probe._hw.rows


def glare(self):
    p.shown[:] = ["Walk" if sum(bin(r).count("1") for r in rows()[16:]) > 120 else "SIT"]
    beacon(self)


p.Chip.beacon, p.Chip.effect = glare, 1.5
log = go(live.lights, "lights.log")
assert "bright against dark" in log and "RESULT: LIGHTS MATTER" in log, log
print("ok")
