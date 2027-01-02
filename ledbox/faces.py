"""Other looks for the clock. Each is a whole clock, with its own way of changing the minute.

The usual look, "living", is in alive.py and changes.py. To add another, write a class like these
and add it to FACES. `draw` is given a black frame, as in scenes.py, and has to leave the time on it:

- `t` is a count of milliseconds, for things that carry on from minute to minute
- `h` and `m` are the time, with `h` from 0 to 23
- `ms` is how far into the minute it is, from 0 to 59999

The new time has to be there as the minute starts, or very soon after. `play` is the middle button.
"""
import random

from .changes import _column, _go
from .display import HEIGHT, WIDTH
from .font import render_time
from .scenes import SIN, _dot, _ease

TICKS = 0x3FFFFFFF  # where the count of milliseconds starts again
STARTS = (0, 5, 13, 18)  # the first column of each digit, 4 wide

# Digits 3 wide and 5 tall, for when there's something around them
_SMALL = (b"\x1f\x11\x1f", b"\x12\x1f\x10", b"\x1d\x15\x17", b"\x11\x15\x1f", b"\x07\x04\x1f",
          b"\x17\x15\x1d", b"\x1f\x15\x1d", b"\x01\x01\x1f", b"\x1f\x15\x1f", b"\x17\x15\x1f")


class Look:
    LASTS = 0  # how long a change or a play can take

    def __init__(self, h24=True):
        self.h24 = h24
        self._now = self._was = None  # (hour, minute)
        self._changed = self._played = None  # when

    def play(self, t):
        self._played = t

    def enter(self, t):
        """It's just been chosen."""
        self.play(t)

    def busy(self, t):
        """Whether it's in the middle of something that shouldn't be cut short."""
        return any(s is not None and t - s & TICKS < self.LASTS for s in (self._changed, self._played))

    def _keep(self, t, h, m):
        """Notice a new minute. True if it is one."""
        if (h, m) == self._now:
            return False
        self._was, self._now = self._now or (h, m), (h, m)
        self._changed = t
        return True

    def _age(self, t, since):
        """Milliseconds since something began, or a long time if it's over or never did."""
        age = 99999 if since is None else t - since & TICKS
        return age if age < self.LASTS else 99999

    def hour(self, h):
        return h if self.h24 else h % 12 or 12

    def face(self, h, m):
        """A time, as 22 columns of dots."""
        return render_time(self.hour(h), m)

    def digits(self, h, m):
        h = self.hour(h)
        return h // 10, h % 10, m // 10, m % 10


def _after(h, m, n=1):
    """The time `n` minutes later."""
    n += h * 60 + m
    return n // 60 % 24, n % 60


def _small(light, digits, v):
    """A time in small digits, with a column to spare at each side."""
    for d, x in zip(digits, (2, 6, 13, 17)):
        for c in _SMALL[d]:
            _column(light, x, c, v, 1)
            x += 1


