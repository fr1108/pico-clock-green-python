"""Checks the LED interrupt routine against a model of the shift registers.

Run with ordinary Python: python3 tests/test_driver.py
The routine is compiled for the chip on the box; here it runs as plain Python.
"""
import re
from pathlib import Path

source = (Path(__file__).parent.parent / "ledbox/hw.py").read_text()
routine = re.search(r"def _next_row.*?\n\n\n", source, re.S).group()

SDI, CLK, LE, A0, A1, A2 = 11, 10, 12, 16, 18, 22


class Board:
    def __init__(self):
        self.pins = 0
        self.shift = [0] * 32
        self.latched = None

    def change(self, pins):
        rising = pins & ~self.pins
        self.pins = pins
        if rising >> CLK & 1:
            self.shift = self.shift[1:] + [pins >> SDI & 1]
        if pins >> LE & 1:
            self.latched = list(self.shift)

    def row(self):
        return sum((self.pins >> pin & 1) << i for i, pin in enumerate((A0, A1, A2)))


class Register:
    def __init__(self, write):
        self.write = write

    def __setitem__(self, _, mask):
        self.write(mask)


board = Board()
registers = {1: Register(lambda m: board.change(board.pins | m)),
             2: Register(lambda m: board.change(board.pins & ~m))}
scope = {"ptr32": lambda x: registers.get(x, x) if isinstance(x, int) else x}
exec(routine, scope)

rows = [0x00000001, 0x80000000, 0x00FFFFFC, 0x00AAAAA8, 0, 0xFFFFFFFF, 0x00800004, 0x12345678]
rows += [r ^ 0xFF for r in rows] + [r ^ 0xFF00 for r in rows]
state = [1, 2, 0]
scope.update(_state=state, _rows=rows)
lit = [[0] * 32 for _ in range(8)]
for _ in range(56 * 2):
    scope["_next_row"](None)
    # The first bit clocked in is column 0, as in Waveshare's wiring.
    now = board.row()
    assert board.latched in [[rows[now + p] >> col & 1 for col in range(32)] for p in (0, 8, 16)]
    lit[now] = [a + b for a, b in zip(lit[now], board.latched)]
for row in range(8):  # each LED is lit in proportion to its level
    for col in range(32):
        level = sum((rows[row + 8 * p] >> col & 1) << p for p in range(3))
        assert lit[row][col] == 2 * level, (row, col)
print("ok   driver")
