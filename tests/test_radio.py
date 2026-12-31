"""The Wi-Fi chip test against a make-believe chip. Run with a Unix build of MicroPython,
from the top folder:

    micropython tests/test_radio.py
"""
import os
import sys

here = os.getcwd()  # the test moves elsewhere, for the files it writes
sys.path[:0] = [here, here + "/tests", here + "/native/radio"]
import random
import struct
import time

import radio_probe
from fake import FakeHardware
from ledbox.display import WIDTH
from ledbox.font import render
from radio_probe import PORTS, changes, cores

EROM = 0x18109000
D11 = 0x18001000
FOLDER = "/tmp/ledbox-radio"


class Chip:
    """Table 30 from entry 64, register 0x123 and shared memory 0x840 change with packets."""

    list = (
        0x4BF80001, 0x2A004201, 0x18000005, 0x180010C5,  # chipcommon, and its wrapper
        0x4BF81201, 0x22084411, 0x00000003, 0x18001005, 0x181010C5,
        0x4BF82901, 0x1C004201, 0x1800203D, 0x00002000, 0x181020C5, 0xF,
    )

    def __init__(self):
        self.packets = 0
        self.busy = 0.1
        self.dead_after = None

    def read(self, at, size):
        if at == 0x180000FC:
            return EROM
        if at == 0x18000000:
            return 0x1545A9AF
        if at == D11 + 0x3E0:
            assert size == 2
            return 0xDC00
        return self.list[(at - EROM) // 4]

    def interrupted(self):
        return random.random() < self.busy

    def phy(self, d11, reg):
        assert d11 == D11 and 0 <= reg < 0x1000
        if random.random() < self.busy / 100:
            return None
        return self.packets & 0xFFFF if reg == 0x123 else reg

    def table(self, d11, ports, number, first, out):
        assert d11 == D11 and ports == PORTS and first + len(out) // 4 <= 1024
        if self.interrupted() or self.dead_after is not None and self.packets > self.dead_after:
            return False
        for i in range(len(out) // 4):
            live = number == 30 and 64 <= first + i < 128
            struct.pack_into("<I", out, i * 4, self.packets if live else number << 10 | first + i)
        return True

    def shm(self, d11, first, out):
        assert d11 == D11 and first % 4 == 0
        if self.interrupted():
            return False
        for i in range(0, len(out), 4):
            struct.pack_into("<I", out, i, self.packets if first + i == 0x840 else 7)
        return True


class Module:
    def __init__(self, **names):
        for name, value in names.items():
            setattr(self, name, value)


class Wlan:
    PM_NONE = 0
    good = True

    def __init__(self, itf):
        pass

    def active(self, on):
        pass

    def isconnected(self):
        return True

    def config(self, pm):
        assert pm == self.PM_NONE

    def ifconfig(self):
        return ("192.168.1.2", "255.255.255.0", "192.168.1.1", "192.168.1.1")

    def status(self, what):
        assert what == "rssi"
        return random.randint(-55, -50) if Wlan.good else 0


class Socket:
    def sendto(self, data, to):
        chip.packets += 1


class Counter:
    """Stands in for the display's interrupt."""

    running = True

    def __getitem__(self, i):
        return time.ticks_us() if Counter.running else 0


class Clock:
    """`time`, with the long waits cut short."""

    def __getattr__(self, name):
        return getattr(time, name)

    def sleep_ms(self, ms):
        time.sleep_ms(ms if ms < 40 else 40)

    def sleep(self, s):
        pass


class Box(FakeHardware):
    pass


resets = []
hw = Module(Hardware=Box, _state=Counter())
sys.modules["machine"] = Module(reset=lambda: resets.append(1))
sys.modules["network"] = Module(WLAN=Wlan, STA_IF=0)
sys.modules["ledbox.hw"] = hw
import ledbox

ledbox.hw = hw
sys.modules["socket"] = Module(
    AF_INET=0, SOCK_DGRAM=0, socket=lambda *a: Socket(), getaddrinfo=lambda host, port: [(0, 0, 0, "", (host, port))]
)
radio_probe.time = Clock()
radio_probe.PHASES = (("SIT", 2), ("Walk", 2))
try:
    os.mkdir(FOLDER)
except OSError:
    pass
os.chdir(FOLDER)


def run(work, name):
    """The log, after a run of the real thing on a new chip."""
    before = len(resets)
    work()
    assert len(resets) == before + 1
    assert radio_probe._hw is not None  # or the display would stop at the next collection
    assert any(radio_probe._hw.rows)
    with open(name) as f:
        return f.read()


# Every part's own registers are found, and not the wrappers that come after them
assert cores(Chip().read) == [(0x800, 0x18000000), (0x812, D11), (0x829, 0x18002000)]
assert cores(lambda at, size: 0xFFFFFFFF) == []
assert changes([(1, 2, 3), (1, 5, 3), (1, 2, 4)]) == [1, 2]
for word in ("WIFI", "WAIT", "SET", "SIT", "Walk", "END", "BAD"):
    assert len(render(word)) <= WIDTH, word

# The survey finds what changes, wherever it is, and nothing else
chip = sys.modules["radio"] = Chip()
log = run(radio_probe.survey, "survey.log")
found = [line.split(":")[0] for line in log.split("\n") if line.split(" ")[0] in ("reg", "shm", "table")]
assert found == ["reg 0 123", "shm 0 840"] + ["table 30 %x" % i for i in range(64, 128)], found
assert "RESULT" in log
assert os.stat("survey.map")[6] == 64 * 1024 * 4
with open("survey.map", "rb") as f:
    f.seek((5 * 1024 + 9) * 4)
    assert struct.unpack("<I", f.read(4))[0] == 5 << 10 | 9

# The first firmware with `radio` couldn't read shared memory
chip = sys.modules["radio"] = Module(read=chip.read, phy=chip.phy, table=chip.table)
chip.packets = 0
log = run(radio_probe.survey, "survey.log")
assert "RESULT" in log and "too old" in log and "shm 0" not in log

# The walk records what it's told to
chip = sys.modules["radio"] = Chip()
sources = [("table", 30, 64, 64), ("reg", 0, 0x120, 8), ("shm", 0, 0x840, 2)]
log = run(lambda: radio_probe.walk(sources), "walk.log")
assert "RESULT" in log and "SIT: strength -5" in log and "Walk: strength -5" in log, log
with open("walk.bin", "rb") as f:
    data = f.read()
at, seen = 0, set()
while at < len(data):
    phase, which, ms = struct.unpack_from("<BBI", data, at)
    at += 6 + {0: 256, 1: 16, 2: 8, 255: 1}[which]
    seen.add((phase, which))
assert at == len(data)
assert seen == {(p, w) for p in (0, 1) for w in (0, 1, 2, 255)}

# It stops, and says so, rather than record nothing


def stopped(why):
    global chip
    chip = sys.modules["radio"] = Chip()
    log = run(lambda: radio_probe.walk([("table", 30, 0, 64)]), "walk.log")
    assert "STOPPED: " + why in log and "RESULT" not in log, log


Wlan.good = False
stopped("signal strength can't be read")
Wlan.good = True
Counter.running = False
stopped("the display isn't running")
Counter.running = True
real, Chip.table = Chip.table, lambda *a: False
stopped("can't read")
Chip.table = lambda self, *a: self.packets < 52 and real(self, *a)  # fails once under way
stopped("too few readings")

print("ok")
