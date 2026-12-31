"""How the clock changes from one minute to the next, differently each time.

Each change is a function given the old and new time, as columns of dots. It sets itself up,
with something random so that it's never quite the same twice, and returns `draw(t, light)`.
That draws the moment `t` milliseconds in, on a black frame, as in scenes.py. CHANGES says how
long each one lasts; the clock then shows the new time, so that's where each should end up.

There are more in changes2.py. Two smaller files need less memory to load than one big one.
"""
import math
import random

from .display import HEIGHT, WIDTH
from .eggs import GHOST, PAC
from .font import render_time
from .scenes import SIN, SIZE, _dot, _ease

DIGITS = ((0, 4), (5, 9), (13, 17), (18, 22))  # the columns each one fills


def _go(t, start, ms):
    """0 before `start`, then up to 256 over `ms`."""
    t = (t - start) * 256 // ms
    return 0 if t < 0 else 256 if t > 256 else t


def _dim(t, length, low):
    """Full brightness at each end and `low` in between, so other things stand out."""
    return low + (max(256 - _go(t, 0, 300), _go(t, length - 400, 400)) * (255 - low) >> 8)


def _on(columns):
    """The lit dots, as (x, y)."""
    return [(x, y) for x, c in enumerate(columns) for y in range(HEIGHT) if c >> y & 1]


def _mixed(things):
    return sorted(things, key=lambda _: random.random())


