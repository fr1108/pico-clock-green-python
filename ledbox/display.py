"""Draws on the LED matrix: 22x7 dots of picture plus the printed status lights.

Every dot has 8 levels, 0 to 7. Text is normally drawn full on. Anything softer is a
"frame": 7 rows of 22 levels in a bytearray, drawn with `paint`. The functions at the
bottom make frames and move between them.
"""
import asyncio

WIDTH = 22
HEIGHT = 7
FULL = 7
TITLE_MS = 1000  # how long a title stays still
_LEFT = 2  # columns 0-1 are the status lights down the left-hand side
_PLANES = (0, 8, 16)  # where each bit of the level starts in hw.rows

# name: (row, column mask)
LIGHTS = {
    "move": (0, 3), "alarm": (1, 3), "countdown": (2, 3), "F": (3, 1), "C": (3, 2),
    "AM": (4, 1), "PM": (4, 2), "countup": (5, 3), "hourly": (6, 3), "auto": (7, 3),
}


class Display:
    def __init__(self, hw, speed):
        self._rows = hw.rows
        self._now = self._next = (0,) * HEIGHT
        self.set_speed(speed)

    def set_speed(self, speed):
        """Scrolling speed, in pixels a second."""
        self.ms = max(5, 1000 // max(1, speed))
        self.parts = max(1, min(4, self.ms // 15))  # steps in moving one pixel

    def wait(self, part):
        """How long to show each step. The first is the sharp one, so it stays longest."""
        step = self.ms // (self.parts + 2) if self.parts > 1 else 0
        return step if part else self.ms - step * (self.parts - 1)

    def light(self, name, on):
        row, mask = LIGHTS[name]
        for p in _PLANES:
            self._rows[p + row] = self._rows[p + row] & ~mask | (mask if on else 0)

    def weekday(self, day, dim=False):
        """Light one day along the top. 0 is Monday, and None is no day at all."""
        for p in _PLANES:
            self._rows[p] = self._rows[p] & 3 | (0 if day is None or dim and p else 3 << (3 + 3 * day))

    @staticmethod
    def _pack(columns, start):
        """The 22 columns from `start`, as a word for each row."""
        n = len(columns)
        words = [0] * HEIGHT
        for x in range(WIDTH):
            i = start + x
            if 0 <= i < n and columns[i]:
                c = columns[i]
                bit = 1 << (x + _LEFT)
                for y in range(HEIGHT):
                    if c >> y & 1:
                        words[y] |= bit
        return words

    def draw(self, columns, start=0, part=0):
        """Show 22 columns from `start`. Anything outside `columns` is blank.

        `part` is how far to have moved towards the next column, in steps of
        1/self.parts. Call with part 0 first.
        """
        if part == 0:
            self._now = self._pack(columns, start)
            if self.parts > 1:
                self._next = self._pack(columns, start + 1)
        after = (part * FULL + self.parts // 2) // self.parts
        before = FULL - after
        rows = self._rows
        for y in range(HEIGHT):
            a = self._now[y]
            if not part:
                for p in _PLANES:
                    rows[p + y + 1] = rows[p + y + 1] & 3 | a
                continue
            b = self._next[y]
            for bit, p in enumerate(_PLANES):
                rows[p + y + 1] = (
                    rows[p + y + 1] & 3 | a & b
                    | (a & ~b if before >> bit & 1 else 0) | (b & ~a if after >> bit & 1 else 0)
                )

    def paint(self, frame):
        """Show a frame."""
        rows = self._rows
        i = 0
        for y in range(1, HEIGHT + 1):
            dim = mid = high = 0
            bit = 1 << _LEFT
            for _ in range(WIDTH):
                v = frame[i]
                if v:
                    if v & 1:
                        dim |= bit
                    if v & 2:
                        mid |= bit
                    if v & 4:
                        high |= bit
                i += 1
                bit <<= 1
            rows[y] = rows[y] & 3 | dim
            rows[y + 8] = rows[y + 8] & 3 | mid
            rows[y + 16] = rows[y + 16] & 3 | high

    def centre(self, columns):
        self.draw(columns, -((WIDTH - len(columns)) // 2))

    async def scroll(self, columns):
        """Run `columns` across the screen, from off the right to off the left."""
        await self._slide(columns, -WIDTH, len(columns) + 1)

    async def title(self, columns):
        """Show `columns` at once from the left-hand edge, then move along to any that don't fit."""
        self.draw(columns)
        await asyncio.sleep_ms(TITLE_MS)
        more = len(columns) - WIDTH
        if more > 0:
            await self._slide(columns, 0, more)
            self.draw(columns, more)
            await asyncio.sleep_ms(TITLE_MS)

    async def _slide(self, columns, start, end):
        for at in range(start, end):
            for part in range(self.parts):
                self.draw(columns, at, part)
                await asyncio.sleep_ms(self.wait(part))


# Frames. In the moves, `t` runs from 0 to 256, so that everything stays in whole numbers.


def blank():
    return bytearray(WIDTH * HEIGHT)


def text(columns, level, start=0, part=0):
    """The 22 columns from `start`, moved on by `part` sixteenths of a column."""
    frame = blank()
    n = len(columns)
    soft = (level * (16 - part) + 8) >> 4, (level * part + 8) >> 4
    for x in range(WIDTH):
        a = columns[start + x] if 0 <= start + x < n else 0
        b = columns[start + x + 1] if part and 0 <= start + x + 1 < n else 0
        if a or b:
            for y in range(HEIGHT):
                frame[y * WIDTH + x] = (soft[0] if a >> y & 1 else 0) + (soft[1] if b >> y & 1 else 0)
    return frame


def fade(a, b, t):
    """Part-way from frame `a` to frame `b`."""
    s = 256 - t
    return bytearray((p * s + q * t + 128) >> 8 for p, q in zip(a, b))


def sweep(a, b, t):
    """Frame `b` washing over frame `a` from the left, with a soft edge."""
    at = t * (WIDTH + 12) >> 4  # sixteenths of a column
    mix = [max(0, min(16, (at - 16 * x) // 12)) for x in range(WIDTH)] * HEIGHT
    return bytearray((p * (16 - m) + q * m + 8) >> 4 for p, q, m in zip(a, b, mix))


def roll(a, b, t):
    """Frame `b` rolling up from below as frame `a` leaves at the top."""
    down, part = divmod(t * (HEIGHT + 1), 256)
    strip = a + bytes(WIDTH) + b + bytes(WIDTH)
    at = down * WIDTH
    size = WIDTH * HEIGHT
    return bytearray(
        (p * (256 - part) + q * part + 128) >> 8
        for p, q in zip(strip[at:at + size], strip[at + WIDTH:at + WIDTH + size])
    )
