"""The table search that carries on after trouble. Run like test_radio.py, which it borrows from."""
import os
import sys

sys.path[:0] = [os.getcwd() + "/tests", os.getcwd() + "/native/radio"]
import test_radio as t  # which also runs its own tests

import tables

t.Chip.table = t.real  # it finishes with one that fails
for name in os.listdir():
    os.remove(name)
RESULT = "RESULT: "


class Chip(t.Chip):
    """0x44 stops it for good, 0x46 for a moment, and 0x50 hangs the box. 0x7e never opens."""

    def __init__(self):
        super().__init__()
        self.down = 0

    def read(self, at, size):
        if self.down:
            self.down -= 1
            return 0xFFFFFFFF if size == 4 else 0xFFFF
        return super().read(at, size)

    def table(self, d11, number, first, out):
        if number in (0x44, 0x46):
            self.down = 1000000 if number == 0x44 else 3
            raise OSError("the Wi-Fi chip isn't answering")
        if number == 0x50:
            raise KeyboardInterrupt  # stands in for the watchdog, since nothing here catches it
        if number == 0x7E:
            return False
        return super().table(d11, number, first, out)


def batch():
    t.chip = sys.modules["radio"] = Chip()
    try:
        tables.main()
    except KeyboardInterrupt:
        pass
    with open("tables.log") as f:
        return f.read()


runs = 0
while True:
    log = batch()
    runs += 1
    assert runs < 25, log
    if "ALL DONE" in log:
        break
done = tables.progress()
assert set(done) == set(tables.ORDER) and 0x21 not in done
assert done[0x44] == "STOPPED THE CHIP at entry 0" == done[0x46]
assert done[0x50] == "HUNG THE BOX"
assert done[0x30] == "64 entries changed"
assert done[0x7E].startswith("NOT READ PROPERLY, 24 of 24 looks failed")
assert done[0x51] == "nothing changed" == done[0x1F], done
assert "answered again after" in log and "didn't answer again" in log
size = os.stat("tables.map")[6]
assert size == (len(tables.ORDER) - 4) * 4 * 258, size
print("ok", runs, "runs")
