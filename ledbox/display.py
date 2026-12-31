"""Draws on the LED matrix: 22x7 pixels of picture plus the printed status lights."""
import asyncio

WIDTH = 22
_LEFT = 2  # columns 0-1 are the status lights down the left-hand side

# name: (row, column mask)
LIGHTS = {
    "move": (0, 3), "alarm": (1, 3), "countdown": (2, 3), "F": (3, 1), "C": (3, 2),
    "AM": (4, 1), "PM": (4, 2), "countup": (5, 3), "hourly": (6, 3), "auto": (7, 3),
}


class Display:
    def __init__(self, hw, speed):
        self._rows = hw.rows
        self._ms = max(5, 1000 // max(1, speed))

    def light(self, name, on):
        row, mask = LIGHTS[name]
        self._rows[row] = self._rows[row] & ~mask | (mask if on else 0)

    def weekday(self, day):
        """Light one day along the top. 0 is Monday."""
        self._rows[0] = self._rows[0] & 3 | 3 << (3 + 3 * day)

    def draw(self, columns, start=0):
        """Show 22 columns from `start`. Anything outside `columns` is blank."""
        n = len(columns)
        words = [0] * 7
        for x in range(WIDTH):
            i = start + x
            if 0 <= i < n and columns[i]:
                c = columns[i]
                bit = 1 << (x + _LEFT)
                for y in range(7):
                    if c >> y & 1:
                        words[y] |= bit
        for y in range(7):
            self._rows[y + 1] = self._rows[y + 1] & 3 | words[y]

    def centre(self, columns):
        self.draw(columns, -((WIDTH - len(columns)) // 2))

    async def scroll(self, columns):
        """Run `columns` across the screen, from off the right to off the left."""
        for start in range(-WIDTH, len(columns) + 1):
            self.draw(columns, start)
            await asyncio.sleep_ms(self._ms)
