"""The spare Pico, against test_path.py's make-believe chip. Run like test_radio.py."""
import test_path as p

import json
import os
import random
import struct
import sys

sys.modules["path"] = p.path  # test_path.py leaves a stand-in there
import live
import spare

t = p.t


class Clock(p.Clock):
    due = 0

    def sleep_ms(self, ms):
        p.Clock.now += ms
        if t.chip.listening and p.Clock.now >= Clock.due:
            Clock.due = p.Clock.now + 102
            t.chip.beacon()


spare.time = live.time = Clock()
p.W.scan, p.W.isconnected = p.scan, lambda self: True
p.Chip.silent = False
os.chdir(t.FOLDER)
import machine
import network

lights = []


class Pin:
    OUT = 1

    def __init__(self, *a):
        pass

    value = lambda self, v: lights.append(v)


machine.Pin = Pin
network.hostname = lambda name: None
button = [False]
sys.modules["rp2"] = t.Module(bootsel_button=lambda: button[0])


def both(self):
    """A beacon, and the speaker's answer to the box's ping."""
    for who, level, speed, kind in ((0, -50, 2, 0x80), (1, -64, 48, 0x94)):
        struct.pack_into("<BbBBI", self.memory, 0x1070 + 8 * (self.notes % 64), who, level + random.randint(-3, 3), speed, kind, p.Clock.now * 1000 & 0xFFFFFFFF)
        self.notes += 1
    struct.pack_into("<I", self.memory, 0x1008, self.notes)


p.Chip.notes, p.Chip.beacon = 0, both


class Asks(p.Server):
    def __init__(self):
        self.asks, self.wait = [b"GET /readings HTTP/1.1\r\n\r\n", b"GET /stream HTTP/1.1\r\n\r\n"], 1500

    def accept(self):
        self.wait -= 1
        if self.wait > 0:
            raise OSError(11)
        return super().accept()


p.Server = Asks
relayed = []


class Relay:  # test_live.py covers the real one
    def __init__(self, lines):
        assert [line.name for line in lines] == ["pico", "spkpico"]

    def send(self, new, now):
        relayed.append(new)

    def close(self):
        pass


live.Relay = Relay


def write(self, data):
    self.got += bytes(data)
    return len(data)


p.Client.write = write
p.Client.setsockopt = lambda self, *a: None
p.socket.TCP_NODELAY = 64
with open("devices.csv", "w") as f:
    f.write("Speaker,02:00:00:00:00:09,10.0.0.9\n")


def go(turns):
    open("boot.py", "w").close()
    del p.served[:], lights[:]
    t.chip = sys.modules["radio"] = p.Chip()
    before = len(t.resets)
    spare.run(turns)
    assert len(t.resets) == before + 1 and not t.chip.listening


go(15000)
answer = json.loads(p.served[0][1].split(b"\r\n\r\n")[1])
assert [l["id"] for l in answer["lines"]] == ["pico", "spkpico"] and all(len(l["readings"]) == 40 for l in answer["lines"])
assert p.served[1][1].split(b"\r\n\r\n")[1].startswith(b"#pico,spkpico\nb")
assert len(lights) > 30 and lights[-1] == 0 and "boot.py" in os.listdir()
button[0] = True
go(15000)
assert "boot.py" not in os.listdir()
button[0] = False
p.Chip.beacon = lambda self: None
go(None)
with open("spare.log") as f:
    assert "nothing from the Wi-Fi box" in f.read()
assert "boot.py" in os.listdir()  # so it tries again
os.remove("boot.py")
os.remove("devices.csv")
assert "".join(relayed).count("b") > 10
print("ok")
