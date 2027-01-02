"""What the time does between one change and the next.

- A mood is light moving slowly through the digits. There's a different one each minute.
- The weather outside happens to the digits. Rain and snow need some sky, so the digits get a
  little shorter to make room.
- A build-up fills the last 5 seconds, mostly in the digits that are about to change.

The time has to stay easy to read through all of it. So the digits never fall below LOW for long, and
nothing else is as bright as they are, apart from small things that move.

As in scenes.py, `light` holds 22x7 dots of 0 to 255. This runs nearly all day on the Pico, so
only the lit dots are worked on where possible.
"""
import math
import random

from .changes import DIGITS, _go, _spot
from .display import HEIGHT, WIDTH
from .scenes import SIN, SIZE, _dot

LOW = 100  # the dimmest a digit gets, which still looks over half as bright as full
BUILD_MS = 5000
WINDY = 28  # km/h
COLON = (10, 11)


def duck(columns, rows):
    """The time with the top row clear if `rows` is 1, by leaving out a row that's hardly missed."""
    return bytes([(c & 31) << 1 | c & 64 for c in columns]) if rows else columns


# Moods. Each is given the lit dots, as (place in `light`, x, y), and returns draw(t, beat, light).
# `beat` is the milliseconds since the second began.


def moon(dots):
    """Moonlight on water."""
    dots = [(i, x * 9 - y * 15 & 255, x * 5 + y * 21 & 255) for i, x, y in dots]

    def draw(t, beat, light):
        p, q = t // 22, t // 31
        for i, a, b in dots:
            light[i] = LOW + ((SIN[a + p & 255] * SIN[b - q & 255] >> 8) * 155 >> 8)

    return draw