def _pairs(a, b):
    """Every dot in `a` with one from `b`. Some are used twice if there are more of the other."""
    n = max(len(a), len(b))
    return [(a[i * len(a) // n], b[i * len(b) // n]) for i in range(n)]


def _spot(light, x, y, v):
    """Light a whole dot, unless it's brighter already."""
    if 0 <= x < WIDTH and 0 <= y < HEIGHT and light[y * WIDTH + x] < v:
        light[y * WIDTH + x] = v


def _column(light, x, c, v, down=0):
    if 0 <= x < WIDTH:
        for y in range(HEIGHT):
            if c >> y & 1:
                _spot(light, x, y + down, v)


def _show(light, columns, v=255, across=0, down=0):
    for x, c in enumerate(columns):
        if c:
            _column(light, x + across, c, v, down)


def _art(*rows):
    return bytes(sum(1 << y for y, r in enumerate(rows) if r[x] == "#") for x in range(len(rows[0])))


def snake(old, new):
    """Eats the old time, row by row, and leaves the new one behind."""
    flip, up = random.getrandbits(1), random.getrandbits(1)
    path = []
    for j in range(HEIGHT):
        for i in range(WIDTH):
            path.append((WIDTH - 1 - i if j + flip & 1 else i, HEIGHT - 1 - j if up else j))

    def draw(t, light):
        head = t * (SIZE + 9) // 4000
        dim = _dim(t, 4400, 80)
        for i, (x, y) in enumerate(path):
            lag = head - i
            if 0 <= lag < 8:
                light[y * WIDTH + x] = 255 - lag * 14
            elif (new if lag > 0 else old)[x] >> y & 1:
                light[y * WIDTH + x] = dim

    return draw


def pacman(old, new):
    """Eats the old time, chased by a ghost bringing the new one."""
    flip = random.getrandbits(1)

    def draw(t, light):
        p = t * 41 // 3600 - 8
        pac, ghost = PAC[t // 130 & 1], GHOST[t // 180 & 1]
        dim = _dim(t, 3700, 120)
        for i in range(WIDTH):
            x = WIDTH - 1 - i if flip else i
            if i >= p + 4 and not p <= i < p + 7:
                _column(light, x, old[x], dim)
            elif i < p - 11:
                _column(light, x, new[x], dim)
            elif p <= i < p + 7:
                _column(light, x, pac[i - p], 255)
            elif p - 10 <= i < p - 3:
                _column(light, x, ghost[i - p + 10], 170)

    return draw


def hole(old, new):
    """Everything spirals into a black hole, which bursts."""
    def polar(columns):
        out = []
        for x, y in _on(columns):
            x, y = x * 16 - 168, y * 16 - 48
            out.append((int(math.sqrt(x * x + y * y)), int(math.atan2(y, x) * 40.74)))
        return out

    before, after = polar(old), polar(new)
    way = random.choice((-1, 1))

    def draw(t, light):
        if t < 2000:
            for r, a in before:
                s = _go(t, r * 4, 1200)
                s = s * s >> 8
                if s < 256:
                    a += way * (s * 220 >> 8)
                    r = r * (256 - s) >> 8
                    _dot(light, 168 + ((SIN[a + 64 & 255] - 128) * r >> 7), 48 + ((SIN[a & 255] - 128) * r >> 7), 255)
            core = _go(t, 500, 1400)
        else:
            flash = 200 - (t - 2000) * 200 // 350
            if flash > 0:
                for i in range(SIZE):
                    light[i] = flash
            for r, a in after:
                s = 256 - _go(t, 2000 + r * 2, 1100)
                s = 256 - (s * s >> 8)
                a -= way * ((256 - s) * 150 >> 8)
                r = r * s >> 8
                _dot(light, 168 + ((SIN[a + 64 & 255] - 128) * r >> 7), 48 + ((SIN[a & 255] - 128) * r >> 7), s * 255 >> 8)
            core = 256 - _go(t, 2000, 300)
        if core:
            for x, y in ((10, 3), (11, 3), (10, 2), (11, 2), (10, 4), (11, 4), (9, 3), (12, 3)):
                _spot(light, x, y, (core if y == 3 and 9 < x < 12 else core * core >> 9) * 255 >> 8)

    return draw


def burst(old, new):
    """The old time blows apart, and the pieces come back as the new one."""
    cx, cy = random.randint(60, 270), random.randint(30, 80)
    bits = []
    for (x, y), (nx, ny) in _pairs(_on(old), _on(new)):
        dx, dy = x * 16 - cx, y * 16 - cy
        far = 90 + abs(dx) + abs(dy)
        push = random.randint(70, 150)
        bits.append((x * 16, y * 16, dx * push // far * 2 + random.randint(-20, 20),
                     dy * push // far + random.randint(-20, 20), nx * 16, ny * 16, random.randrange(256)))

    def draw(t, light):
        out = 256 - 256 * 250 // (250 + max(0, t - 200))
        flash = 110 - abs(t - 260) * 110 // 200
        if flash > 0:
            for i in range(SIZE):
                light[i] = flash
        for x, y, dx, dy, nx, ny, wait in bits:
            x += dx * out >> 8
            y += dy * out >> 8
            s = _ease(_go(t, 1500 + wait, 1500))
            v = 255
            if t > 500 and s < 200:  # tumbling
                v = 90 + (SIN[wait + t // 5 & 255] * 165 >> 8)
            _dot(light, x + ((nx - x) * s >> 8), y + ((ny - y) * s >> 8), v)

    return draw


def matrix(old, new):
    """Green rain that washes the time away and leaves the next."""
    drops = [(random.randint(0, 1000), random.randint(70, 140)) for _ in range(WIDTH)]

    def draw(t, light):
        dim = _dim(t, 3200, 90)
        for x, (wait, ms) in enumerate(drops):
            head = (t - wait) // ms
            for y in range(HEIGHT):
                lag = head - y
                v = 0
                if 0 <= lag < 6:
                    v = 255 - lag * 45
                if v < dim and (new if lag > 0 else old)[x] >> y & 1:
                    v = dim
                light[y * WIDTH + x] = v

    return draw


def _breed(cells):
    """The next generation in Conway's Game of Life, a column at a time."""
    out = bytearray(WIDTH)
    a, b = 0, cells[0]
    for x in range(WIDTH):
        c = cells[x + 1] if x < WIDTH - 1 else 0
        ones = twos = fours = 0
        for n in (a << 1, a, a >> 1, b << 1, b >> 1, c << 1, c, c >> 1):
            carry = ones & n
            ones ^= n
            fours |= twos & carry
            twos ^= carry
        out[x] = twos & ~fours & (ones | b) & 127
        a, b = b, c
    return out


def life(old, new):
    """The old time comes alive. Then the new time's life, backwards."""
    before, after = [old], [new]

    def draw(t, light):
        if len(before) < 9:
            before.append(_breed(before[-1]))
            after.append(_breed(after[-1]))
        i, part = divmod(t, 240)
        a, b = [before[n] if n < 9 else after[17 - n] if n < 18 else new for n in (i, i + 1)]
        part = _go(part, 100, 140)
        for x in range(WIDTH):
            _column(light, x, a[x] & b[x], 255)
            _column(light, x, a[x] & ~b[x], (256 - part) * 255 >> 8)
            _column(light, x, b[x] & ~a[x], part * 255 >> 8)

    return draw


def pong(old, new):
    """One shot to rub out the old time, and one to draw the new."""
    phase = random.randrange(12)

    def draw(t, light):
        dim = _dim(t, 3700, 70)
        shot, part = divmod(t, 1050)
        part = part * 256 // 1050
        x = 1 + (part * 20 >> 8)
        if shot & 1:
            x = WIDTH - 1 - x
        y = abs((t // 95 + phase) % 12 - 6)
        for i in range(WIDTH) if shot > 2 else range(1, WIDTH - 1):
            if shot == 0 or shot == 1 and i < x:
                _column(light, i, old[i], dim)
            elif shot > 2 or shot == 2 and i < x:
                _column(light, i, new[i], dim)
        if shot < 3:
            _spot(light, x, y, 255)
            for i in (0, WIDTH - 1):
                near = 256 - abs(x - i) * 11
                j = max(1, min(HEIGHT - 2, 3 + ((y - 3) * near + 128 >> 8)))
                for k in (-1, 0, 1):
                    _spot(light, i, j + k, 255)

    return draw


def ship(old, new):
    """A spaceship shoots down the old time, and the new one marches in like invaders."""
    flip = random.getrandbits(1)

    def draw(t, light):
        at = t * 27 // 1900 - 2
        dim = _dim(t, 3200, 180)
        for i in range(WIDTH):
            x = WIDTH - 1 - i if flip else i
            lag = t - (i + 2) * 1900 // 27
            up = 0 if lag < 0 else 1 + lag * lag // 14000
            for y in range(HEIGHT):
                if old[x] >> y & 1 and (y < 4 or abs(i - at) > 2):
                    _spot(light, x, y - up, dim)
        x = WIDTH - 1 - at if flip else at
        for dx, y in ((0, 5), (-1, 6), (0, 6), (1, 6)):
            _spot(light, x + dx, y, 255)
        if t // 60 & 1:
            _column(light, x, 31, 255)
        if t > 1750:
            _show(light, new, 255, 0, min(0, (t - 1750) // 190 - 7))

    return draw


def reels(old, new):
    """A fruit machine that always lands on the time."""
    spin = []
    for i, (start, end) in enumerate(DIGITS):
        strip = [old[start:end]]
        for _ in range(4 + 2 * i):
            strip.append(render_time(random.randrange(10), 0)[5:9])
        strip.append(new[start:end])
        spin.append((start, strip, random.choice((-1, 1)), 1300 + 600 * i))

    def draw(t, light):
        _show(light, new[10:12], 60 if t // 150 & 1 else 255, 10)
        for start, strip, way, ms in spin:
            s = 256 - _go(t, 150, ms)
            at = (len(strip) - 1) * 128 * (65536 - s * s) >> 16
            k, part = divmod(at, 128)
            v = 255 if s < 90 else max(150, 255 - t)
            for n in (k, k + 1):
                if n < len(strip):
                    for x, y in _on(strip[n]):
                        _dot(light, (start + x) * 16, y * 16 + way * (part if n == k else part - 128), v)

    return draw


def flip(old, new):
    """The digits turn over one by one, like cards."""
    sideways = random.getrandbits(1)
    turns = list(enumerate(DIGITS if random.getrandbits(1) else reversed(DIGITS)))

    def draw(t, light):
        _show(light, new[10:12], 255, 10)
        for i, (start, end) in turns:
            a = _ease(_go(t, 100 + i * 380, 850)) >> 1
            c = abs(SIN[a + 64] - 128)
            mid = start * 16 + 24
            for x, y in _on((new if a > 64 else old)[start:end]):
                x, y = (start + x) * 16, y * 16
                if sideways:
                    x = mid + ((x - mid) * c >> 7)
                else:
                    y = 48 + ((y - 48) * c >> 7)
                _dot(light, x, y, min(255, 127 + c))

    return draw


def tunnel(old, new):
    """The old time flies past you, and the next comes up from far away."""
    stars = [(random.randint(-200, 200), random.randint(-60, 60), random.randrange(256)) for _ in range(14)]

    def draw(t, light):
        for x, y, z in stars:
            z = z + t // 5 & 255
            far = 280 - z
            fade = min(256 - _go(t, 2300, 400), _go(t, 0, 400))
            _dot(light, 168 + x * 120 // far, 48 + y * 120 // far, z * fade * 3 >> 10)
        s = _go(t, 100, 1300)
        if s < 256:
            size = 256 + (s * s * 7 >> 8)
            for x, y in _on(old):
                _dot(light, 168 + ((x * 16 - 168) * size >> 8), 48 + ((y * 16 - 48) * size >> 8), 255 - s * 200 // 256)
        s = 256 - _go(t, 1000, 1500)
        if s < 256:
            size = 256 - (s * s >> 8)
            for x, y in _on(new):
                _dot(light, 168 + ((x * 16 - 168) * size >> 8), 48 + ((y * 16 - 48) * size >> 8), min(255, 40 + size))

    return draw


def water(old, new):
    """It floods, and the time is different when the water goes down."""
    def draw(t, light):
        full = _ease(_go(t, 0, 1500)) - _ease(_go(t, 2000, 1500))
        face = old if t < 1750 else new
        deep = abs(t - 1750) * 200 // 1750  # how well you can see through it
        for x in range(WIDTH):
            top = 132 - (full * 160 >> 8) + ((SIN[x * 15 + t // 5 & 255] + SIN[x * 27 - t // 8 & 255] - 255) * 12 >> 8)
            for y in range(HEIGHT):
                d = y * 16 - top
                if d < -8:
                    v = 255 if face[x] >> y & 1 else 0
                elif d < 8:
                    v = 230
                else:
                    v = 24 + (SIN[x * 33 + y * 50 + t // 4 & 255] * SIN[x * 19 - t // 7 & 255] >> 10)
                    if face[x + (1 if SIN[y * 60 + t // 4 & 255] > 200 and x < WIDTH - 1 else 0)] >> y & 1:
                        v = max(v, deep)
                light[y * WIDTH + x] = v

    return draw


def burn(old, new):
    """The old time burns away, and the new one glows in the ashes."""
    lit = [(HEIGHT - 1 - i // WIDTH) * 170 + random.randint(0, 550) for i in range(SIZE)]
    glow = [(x, y, random.randint(1700, 2500)) for x, y in _on(new)]
    sparks = [(random.randint(0, 336), random.randint(200, 1700), random.randrange(256)) for _ in range(9)]

    def draw(t, light):
        for i, start in enumerate(lit):
            age = t - start
            if age < 0:
                if old[i % WIDTH] >> i // WIDTH & 1:
                    light[i] = 255
            elif age < 600:
                v = (600 - age) * 255 // 600
                light[i] = v * v >> 8
        for x, start, a in sparks:
            age = t - start
            if 0 < age < 1000:
                _dot(light, x + (SIN[a + age // 4 & 255] >> 3), 110 - age // 8, 255 - age // 4)
        for x, y, start in glow:
            s = _go(t, start, 600)
            if s:
                _spot(light, x, y, min(255, s + (SIN[start + t // 4 & 255] * (256 - s) >> 9)))

    return draw


CHANGES = [
    ("snake", snake, 4400), ("pacman", pacman, 3700), ("hole", hole, 3600), ("burst", burst, 3300),
    ("matrix", matrix, 3200), ("life", life, 4300), ("pong", pong, 3700), ("ship", ship, 3200),
    ("reels", reels, 3400), ("flip", flip, 2300), ("tunnel", tunnel, 2700), ("water", water, 3600),
    ("burn", burn, 3200),
]
