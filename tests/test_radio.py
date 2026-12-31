"""The Wi-Fi chip test against a make-believe chip. Run with a Unix build of MicroPython,
from the top folder:

    micropython tests/test_radio.py
"""
import sys

sys.path[:0] = [".", "tests", "native/radio"]
import io
import math
import random
import struct

import radio_probe
from fake import FakeHardware
from radio_probe import LCN, compare, cores

EROM = 0x18109000
D11 = 0x18001000


class FakeChip:
    """An LCN-style PHY with fixed tables and, if asked, a channel estimate in table 30."""

    def __init__(self, estimate=True, kind=12, busy=0):
        self.estimate, self.kind, self.busy = estimate, kind, busy
        self.packets = 0
        self.strength = -50
        self.shown = []
        self.list = (
            0x4BF80001, 0x2A004201, 0x18000005, 0x180010C5,  # chipcommon, and its wrapper
            0x4BF81201, 0x22084411, 0x00000003, 0x18001005, 0x181010C5,
            0x4BF82901, 0x1C004201, 0x1800203D, 0x00002000, 0x181020C5, 0xF,
        )

    def read(self, at, size):
        if at == 0x180000FC:
            return EROM
        if at == 0x18000000:
            return 0x1545A9AF
        if at == D11 + 0x3E0:
            assert size == 2
            return self.kind << 8 | 1
        return self.list[(at - EROM) // 4]

    def phy(self, d11, reg):
        assert d11 == D11
        return reg * 7 & 0xFFFF

    def entry(self, number, i):
        if self.estimate and number == 30:
            if 27 <= i <= 37 or i == 0:
                return 0
            a = i / 9 + self.packets
            return (int(900 * math.cos(a)) & 0xFFFF) << 16 | int(900 * math.sin(a)) & 0xFFFF
        if number == 40:  # a counter, which isn't a channel estimate
            return self.packets if i < 2 else i
        return number * 1000 + i if number < 24 else 0

    def table(self, d11, ports, number, first, out):
        assert d11 == D11 and ports == LCN
        if random.random() < self.busy:
            return False
        for i in range(len(out) // 4):
            struct.pack_into("<I", out, i * 4, self.entry(number, first + i))
        return True

    def nudge(self):
        self.packets += 1

    def show(self, word):
        self.shown.append(word)

    def ioctl(self, command, buf):
        value = self.strength + random.randint(-3, 3) * (self.shown[-1:] == ["WALK"])
        struct.pack_into("<i", buf, 0, value)


def run(chip):
    lines, out = [], io.BytesIO()
    radio_probe.Probe(chip, chip, chip.nudge, chip.show, lines.append).run(out, (("STILL", 1), ("WALK", 1)))
    return lines, out.getvalue()


def records(data):
    at = 0
    while at < len(data):
        walking, table, ms = struct.unpack_from("<BBI", data, at)
        size = 1 if table == 255 else 256
        yield walking, table, ms, data[at + 6 : at + 6 + size]
        at += 6 + size


# Every part's own registers are found, and not the wrappers that come after them
assert cores(FakeChip().read) == [(0x800, 0x18000000), (0x812, D11), (0x829, 0x18002000)]
assert cores(lambda at, size: 0xFFFFFFFF) == []

# A channel estimate has a gap in the middle of its table
chip = FakeChip()
looks = []
for _ in range(6):
    chip.nudge()
    t = bytearray(256)
    chip.table(D11, LCN, 30, 0, t)
    looks.append(t)
assert compare(looks) == (52, 11), compare(looks)
assert compare([bytes(256)] * 6) == (0, 64)

# It's found and recorded, even with the firmware getting in the way
lines, data = run(FakeChip(busy=0.2))
assert lines[-1].startswith("RESULT: tables [30] change"), lines
got = list(records(data))
assert {(w, t) for w, t, _, _ in got} == {(0, 30), (1, 30), (0, 255), (1, 255)}
assert any("walking" in line for line in lines)

# No estimate, a PHY nobody has described, or no answer: say so, and still record the strength
for chip in (FakeChip(estimate=False), FakeChip(kind=3), FakeChip(busy=1)):
    lines, data = run(chip)
    assert lines[-1].startswith("RESULT: no channel estimate"), lines
    assert {t for _, t, _, _ in records(data)} == {255}
    assert any(line.startswith("reg 010:") for line in lines)

# All of it, as it runs on the box, with the real display code


class Module:
    def __init__(self, **names):
        for name, value in names.items():
            setattr(self, name, value)


class Wlan(FakeChip):
    PM_NONE = 0

    def __init__(self, itf):
        super().__init__()

    def active(self, on):
        pass

    def isconnected(self):
        return True

    def config(self, pm):
        assert pm == self.PM_NONE

    def ifconfig(self):
        return ("192.168.1.2", "255.255.255.0", "127.0.0.1", "127.0.0.1")


class Box(FakeHardware):
    def __init__(self):
        super().__init__()
        boxes.append(self)


boxes, resets = [], []
chip = FakeChip()
real_table = chip.table


def table(*args):
    chip.nudge()  # here a packet is a real one, sent to this computer
    assert any(boxes[0].rows)  # there's a word on the display
    return real_table(*args)


chip.table = table
sys.modules["machine"] = Module(reset=lambda: resets.append(1))
sys.modules["network"] = Module(WLAN=Wlan, STA_IF=0)
sys.modules["radio"] = chip
sys.modules["ledbox.hw"] = Module(Hardware=Box)
radio_probe.LOG, radio_probe.DATA = "/tmp/ledbox-radio.log", "/tmp/ledbox-radio.bin"
radio_probe.PHASES = (("STILL", 1), ("WALK", 1))
radio_probe.run()
with open(radio_probe.LOG) as f:
    log = f.read()
assert "FAILED" not in log and "RESULT: tables [30] change" in log, log
assert resets == [1]

print("ok")
