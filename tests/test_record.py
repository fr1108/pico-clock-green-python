"""The first recording test, against a make-believe chip. Run like test_radio.py, which it borrows from."""
import os
import struct
import sys

here = os.getcwd()
sys.path[:0] = [here + "/tests", here + "/native/radio"]
import test_radio as t  # which also runs its own tests

import radio_probe
import record

t.Chip.table = t.real


class Chip(t.Chip):
    works = True
    keeps_all = True

    def __init__(self):
        super().__init__()
        self.memory = bytearray(0xB000)
        self.at = 0xAFFF
        self.recordings = 0

    def read(self, at, size):
        return 2 if t.D11 < at < t.D11 + 0x3E0 or at > t.D11 + 0x3E0 and at < t.D11 + 0x600 else super().read(at, size)

    def keeps(self, d11, reg, value):
        assert reg != 0x580
        return value if self.keeps_all else 0

    def mark(self, d11, first, end, word):
        self.memory[first:end] = struct.pack("<I", word) * ((end - first) // 4)

    def stored(self, d11, first, out):
        assert len(out) <= 512
        out[:] = self.memory[first:first + len(out)]

    def capture(self, d11, first, end, settings):
        assert 0x7000 <= first < end <= 0xB000 and len(settings) <= 64
        before = self.at
        if settings and self.works:
            for at in range(first, end - 4, 4):
                self.memory[at:at + 4] = struct.pack("<HH", at * 7 & 0x3FF, self.recordings)
            self.at = end - 4
            self.recordings += 1
        return before, self.at, 100


def run():
    t.chip = sys.modules["radio"] = Chip()
    return t.run(lambda: radio_probe._run("record.log", "record.bin", record.record), "record.log")


log = run()
assert "recording works in mode 2" in log and "RESULT: recorded" in log, log
assert os.stat("record.bin")[6] == record.COUNT * record.LONG
Chip.works = False
log = run()
assert "RESULT: nothing was stored, and the marker moved in 0 of 8 modes" in log, log
assert os.stat("record.bin")[6] == 0
Chip.mark = lambda *a: None
log = run()
assert "STOPPED: the packet memory can't be used" in log, log
print("ok")
