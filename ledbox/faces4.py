"""More looks for the clock: machines that make the time. See faces.py, and Stunt in faces2.py."""
import random

from .changes import DIGITS, _go, _on, _pairs, _show, _spot
from .display import HEIGHT, WIDTH
from .faces2 import Stunt
from .scenes import SIN, _dot, _ease


class Machine(Stunt):
    ARRIVES = True
    FIRST = 18000
    EVERY = 20000


def _walk(columns):
    """Every lit dot, a digit or the colon at a time, mostly going from each to one beside it."""
    path = []
    for start, end in DIGITS[:2] + ((10, 12),) + DIGITS[2:]:
        left = [(start + x, y) for x, y in _on(columns[start:end])]
        at = (start, HEIGHT - 1)
        while left:
            at = min(left, key=lambda d: (d[0] - at[0]) ** 2 + (d[1] - at[1]) ** 2)
            left.remove(at)
            path.append(at)
    return path


class Scope(Machine):
    """An oscilloscope. The time flattens into a wave, which runs along and then bends into the time."""

    LASTS = 5000

    @staticmethod
    def _wave(t, x, size):
        """How far down the wave is, in sixteenths of a dot. `size` is out of 256."""
        a, b = SIN[x * 15 - t // 4 & 255] - 128, SIN[x * 31 - t // 7 & 255] - 128
        return 48 + ((a * 2 + b) * size >> 11)

    def rest(self, light, t, columns):
        for x in range(WIDTH):
            _dot(light, x * 16, self._wave(t, x, 200), 42)
        _show(light, columns, 235)

    def plan(self, old, new):
        before, after = _on(old), _on(new)
        beats = random.randint(0, 999)

        def draw(t, light):
            size = 130 + (SIN[t // 9 + beats & 255] >> 1)
            waves = []
            for x in range(WIDTH):
                # It goes in from the left, and comes out from the left
                flat = _ease(_go(t, x * 30, 700)) - _ease(_go(t, 3000 + x * 40, 900))
                wave = self._wave(t, x, size)
                waves.append((wave, flat))
                _dot(light, x * 16, wave, 42 + (flat * 200 >> 8))
            for x, y in before if t < 2000 else after:
                wave, flat = waves[x]
                if flat < 250:
                    _dot(light, x * 16, y * 16 + ((wave - y * 16) * flat >> 8), 255 - (flat * 120 >> 8))

        return draw


class Etch(Machine):
    """One line draws the whole time. Then it's shaken until it's gone."""

    LASTS = 5400
    LINE = 38  # the bits of line between digits

    def __init__(self, h24=True):
        super().__init__(h24)
        self._between = []  # dots that the line went over on the way

    def rest(self, light, t, columns):
        for x, y in self._between:
            _spot(light, x, y, self.LINE)
        _show(light, columns, 225)

    def plan(self, old, new):
        dots = set(_on(new))
        path, at = [], None
        for x, y in _walk(new):
            while at and max(abs(at[0] - x), abs(at[1] - y)) > 1:  # the line can't jump
                at = at[0] + (x > at[0]) - (x < at[0]), at[1] + (y > at[1]) - (y < at[1])
                path.append(at)
            at = x, y
            path.append(at)
        was, self._between = self._between, [d for d in path if d not in dots]

        def draw(t, light):
            if t < 1300:
                hard = min(t, 400) // 130
                across, down = random.randint(-hard, hard), random.randint(-1, 1) if hard else 0
                for x, y in _on(old):
                    if random.randrange(1300) > t - 300:
                        _spot(light, x + across, y + down, 225 - t // 9)
                for x, y in was:
                    _spot(light, x + across, y + down, self.LINE * (1300 - t) // 1300)
                return
            n = (t - 1400) * len(path) // 3800
            for i, d in enumerate(path[:max(0, n + 1)]):
                _spot(light, d[0], d[1], 255 if i >= n - 1 else 225 if d in dots else self.LINE)

        return draw


class Printer(Machine):
    """A dot-matrix printer. The old page feeds out, and the head goes to and fro printing the next."""

    LASTS = 4300
    FEED_MS = 600
    ROW_MS = 500

    def rest(self, light, t, columns):
        _show(light, columns, 225)

    def plan(self, old, new):
        def draw(t, light):
            if t < self.FEED_MS:
                _show(light, old, 225, 0, -(t * (HEIGHT + 1) // self.FEED_MS))
                return
            row, part = divmod(t - self.FEED_MS, self.ROW_MS)
            going = part * (WIDTH + 4) // self.ROW_MS - 2
            for x, c in enumerate(new):
                across = WIDTH - 1 - x if row & 1 else x
                for y in range(min(HEIGHT, row + 1)):
                    if c >> y & 1 and (y < row or across <= going):
                        light[y * WIDTH + x] = 225
            if row < HEIGHT:
                x = WIDTH - 1 - going if row & 1 else going
                for dy, v in ((-1, 60), (0, 255), (1, 60)):
                    for dx in (-1, 0, 1):
                        _spot(light, x + dx, row + dy, v if not dx else v // 2)

        return draw


class Laser(Machine):
    """A laser cuts the time out of a metal plate, with sparks flying."""

    LASTS = 5200
    PLATE = 24

    def _plate(self, light):
        for i in range(len(light)):
            light[i] = self.PLATE

    def rest(self, light, t, columns):
        self._plate(light)
        _show(light, columns, 230 + (SIN[t // 11 & 255] * 25 >> 8))

    def plan(self, old, new):
        path = _walk(new)
        before = _on(old)
        sparks = []  # [x, y, and how fast each is changing, when it began]

        def draw(t, light):
            self._plate(light)
            if t < 900:  # the old holes close up
                for x, y in before:
                    _spot(light, x, y, 230 - t * 210 // 900)
                return
            n = (t - 900) * len(path) // 3700
            for i, (x, y) in enumerate(path[:n]):  # still hot, then cooler
                _spot(light, x, y, max(150 + (_go(t, 4600, 500) * 90 >> 8), 255 - (n - i) * 14))
            if n < len(path):
                x, y = path[n]
                for a in (-1, 0, 1):
                    for b in (-1, 0, 1):
                        _spot(light, x + a, y + b, 255 if not a and not b else random.randint(20, 110))
                sparks.append([x * 16, y * 16, random.randint(-50, 50), random.randint(-60, 10), t])
            for s in sparks:
                age = t - s[4]
                if age < 420:
                    _dot(light, s[0] + s[2] * age // 400, s[1] + s[3] * age // 400 + age * age // 2200, 210 - age // 2)
            while sparks and t - sparks[0][4] >= 420:
                sparks.pop(0)

        return draw


class Magnet(Machine):
    """Iron filings. They come loose and crawl after a magnet, then snap into the time."""

    LASTS = 4200

    def __init__(self, h24=True):
        super().__init__(h24)
        self._loose = [(random.randrange(256), random.randrange(256), random.randint(40, 90)) for _ in range(5)]

    def rest(self, light, t, columns):
        for a, b, slow in self._loose:  # a few that were missed
            _dot(light, SIN[a + t // slow & 255] * 336 >> 8, SIN[b + t // (slow + 9) & 255] * 96 >> 8, 60)
        _show(light, columns, 230)

    def plan(self, old, new):
        a, b = random.randrange(256), random.randrange(256)
        bits = [(x * 16, y * 16, nx * 16, ny * 16, random.randrange(256), random.randint(10, 75), random.randint(0, 500))
                for (x, y), (nx, ny) in _pairs(_on(old), _on(new))]

        def draw(t, light):
            mx = 168 + ((SIN[a + t // 13 & 255] - 128) * 120 >> 7)
            my = 48 + ((SIN[b + t // 9 & 255] - 128) * 30 >> 7)
            snap = _go(t, 3300, 260)
            snap = snap * snap >> 8
            for x, y, nx, ny, turn, far, wait in bits:
                s = _ease(_go(t, wait, 1300))
                turn += t // 14
                x += (mx + ((SIN[turn + 64 & 255] - 128) * far >> 6) - x) * s >> 8
                y += (my + ((SIN[turn & 255] - 128) * far >> 8) - y) * s >> 8
                x, y = x + ((nx - x) * snap >> 8), y + ((ny - y) * snap >> 8)
                _dot(light, x, max(0, min(96, y)), 255 if snap > 250 or s < 60 else 125)
            flash = 60 - abs(t - 3590) // 3
            if flash > 0:
                for i in range(len(light)):
                    light[i] = max(light[i], flash)

        return draw