def embers(dots):
    """Every dot glows in its own time, and now and then a spark goes up."""
    dots = [(i, random.randrange(256), random.randint(9, 26)) for i, _, _ in dots]
    sparks = [[0, 9999, 0] for _ in range(2)]

    def draw(t, beat, light):
        for i, a, ms in dots:
            light[i] = LOW + (SIN[a + t // ms & 255] * 155 >> 8)
        for s in sparks:
            age = t - s[1]
            if not 0 <= age < 1500:
                s[0], s[1], s[2] = random.randrange(WIDTH * 16), t + random.randint(0, 1500), random.randrange(256)
            else:
                _dot(light, s[0] + (SIN[s[2] + age // 5 & 255] >> 4), 100 - age // 13, (1500 - age) * 140 // 1500)

    return draw


def glint(dots):
    """Polished metal, catching the light as it goes by."""
    dots = [(i, x * 16 + y * 9) for i, x, y in dots]

    def draw(t, beat, light):
        at = t // 7 % 760 - 60
        for i, d in dots:
            d = abs(d - at)
            light[i] = 255 if d < 24 else 255 - (d - 24) * 3 if d < 66 else 128

    return draw


def tide(dots):
    """Bright water slopping about inside the digits."""
    def draw(t, beat, light):
        level = 52 + (SIN[t // 29 & 255] - 128 >> 2)
        top = [level + (SIN[x * 13 + t // 9 & 255] + SIN[x * 22 - t // 13 & 255] - 255 >> 4) for x in range(WIDTH)]
        for i, x, y in dots:
            d = (y * 16 - top[x]) * 8 + 128
            light[i] = LOW if d < 0 else 255 if d > 255 else LOW + (d * 155 >> 8)

    return draw


def lanterns(dots):
    """Two soft lights wander about behind the digits."""
    a, b = random.randrange(256), random.randrange(256)

    def draw(t, beat, light):
        x1, y1 = SIN[a + t // 41 & 255] * 21 >> 8, SIN[b + t // 23 & 255] * 7 >> 8
        x2, y2 = SIN[b + t // 53 & 255] * 21 >> 8, SIN[a + t // 29 & 255] * 7 >> 8
        for i, x, y in dots:
            d = min((x - x1) ** 2 + (y - y1) ** 2, (x - x2) ** 2 + (y - y2) ** 2)
            light[i] = 255 - d * 7 if d < 22 else LOW

    return draw


def ring(dots):
    """Every second, a ring goes out from the colon."""
    dots = [(i, int(math.sqrt((x * 16 - 168) ** 2 + (y * 16 - 48) ** 2))) for i, x, y in dots]

    def draw(t, beat, light):
        at = beat // 5
        for i, d in dots:
            d = abs(d - at)
            light[i] = 255 - d * 3 if d < 42 else 129

    return draw


MOODS = [("moon", moon), ("embers", embers), ("glint", glint), ("tide", tide), ("lanterns", lanterns), ("ring", ring)]


# Weather. Each returns draw(t, gone, light, face, top), called after the digits are drawn. `gone`
# is the milliseconds since the last time, and `top` is how far down each column's first lit dot is.


def rain(heavy, wind):
    """Drops land on the digits, then run down them and drip off."""
    drops = [[0, 999, 0] for _ in range((5, 8, 12)[heavy])]
    slant = min(wind, 60) // 12

    def draw(t, gone, light, face, top):
        for d in drops:
            x, y, landed = d
            i, j = x >> 4, y >> 4
            on = 0 <= i < WIDTH and 0 <= j < HEIGHT and face[i] >> j & 1
            if on:
                y += gone * 30 >> 8
                if not landed:
                    landed = t
            else:
                y += gone * 100 >> 8
                x += gone * slant * 8 >> 8
                landed = 0
            j, i = y >> 4, x >> 4
            if j > HEIGHT:
                x, y, landed = random.randrange(-slant * 16, WIDTH * 16), -random.randint(0, 800), 0
            elif 0 <= i < WIDTH:
                if j < HEIGHT and j >= 0 and face[i] >> j & 1:
                    _spot(light, i, j, 255)
                    if landed and t - landed < 160 and j == top[i]:
                        _spot(light, i - 1, j - 1, 75)
                        _spot(light, i + 1, j - 1, 75)
                else:
                    _spot(light, i, j, 110)
                    _spot(light, i, j - 1, 40)
            d[0], d[1], d[2] = x, y, landed

    return draw


def storm(heavy, wind):
    """Heavy rain, lit up by lightning now and then."""
    wet = rain(2, max(wind, 24))
    strike = [0]

    def draw(t, gone, light, face, top):
        age = t - strike[0]
        if not -15000 < age <= 400:
            strike[0] = t + random.randint(5000, 14000)
        elif 0 <= age < 70 or 150 < age < 260:
            for i in range(SIZE):
                light[i] = 255 if light[i] > 60 else 42
        wet(t, gone, light, face, top)

    return draw


def snow(heavy, wind):
    """Flakes drift down and pile up on top of the digits, until the digits change."""
    flakes = [[random.randrange(WIDTH * 16), -random.randint(0, 200), random.randrange(256)]
              for _ in range((5, 7, 10)[heavy])]
    deep = bytearray(WIDTH)  # in sixteenths of a dot
    last = [None]
    slant = min(wind, 60) // 15

    def draw(t, gone, light, face, top):
        if last[0] != face:
            last[0] = face
            for x in range(WIDTH):
                deep[x] = 0
        for f in flakes:
            f[1] += gone * 11 >> 8
            f[0] += gone * slant * 3 >> 8
            x = f[0] + (SIN[f[2] + t // 9 & 255] >> 4)
            i, y = x >> 4, f[1]
            if y >= 0 and 0 <= i < WIDTH:
                if y + 8 >= top[i] * 16 - deep[i]:
                    for n in (i - 1, i + 1):  # roll down to a lower neighbour
                        if 0 <= n < WIDTH and top[n] * 16 - deep[n] > top[i] * 16 - deep[i] + 12 and top[n] - top[i] < 2:
                            i = n
                    if deep[i] < 16:
                        deep[i] += 5
                    y = 999
                else:
                    _dot(light, x, y, 90)
            if y > 120:
                f[0], f[1] = random.randrange(-slant * 32, WIDTH * 16 - 16), -random.randint(8, 90)
        for x in range(WIDTH):
            if deep[x] > 7:
                _spot(light, x, top[x] - 1, 50)

    return draw


def fog(heavy, wind):
    """Mist drifts across, in front of the time and behind it."""
    def draw(t, gone, light, face, top):
        p, q = t // 47, t // 71
        for y in range(HEIGHT):
            at = y * WIDTH
            a, b = y * 31 + p, y * 17 - q
            for x in range(WIDTH):
                v = SIN[x * 8 + a & 255] * SIN[x * 13 + b & 255] >> 8
                if light[at + x]:
                    light[at + x] = 255 - (v * 120 >> 8)
                elif v > 90:
                    light[at + x] = v // 5

    return draw


def gusts(heavy, wind):
    """Specks fly past behind the digits."""
    specks = [[random.randrange(WIDTH * 16), random.randrange(HEIGHT), random.randint(70, 130)]
              for _ in range(3 if wind < 45 else 5)]

    def draw(t, gone, light, face, top):
        for s in specks:
            s[0] += gone * s[2] * wind >> 13
            x = s[0] >> 4
            if x > WIDTH + 3:
                s[0], s[1] = -random.randint(0, 400), random.randrange(HEIGHT)
            for back, v in ((0, 90), (1, 45), (2, 40)):
                _spot(light, x - back, s[1], v)

    return draw


def outside(w):
    """(what to draw, how heavy it is from 0 to 2, the wind, rows of sky, 0 or 1) for a weather report,
    or None if there's nothing to see."""
    if not w:
        return None
    code, wind = w["code"], w["wind"]
    heavy = 2 if code in (65, 67, 75, 77, 82, 86) else 1 if code in (55, 57, 63, 73, 81) else 0
    if code >= 95:
        return storm, 2, wind, 1
    if 71 <= code <= 77 or 85 <= code <= 86:
        return snow, heavy, wind, 1
    if code >= 51:
        return rain, heavy, wind, 1
    if code in (45, 48):
        return fog, 0, wind, 0
    if wind >= WINDY:
        return gusts, 0, wind, 0
    return None


# Build-ups. Each is given the columns that are about to change, as (start, end), and returns
# draw(t, light), called last of all. `t` runs from 0 to BUILD_MS.


def tremble(spans):
    """The digits shake harder and harder."""
    shake = [[0, 0] for _ in spans]
    last = [0]

    def draw(t, light):
        if t - last[0] > 70 or t < last[0]:
            last[0] = t
            for s in shake:
                s[0] = s[1] = 0
                if random.randrange(BUILD_MS + 1000) < t + 500:  # a whole dot, or it's a blur
                    s[random.getrandbits(1)] = random.choice((-1, 1))
        for (start, end), (dx, dy) in zip(spans, shake):
            moved = []
            for y in range(HEIGHT):
                for x in range(start, end):
                    v = light[y * WIDTH + x]
                    if v:
                        moved.append((x, y, v))
                        light[y * WIDTH + x] = 0
            for x, y, v in moved:
                _spot(light, x + dx, y + dy, v if v < LOW else min(255, v + t // 40))

    return draw


def fuse(spans):
    """A spark runs along a fuse at the bottom."""
    flip = random.getrandbits(1)
    floor = (HEIGHT - 1) * WIDTH

    def draw(t, light):
        at = t * WIDTH // BUILD_MS
        for n in range(at, WIDTH):
            i = floor + (WIDTH - 1 - n if flip else n)
            if light[i] < LOW:
                light[i] = 75
        x = WIDTH - 1 - at if flip else at
        for dx in (-1, 0, 1):  # the time mustn't hide it
            for y in (HEIGHT - 2, HEIGHT - 1):
                if 0 <= x + dx < WIDTH:
                    light[y * WIDTH + x + dx] >>= 1
        _spot(light, x, HEIGHT - 1, 255)
        for _ in range(3):
            _spot(light, x + random.randint(-2, 2), HEIGHT - random.randint(1, 4), random.randint(60, 230))

    return draw


def throb(spans):
    """The digits' heart beats faster and faster."""
    def draw(t, light):
        v = SIN[t * 256 // 1000 + t * t // 13000 & 255]
        v = 90 + (v * 166 >> 8)
        for start, end in spans:
            for y in range(HEIGHT):
                for i in range(y * WIDTH + start, y * WIDTH + end):
                    if light[i]:
                        light[i] = v

    return draw


def gather(spans):
    """Specks stream in from all around, and the digits soak them up."""
    specks = []
    for n in range(22):
        start, end = random.choice(spans)
        side = random.randrange(4)
        x, y = random.randrange(WIDTH * 16), random.randrange(HEIGHT * 16)
        x, y = ((-16, y), (WIDTH * 16, y), (x, -16), (x, HEIGHT * 16))[side]
        specks.append((x, y, start * 16 + 24, random.randint(16, 80), int(4300 * math.sqrt(n / 22))))

    def draw(t, light):
        glow = 110 + t * 145 // BUILD_MS
        for start, end in spans:
            for y in range(HEIGHT):
                for i in range(y * WIDTH + start, y * WIDTH + end):
                    if light[i]:
                        light[i] = glow
        for x, y, tx, ty, start in specks:
            s = _go(t, start, 700)
            if 0 < s < 256:
                s = s * s >> 8
                _dot(light, x + ((tx - x) * s >> 8), y + ((ty - y) * s >> 8), 170)

    return draw


BUILDS = [("tremble", tremble), ("fuse", fuse), ("throb", throb), ("gather", gather)]


def _another(things, last):
    return random.choice([f for _, f in things if f is not last])


class Face:
    """The time, alive."""

    def __init__(self):
        self.mood = _another(MOODS, None)
        self.build = None  # the last build-up
        self.sky = 0  # rows left clear at the top
        self._columns = self._weather = self._falling = self._draw = self._building = None
        self._last = self._since = 0

    def turn(self, t):
        """A new minute: choose another mood, and come to it gently from full brightness."""
        self.mood = _another(MOODS, self.mood)
        self._draw = self._building = None
        self._since = t

    def squeeze(self, columns):
        """The time at the height it's being shown now."""
        return duck(columns, self.sky)

    def weather(self, w):
        now = outside(w)
        if now != self._weather:
            self._weather = now
            self._falling = now[0](now[1], now[2]) if now else None

    def _settle(self, t, columns):
        """Work out what only changes with the time or the weather."""
        sky = self._weather[3] if self._weather else 0
        if sky != self.sky:
            self.sky = sky
            self._draw = None
        if columns != self._columns:
            self._columns = bytes(columns)
            self._draw = None
        if self._draw is None:
            self._face = face = bytes(duck(self._columns, self.sky))
            self._top = [min([y for y in range(HEIGHT) if c >> y & 1] or [HEIGHT]) for c in face]
            self._dots = [(y * WIDTH + x, x, y) for x, c in enumerate(face) if x not in COLON
                          for y in range(HEIGHT) if c >> y & 1]
            self._colon = [y * WIDTH + x for x in COLON for y in range(HEIGHT) if face[x] >> y & 1]
            self._draw = self.mood(self._dots)

    def draw(self, light, t, columns, beat, left, after):
        """Draw `columns`, the time now, on a black frame. `beat` is the milliseconds since the second
        began, `left` is those until the minute ends, and `after` is the time it will be then."""
        gone = min(200, max(0, t - self._last))
        self._last = t
        self._settle(t, columns)
        kind = self._weather and self._weather[0]
        if kind in (rain, storm):  # so that the drops stand out
            for i, _, _ in self._dots:
                light[i] = 150
        else:
            self._draw(t, beat, light)
            if kind is snow:
                for i, _, _ in self._dots:
                    light[i] = light[i] + 255 >> 1
        full = 255 - (t - self._since) * 255 // 1500
        if 0 < full <= 255:
            for i, _, _ in self._dots:
                light[i] += (255 - light[i]) * full >> 8
        for i in self._colon:
            light[i] = 255 - beat * 190 // 1000
        if self._falling:
            self._falling(t, gone, light, self._face, self._top)
        if left < BUILD_MS:
            if not self._building:
                spans = [s for s in DIGITS if columns[s[0]:s[1]] != after[s[0]:s[1]]] or DIGITS[3:]
                self.build = _another(BUILDS, self.build)
                self._building = self.build(spans)
            self._building(BUILD_MS - left, light)
        else:
            self._building = None
