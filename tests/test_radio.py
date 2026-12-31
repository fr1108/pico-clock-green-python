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
from radio_probe import changes, cores

EROM = 0x18109000
D11 = 0x18001000
FOLDER = "/tmp/ledbox-radio"


class Chip:
    """Table 0x30 from entry 64, and register 0x123, change with packets."""

    list = (
        0x4BF80001, 0x2A004201, 0x18000005, 0x180010C5,  # chipcommon, and its wrapper
        0x4BF81201, 0x22084411, 0x00000003, 0x18001005, 0x181010C5,
        0x4BF82901, 0x1C004201, 0x1800203D, 0x00002000, 0x181020C5, 0xF,
    )

    def __init__(self):
        self.packets = 0
        self.busy = 0.1
        self.stuck = False
        self.dead_after = None
        self.closed = ()  # tables that never open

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

    def state(self, d11):
        return True, 2

    def table(self, d11, number, first, out):
        assert d11 == D11 and number < 64 and number not in (0x1F, 0x20, 0x21) and first + len(out) // 4 <= 1024
        if number in self.closed or self.interrupted() or self.dead_after is not None and self.packets > self.dead_after:
            return False
        for i in range(len(out) // 4):
            if number in (0x3A, 0x3B):  # one that isn't there, and one that's really another
                struct.pack_into("<I", out, i * 4, 0 if number == 0x3A else 3 << 10 | first + i)
                continue
            live = number == 0x30 and 64 <= first + i < 128
            struct.pack_into("<I", out, i * 4, self.packets if live else (0 if self.stuck else number << 10) | first + i)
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
    dead = False

    def sendto(self, data, to):
        if Socket.dead and chip.packets > 60:
            raise OSError(110)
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


class Dog:
    def __init__(self, timeout):
        assert timeout <= 8388  # the longest a Pico W allows

    def feed(self):
        pass


class Box(FakeHardware):
    pass


resets = []
hw = Module(Hardware=Box, _state=Counter())
sys.modules["machine"] = Module(reset=lambda: resets.append(1), WDT=Dog)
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
found = [line.split(":")[0] for line in log.split("\n") if line.split(" ")[0] == "table"]
assert found == ["table 30 %x" % i for i in range(64, 128)], found
assert "RESULT: survey finished, and every table it tried was read" in log
assert "read in full: 61 of 64" in log and "NOT TRIED, or not finished: 1f 20 21\n" in log, log
assert "so may not exist: 3a\n" in log and "so may not exist: 3b=3\n" in log, log
assert os.stat("survey.map")[6] == 64 * 256 * 4
with open("survey.map", "rb") as f:
    f.seek((5 * 256 + 9) * 4)
    assert struct.unpack("<I", f.read(4))[0] == 5 << 10 | 9

# A table that can't be read is never passed off as one where nothing changes
chip = sys.modules["radio"] = Chip()
chip.closed = (0x30, 0x3F)
log = run(radio_probe.survey, "survey.log")
assert "RESULT: survey finished, but 8 blocks weren't read properly" in log, log
assert "read in full: 59 of 64" in log and "): 30 from" not in log
assert "NOT READ, looks that worked out of 6: 30 from 0 (0), 30 from 40 (0)" in log and "3f from c0 (0)\n" in log, log
assert "NOT TRIED, or not finished: 1f 20 21\n" in log
with open("survey.map", "rb") as f:
    f.seek(0x30 * 256 * 4)
    assert struct.unpack("<I", f.read(4))[0] == radio_probe.UNREAD
assert os.stat("survey.map")[6] == 64 * 256 * 4
chip = sys.modules["radio"] = Chip()
chip.closed = range(3, 64)
log = run(radio_probe.survey, "survey.log")
assert "STOPPED: only 3 of tables 0 to 8 could be read" in log and "RESULT" not in log, log
assert "3 from 0 (0)" in log and "not finished: 9 a b" in log, log

# It notices if it isn't choosing between tables after all, which is what went wrong at first
chip = sys.modules["radio"] = Chip()
chip.stuck = True
log = run(radio_probe.survey, "survey.log")
assert "STOPPED: the tables all look the same" in log and "RESULT" not in log, log

# It stops soon after the Wi-Fi does
Socket.dead = True
chip = sys.modules["radio"] = Chip()
log = run(radio_probe.survey, "survey.log")
assert "STOPPED: can't send" in log and chip.packets < 70, log
Socket.dead = False

# The walk records what it's told to
chip = sys.modules["radio"] = Chip()
sources = [("table", 0x30, 64, 64), ("reg", 0, 0x120, 8)]
log = run(lambda: radio_probe.walk(sources), "walk.log")
assert "RESULT" in log and "SIT: strength -5" in log and "Walk: strength -5" in log, log
with open("walk.bin", "rb") as f:
    data = f.read()
at, seen = 0, set()
while at < len(data):
    phase, which, ms = struct.unpack_from("<BBI", data, at)
    at += 6 + {0: 256, 1: 16, 255: 1}[which]
    seen.add((phase, which))
assert at == len(data)
assert seen == {(p, w) for p in (0, 1) for w in (0, 1, 255)}

# It stops, and says so, rather than record nothing


def stopped(why, source=("table", 0x30, 0, 64)):
    global chip
    chip = sys.modules["radio"] = Chip()
    log = run(lambda: radio_probe.walk([source]), "walk.log")
    assert "STOPPED: " + why in log and "RESULT" not in log, log


Wlan.good = False
stopped("signal strength can't be read")
Wlan.good = True
Counter.running = False
stopped("the display isn't running")
Counter.running = True
real, Chip.table = Chip.table, lambda *a: False
stopped("can't read")
stopped("register b10", ("reg", 0, 0xB10, 1))
Chip.table = lambda self, *a: self.packets < 52 and real(self, *a)  # fails once under way
stopped("too few readings")

print("ok")
