"""More looks for the clock: lights that sweep over it, light cycles and pinball. See faces.py."""
import math
import random

from .changes import DIGITS, _on, _show, _spot
from .display import HEIGHT, WIDTH
from .faces import TICKS, Look, Small
from .faces2 import _outside
from .scenes import SIZE, _dot


class Sweep(Look):
    """Something goes over the time again and again, lighting it up, and brings in each new one.

    `when` says how far through each sweep a dot is reached, out of 256. It can be reached twice.
    """

    ROUND_MS = 4000  # a whole number of these make a minute
    LASTS = ROUND_MS
    LOW = 95  # the time never gets dimmer than this
    FADE = 205  # how much dimmer it gets in a whole sweep
    TRAIL = 46  # how long the air glows for
    AHEAD = 0  # how far the light reaches in front

    def __init__(self, h24=True):
        super().__init__(h24)
        self._when = [self.when(x, y) for y in range(HEIGHT) for x in range(WIDTH)]
        self._old = None  # the time that's being swept away
        # Worked out once, as there are 154 dots to do in every frame
        self._air = bytes(120 if n < 5 else max(0, (self.TRAIL - n) * 70 // self.TRAIL) for n in range(256))
        self._ink = bytes(max(self.LOW, 255 - (n * self.FADE >> 8)) for n in range(256))

    def arrive(self, t, old):
        self._old, self._changed = old, t
        return True

    def enter(self, t):
        pass

    def draw(self, light, t, h, m, ms):
        arrived = self._changed is not None
        if self._keep(t, h, m):
            if self._was != self._now:
                self._old = self.face(*self._was)
            elif not arrived:
                self._old = bytes(WIDTH)  # the first sweep finds the time
        swept = (t - self._changed & TICKS) * 256 // self.ROUND_MS
        if swept > 255:
            self._old = None
        columns, old = self.face(h, m), self._old
        at = ms % self.ROUND_MS * 256 // self.ROUND_MS
        air, ink, ahead = self._air, self._ink, self.AHEAD
        i = 0
        for y in range(HEIGHT):
            bit = 1 << y
            for x in range(WIDTH):
                a, b = self._when[i]
                since = at - a & 255
                if b is not None:
                    since = min(since, at - b & 255)
                v = (ink if (columns if old is None or since <= swept else old)[x] & bit else air)[since]
                if ahead:
                    near = a - at & 255
                    if near < ahead:
                        v = max(v, (ahead - near) * (255 if v >= self.LOW else 90) // ahead)
                if v >= self.LOW and 9 < x < 12:  # the colon would look like a 1 with the light in it
                    v >>= 1
                light[i] = v
                i += 1
        for y in (0, 3, 6):
            light[y * WIDTH + 10] = light[y * WIDTH + 11] = 0
        self.more(light, t, at)

    def more(self, light, t, at):
        pass


class Radar(Sweep):
    """An old radar, with a hand that goes round and round. Middle adds blips."""

    def __init__(self, h24=True):
        super().__init__(h24)
        self._blips = {}  # when each was last swept, by place

    def when(self, x, y):
        return int(math.atan2(x - 10.5, 3 - y) * 128 / math.pi) & 255, None

    def play(self, t):
        for _ in range(12):
            self._blips[random.randrange(SIZE)] = None

    def more(self, light, t, at):
        if random.randrange(40) == 0 and len(self._blips) < 3:
            self._blips[random.randrange(SIZE)] = None
        for place, since in list(self._blips.items()):
            if since is None:
                if at - self._when[place][0] & 255 < 8:
                    self._blips[place] = t
            elif t - since & TICKS > 2400:
                del self._blips[place]
            else:
                light[place] = max(light[place], 200 - (t - since & TICKS) // 12)


class Lighthouse(Sweep):
    """A wide beam swings across in the dark, from a lamp below the time."""

    LOW = 90
    FADE = 900
    TRAIL = 26
    AHEAD = 22

    def when(self, x, y):
        return 128 + int(math.atan2(x - 10.5, 9 - y) * 190 / math.pi), None


class Scanner(Sweep):
    """A light goes from side to side, as on the front of a certain talking car."""

    ROUND_MS = LASTS = 2400
    FADE = 420
    TRAIL = 12

    def when(self, x, y):
        x = x * 128 // (WIDTH - 1)
        return x, 256 - x & 255


class Sonar(Sweep):
    """A ping spreads out from the middle, and the time echoes as it goes by."""

    ROUND_MS = LASTS = 3000
    FADE = 260
    TRAIL = 14

    def when(self, x, y):
        return int(math.sqrt((x - 10.5) ** 2 + (y - 3) ** 2) * 14), None


class Cycles(Small):
    """Two light cycles leave walls behind them, and go round the time until one of them crashes."""

    STEP_MS = 120
    LASTS = CRASH_MS = 1400

    def __init__(self, h24=True):
        super().__init__(h24)
        self._free = _outside()
        self._last = None
        self._start()

    def _start(self):
        self._crash = None  # when it was
        # The way each is going, then everywhere it has been
        self._bikes = [[random.choice((-WIDTH, WIDTH)), [3 * WIDTH]], [random.choice((-WIDTH, WIDTH)), [4 * WIDTH - 1]]]

    def enter(self, t):
        pass

    def play(self, t):
        if self._crash is None:  # a wall across the way
            self._crash, self._loser = t, random.choice(self._bikes)

    def _ride(self, t):
        for bike in self._bikes:
            way, wall = bike
            place = wall[-1]
            ways = []
            for w in (way, 1, -1, WIDTH, -WIDTH):
                p = place + w
                if p in self._free and not (w in (1, -1) and p // WIDTH != place // WIDTH):
                    if not any(p in other for _, other in self._bikes):
                        ways.append(w)
            if not ways:
                self._crash, self._loser = t, bike
                return
            if ways[0] != way or random.randrange(9) == 0:
                way = random.choice(ways)
            bike[0] = way
            wall.append(place + way)

    def draw(self, light, t, h, m, ms):
        self._keep(t, h, m)
        if self._last is None or t - self._last & TICKS > 1000:
            self._last = t
        while t - self._last & TICKS >= self.STEP_MS:
            self._last = self._last + self.STEP_MS & TICKS
            if self._crash is None:
                self._ride(t)
        age = 0
        if self._crash is not None:
            age = t - self._crash & TICKS
            if age > self.CRASH_MS:
                self._start()
                age = 0
        fade = max(0, 256 - age * 256 // 900)
        for (_, wall), v in zip(self._bikes, (95, 48)):
            for place in wall:
                light[place] = v * fade >> 8
            light[wall[-1]] = 255 * fade >> 8
        if age:
            y, x = divmod(self._loser[1][-1], WIDTH)
            for i in range(SIZE):
                d = (i % WIDTH - x) ** 2 + (i // WIDTH - y) ** 2 - (age // 90) ** 2
                if abs(d) < 6 + age // 90:
                    _spot(light, i % WIDTH, i // WIDTH, 230 * fade >> 8)
        _show(light, self.face(h, m))


class Pinball(Look):
    """A ball pings about, and each digit lights up as it's hit. Middle adds a ball."""

    LASTS = 0
    REST = 120

    def __init__(self, h24=True):
        super().__init__(h24)
        self._balls = [self._ball()]
        self._hits = [None] * 4  # when each digit was last hit
        self._last = None

    @staticmethod
    def _ball():
        """[x, y, and how fast each is changing, in dots and milliseconds, when it last hit something,
        and how many more digits it can hit before it falls]"""
        return [21.0, 6.0, -0.011, -0.02, 0, 3]

    def enter(self, t):
        pass

    def play(self, t):
        if len(self._balls) < 4:
            self._balls.append(self._ball())

    def draw(self, light, t, h, m, ms):
        if self._keep(t, h, m):
            self._hits = [t] * 4
            self._balls = self._balls[:1]
        gone = min(60, t - self._last & TICKS) if self._last is not None else 0
        self._last = t
        columns = self.face(h, m)
        for (start, end), hit in zip(DIGITS, self._hits):
            age = 999 if hit is None else t - hit & TICKS
            v = max(self.REST, 255 - age // 3)
            for x, y in _on(columns[start:end]):
                light[y * WIDTH + start + x] = v
        for y in (1, 2, 4, 5):
            light[y * WIDTH + 10] = light[y * WIDTH + 11] = 110
        for ball in self._balls:
            x, y, dx, dy, last, more = ball
            _dot(light, int(x * 16), int(y * 16), 110)
            x += dx * gone
            y += dy * gone
            dy += 0.000033 * gone
            if not 0 <= x <= WIDTH - 1:
                x, dx = max(0.0, min(WIDTH - 1.0, x)), -dx
            if y < 0:
                y, dy = 0.0, abs(dy) / 2
            elif y > HEIGHT - 1:  # a flipper knocks it back up
                y, dy = HEIGHT - 1.0, -random.uniform(0.013, 0.021)
                dx = random.choice((-1, 1)) * random.uniform(0.005, 0.014)
                more = 3  # or it could get stuck inside a digit
                last = t  # or a digit's foot would knock it straight back down
            i, j = int(x + 0.5), int(y + 0.5)
            if more and columns[i] >> j & 1 and t - last & TICKS > 320:
                last, more = t, more - 1
                for n, (start, end) in enumerate(DIGITS):
                    if start <= i < end:
                        self._hits[n] = t
                        dx, dy = -dx * random.uniform(0.7, 1.3), -dy * 0.8
            ball[:] = x, y, dx, dy, last, more
            _dot(light, int(x * 16), int(y * 16), 255)