class Flip(Look):
    """A split-flap clock: one card for the hour and one for the minute, each hinged across the middle.

    If it has missed some minutes it flips through them, and so does the middle button.
    """

    LASTS = 2600
    FALL_MS = 420
    RIFFLE_MS = 130
    CARD = 36
    SPANS = ((0, 9), (13, 22))

    def __init__(self, h24=True):
        super().__init__(h24)
        self._queue = [[], []]  # for each card, the times it still has to go through, oldest first
        self._began = [0, 0]

    def _through(self, t, h, m, minutes, hours):
        """Have the cards flip through a few on the way to a time."""
        self._queue[1] = [self.face(*_after(h, m, -n)) for n in range(minutes, -1, -1)]
        self._queue[0] = [self.face((h - n) % 24, m) for n in range(hours, -1, -1)]
        self._began = [t, t]

    def play(self, t):
        if self._now:
            self._played = t
            self._through(t, *self._now, 12, 6)

    def draw(self, light, t, h, m, ms):
        if not self._now:
            self._keep(t, h, m)
            self.play(t)  # make an entrance
        elif self._keep(t, h, m):
            gone = (h * 60 + m - self._was[0] * 60 - self._was[1]) % 1440
            self._through(t, h, m, min(12, gone), min(6, (h - self._was[0]) % 24))
        now = self.face(h, m)
        for n, (start, end) in enumerate(self.SPANS):
            queue = self._queue[n]
            while len(queue) > 1:
                long = self.FALL_MS if len(queue) == 2 else self.RIFFLE_MS
                if t - self._began[n] & TICKS < long:
                    break
                queue.pop(0)
                self._began[n] = self._began[n] + long & TICKS
            if len(queue) > 1:
                age = t - self._began[n] & TICKS
                self._card(light, start, end, queue[0], queue[1], age * 256 // long)
            else:
                # Just before it goes, the top half starts to slip
                slip = _go(ms, 58600, 1400) if n or m == 59 else 0
                self._card(light, start, end, now, now, slip * 20 >> 8, True)
        for y in (1, 2, 4, 5):
            light[y * WIDTH + 10] = light[y * WIDTH + 11] = 150

    def _card(self, light, start, end, old, new, s, slip=False):
        """A card `s` of the way, out of 256, through falling from `old` to `new`."""
        angle = s if slip else s * s >> 8  # it falls faster and faster
        # How much of the flap can be seen, in sixteenths of a dot. It's above the hinge, then below
        tall = (SIN[64 + (angle >> 1) & 255] - 128) * 48 // 127
        card = self.CARD
        for y in range(HEIGHT):
            for x in range(start, end):
                if y == 3:  # the hinge, where there's a gap between the halves
                    c = old[x] if s < 180 else new[x]
                    light[3 * WIDTH + x] = 165 if c & 8 else 0
                    continue
                upper = y < 3
                behind = new[x] if upper else old[x]
                flap = old[x] if upper else new[x]
                size = tall if upper else -tall
                total = 0
                for part in (2, 6, 10, 14):
                    far = 48 - y * 16 - part if upper else y * 16 - 64 + part  # from the hinge
                    if far < size:
                        far = far * 48 // size
                        c, back = flap, card + (90 - abs(tall) if abs(tall) < 46 else 0)
                    else:
                        far, c, back = far, behind, card
                    row = (47 - far >> 4) if upper else 4 + (far >> 4)
                    total += 255 if c >> row & 1 else back
                light[y * WIDTH + x] = total >> 2


class Drums(Look):
    """Number drums, as on an old petrol pump. The next one starts to creep, then rolls into place."""

    LASTS = 2600
    ROLL_MS = 900
    SHADE = 105, 190, 240, 255, 240, 190, 105  # the drums curve away at the top and bottom

    def draw(self, light, t, h, m, ms):
        self._keep(t, h, m)
        now, after = self.digits(h, m), self.digits(*_after(h, m))
        creep = _ease(_go(ms, 54000, 4500)) * 14 >> 8
        roll = _ease(_go(ms, 60000 - self.ROLL_MS, self.ROLL_MS))
        played = self._age(t, self._played)
        for n, x in enumerate(STARTS):
            a, b = now[n], after[n]
            left = 256 - _go(played, 0, 1300 + n * 380)
            if left:  # spin to a stop
                back = (left * left >> 8) * (1900 + n * 500) >> 8
                digit = a - (back + 127 >> 7)
                self._drum(light, x, digit % 10, (digit + 1) % 10, -back & 127)
            elif a != b:
                self._drum(light, x, a, b, creep + (roll * (128 - creep) >> 8))
            else:
                self._drum(light, x, a, a, 0)
        # A wheel in the middle moves on a notch each second
        notch = _ease(_go(ms % 1000, 0, 260)) >> 4
        for y in range(-32, HEIGHT * 16, 48):
            y += ((ms // 1000 + 2) % 3 * 16 + notch) % 48
            for x in (160, 176):
                _dot(light, x, y, 90)
        for y, shade in enumerate(self.SHADE):
            for i in range(y * WIDTH, y * WIDTH + WIDTH):
                light[i] = light[i] * shade >> 8

    @staticmethod
    def _drum(light, x, a, b, up):
        """Digit `a`, moved up by `up` sixteenths of a dot, with `b` coming up after it."""
        whole, part = up >> 4, up & 15
        a, b = render_time(a, 0), render_time(b, 0)
        for i in range(4):
            strip = (a[5 + i] | b[5 + i] << 8) >> whole
            for y in range(HEIGHT):
                v = (16 - part if strip >> y & 1 else 0) + (part if strip >> y & 2 else 0)
                light[y * WIDTH + x + i] = min(255, v * 16)


class Pong(Look):
    """A game that never ends, with the time as the score. Whoever is about to lose a point misses.

    The minutes play on the right and the hours on the left. Middle adds a second ball for a while.
    """

    LASTS = 9000
    LEG_MS = 1500  # to cross the court. An even number of them make a minute
    SERVE_MS = 2250  # the ball starts from the middle, halfway through the second crossing

    def __init__(self, h24=True):
        super().__init__(h24)
        self._leg = None
        self._path = 48, 48  # where the ball is heading from and to, counting bounces as going on
        self._bats = [[48, 48], [48, 48]]  # where each is going from and to

    def enter(self, t):
        pass  # start with one ball

    @staticmethod
    def _bounce(y):
        """Back inside the court, which is 0 to 96."""
        y %= 192
        return y if y <= 96 else 192 - y

    def draw(self, light, t, h, m, ms):
        self._keep(t, h, m)
        leg, gone = divmod(ms, self.LEG_MS)
        # The last ball gets past the left, which scores a minute, or the right if it's the hour's turn
        to = leg + 1 + (m == 59) & 1  # 0 is the left
        last = leg == 39
        if leg != self._leg:
            self._leg = leg
            start = self._bounce(self._path[1])
            far = random.choice((-1, 1)) * random.randint(30, 120)
            self._path = start, start + far
            lands = self._bounce(start + far)
            if last:
                lands = lands + 64 if lands < 48 else lands - 64  # a good try
            for side, bat in enumerate(self._bats):
                bat[0] = bat[1]
                bat[1] = max(12, min(84, lands if side == to else 96 - lands))
        s = gone * 256 // self.LEG_MS
        for y in (0, 2, 4, 6):  # the net
            light[y * WIDTH + 10] = light[y * WIDTH + 11] = 38
        new = ms < 1500 and self._changed is not None and t - self._changed & TICKS < 3000
        _small(light, self.digits(h, m), 255 if new and ms % 500 < 250 else 90 if new else 185)
        if ms >= self.SERVE_MS:
            x = 16 + (304 + (40 if last else 0)) * s // 256
            y = self._bounce(self._path[0] + ((self._path[1] - self._path[0]) * s >> 8))
            self._ball(light, x if to else 336 - x, y)
            if self._age(t, self._played) < 99999 and not last:
                self._ball(light, 336 - x if to else x, 96 - y)
        for side, (a, b) in enumerate(self._bats):
            y = a + ((b - a) * _ease(_go(s, 40, 190)) >> 8)
            for d in (-16, 0, 16):
                _dot(light, side * 336, y + d, 200)

    @staticmethod
    def _ball(light, x, y):
        for i in (x >> 4, (x >> 4) + 1):  # clear the way, so that it shows against the digits
            if 0 <= i < WIDTH:
                light[(y + 8 >> 4) * WIDTH + i] >>= 2
        _dot(light, x, y, 255)


def _edge():
    """The dots round the edge, clockwise from the top."""
    top = [(x, 0) for x in range(WIDTH)]
    side = [(WIDTH - 1, y) for y in range(1, HEIGHT)]
    under = [(x, HEIGHT - 1) for x in range(WIDTH - 2, -1, -1)]
    dots = top + side + under + [(0, y) for y in range(HEIGHT - 2, 0, -1)]
    return [y * WIDTH + x for x, y in dots[11:] + dots[:11]]


class Studio(Look):
    """The clock on a studio wall. A line of light goes round the edge once a minute."""

    LASTS = 1800

    def __init__(self, h24=True):
        super().__init__(h24)
        self._ring = _edge()

    def draw(self, light, t, h, m, ms):
        self._keep(t, h, m)
        ring = self._ring
        n = len(ring)
        # Each second it moves on quickly, then waits
        at = (ms // 1000 * 256 + _ease(_go(ms % 1000, 0, 300))) * n // 60
        flash = 256 - _go(ms % 1000, 0, 700)
        for i, place in enumerate(ring):
            v = at - i * 256
            light[place] = 78 if v >= 256 else 20 + (v * 58 >> 8) if v > 0 else 20
        head = ring[min(n - 1, at // 256)]
        light[head] = 120 + (flash * 135 >> 8)
        age = self._age(t, self._changed)
        if self._was != self._now and age < 900:  # the full ring runs off the way it came
            clear = _ease(_go(age, 0, 800)) * n >> 8
            for i in range(max(clear, 1), n):
                light[ring[i]] = 78
            light[ring[min(clear, n - 1)]] = 255
        age = self._age(t, self._played)
        if age < 1800:
            at = _ease(_go(age, 0, 1700)) * n * 3 >> 8
            for i in range(16):
                _spot_at(light, ring[(at - i) % n], 255 - i * 15)
        _small(light, self.digits(h, m), 255)
        colon = 255 - (ms % 1000) * 170 // 1000
        for y in (2, 4):
            light[y * WIDTH + 10] = light[y * WIDTH + 11] = colon


def _spot_at(light, i, v):
    if light[i] < v:
        light[i] = v


# Which dots each segment of a digit has, as (x, y), and which segments each digit has
_SEGMENTS = (((1, 0), (2, 0)), ((3, 1), (3, 2)), ((3, 4), (3, 5)), ((1, 6), (2, 6)),
             ((0, 4), (0, 5)), ((0, 1), (0, 2)), ((1, 3), (2, 3)))
_LIT = 0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F


class Alarm(Look):
    """A bedside clock radio from the 80s. You can just see the segments that are off."""

    LASTS = 2400
    OFF = 24

    def __init__(self, h24=True):
        super().__init__(h24)
        self._glow = [0] * 28
        self._last = 0

    def draw(self, light, t, h, m, ms):
        self._keep(t, h, m)
        gone = min(200, t - self._last & TICKS)
        self._last = t
        digits = self.digits(h, m)
        age = self._age(t, self._played)
        for n, x in enumerate(STARTS):
            lit = _LIT[digits[n]]
            if age < 1400:  # chase round the digits, then light the lot
                lit = 1 << (age // 90 + n) % 6 if age < 1080 else 127
            for s, dots in enumerate(_SEGMENTS):
                i = n * 7 + s
                v = self._glow[i]
                if lit >> s & 1:
                    v = min(256, v + gone * 3)
                else:
                    v = max(0, v - gone)
                self._glow[i] = v
                v = self.OFF + (v * (255 - self.OFF) >> 8)
                for a, b in dots:
                    light[b * WIDTH + x + a] = v
        for y in (2, 4):
            light[y * WIDTH + 10] = light[y * WIDTH + 11] = 255 if ms % 1000 < 500 else self.OFF


FACES = [("flip", Flip), ("drums", Drums), ("pong", Pong), ("studio", Studio), ("alarm", Alarm)]
NAMES = ["living"] + [name for name, _ in FACES]
