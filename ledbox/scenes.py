"""Slow, glowing pictures for the art mode.

A scene is a generator. Each time round it's sent (t, light): the milliseconds since it
began, and a black frame to draw on. `light` holds 22x7 dots of 0 to 255, which `levels`
turns into the 8 levels the LEDs have. Half of 255 is half the light, which still looks
bright, so soft edges are drawn with `_dot` and moods with values under 100.

To add one, write the generator and put it in SCENES. It's given `face`, a function that
returns the time as columns of dots, in case it wants it.

This runs on the Pico between everything else, so the parts that run for every dot stay
in whole numbers, which are much quicker there than fractions.
"""
import math
import random

from .display import HEIGHT, WIDTH

SIZE = WIDTH * HEIGHT
SIN = bytes(int(127.5 + 127.5 * math.sin(i * math.pi / 128)) for i in range(256))
_LEVELS = bytes((v * 7 + 127) // 255 for v in range(256))
# How a point between two dots is shared. Even shares look like a smudge, so it stays on
# one dot for a while and then slides quickly to the next.
_SHARE = b"\0\0\0\0\0\1\3\6\x08\x0a\x0d\x0f\x10\x10\x10\x10"


def levels(light):
    """A frame for display.paint."""
    table = _LEVELS
    return bytearray([table[v] for v in light])


def _dot(light, x, y, v):
    """Add a point of light at x, y, in sixteenths of a dot, shared between neighbours."""
    i, j, a, b = x >> 4, y >> 4, _SHARE[x & 15], _SHARE[y & 15]
    for n, row, across in ((j, 16 - b, a), (j + 1, b, a)):
        if row and 0 <= n < HEIGHT:
            at = n * WIDTH + i
            if 0 <= i < WIDTH:
                s = light[at] + (v * row * (16 - across) >> 8)
                light[at] = s if s < 255 else 255
            if across and -1 <= i < WIDTH - 1:
                s = light[at + 1] + (v * row * across >> 8)
                light[at + 1] = s if s < 255 else 255


def _ease(t):
    """0 to 256, starting and stopping gently."""
    t = 0 if t < 0 else 256 if t > 256 else t
    return t * t * (768 - 2 * t) >> 16


def _noise(w, h, cells_x, cells_y):
    """A w by h cloud texture that joins up at the edges."""
    grid = [[random.randint(0, 255) for _ in range(cells_x)] for _ in range(cells_y)]
    out = bytearray(w * h)
    for y in range(h):
        j, b = divmod(y * cells_y * 256 // h, 256)
        b = _ease(b)
        top, low = grid[j], grid[(j + 1) % cells_y]
        for x in range(w):
            i, a = divmod(x * cells_x * 256 // w, 256)
            a = _ease(a)
            k = (i + 1) % cells_x
            out[y * w + x] = (
                (top[i] * (256 - a) + top[k] * a) * (256 - b) + (low[i] * (256 - a) + low[k] * a) * b
            ) >> 16
    return out


def _stars(n):
    return [(random.randrange(SIZE), random.randrange(256), random.randint(20, 45)) for _ in range(n)]


def _twinkle(light, stars, t):
    for at, phase, speed in stars:
        light[at] = 18 + (SIN[(phase + t // speed) & 255] * 60 >> 8)


SAND_MS = 13100  # one fall and rise


def sand(face):
    """The time crumbles into a heap, then the grains fly back up as the time now."""
    def grains():
        c = face()
        return [(x * 16, y * 16) for x in range(len(c)) for y in range(HEIGHT - 1, -1, -1) if c[x] >> y & 1]

    start = -3000  # so the first fall comes soon
    here = grains()
    moves = None
    while True:
        t, light = yield
        t -= start
        if t < 5000:
            here = grains()
            for x, y in here:
                light[(y >> 4) * WIDTH + (x >> 4)] = 255
            moves = None
            continue
        if moves is None:
            heap = [0] * WIDTH
            moves = []
            for x, y in here:
                c = x >> 4
                for side in (c - 1, c + 1):  # roll off the top of a pile
                    if 0 <= side < WIDTH and heap[side] < heap[c]:
                        c = side
                moves.append([x, y, c * 16, (HEIGHT - 1 - heap[c]) * 16, x * 7 + random.randint(0, 500), 0, 0, 0])
                heap[c] += 1
            back = None
        if t < 9500:
            t -= 5000
            for x, y, hx, hy, wait, _, _, _ in moves:
                s = t - wait
                if s > 0:
                    drop = s * s // 9000  # sixteenths of a dot; much gentler than real gravity
                    if y + drop < hy:
                        x += (hx - x) * drop // (hy - y)
                        y += drop
                    else:
                        x, y = hx, hy
                _dot(light, x, y, 215)
            continue
        if back is None:  # share the grains out among the dots of the new time
            back = sorted(grains())
            moves.sort(key=lambda m: m[2])
            n = max(len(moves), len(back))
            moves = [list(moves[i * len(moves) // n]) for i in range(n)]
            for i, m in enumerate(moves):
                m[5], m[6] = back[i * len(back) // n]
                m[7] = random.randint(0, 1600)
        t -= 9500
        for _, _, hx, hy, _, x, y, wait in moves:
            s = _ease((t - wait) * 256 // 1900)
            # A little sideways swirl on the way up
            swirl = (SIN[(s + wait) & 255] - 128) * s * (256 - s) >> 17
            _dot(light, hx + ((x - hx) * s >> 8) + swirl, hy + ((y - hy) * s >> 8), 215 + (s * 40 >> 8))
        if t > 3600:
            start += SAND_MS


def helix(face):
    """A strand of DNA, turning."""
    while True:
        t, light = yield
        turn = t // 34
        for x in range(WIDTH):
            a = x * 15 + turn
            ends = []
            for a in (a & 255, a + 112 & 255):
                y = SIN[a] * 97 >> 8
                near = SIN[a + 64 & 255]
                ends.append((near, y))
            ends.sort()  # draw the far one first
            if x % 3 == 1:
                y1, y2 = sorted((ends[0][1], ends[1][1]))
                for y in range((y1 >> 4) + 1, y2 + 15 >> 4):
                    light[y * WIDTH + x] = 40
            for near, y in ends:
                v = 38 + (near * near * 255 >> 16)
                v = v if v < 255 else 255
                j, b = y >> 4, y & 15
                at = j * WIDTH + x
                light[at] = max(v * (16 - b) >> 4, light[at] if b else 0)
                if b:
                    light[at + WIDTH] = max(v * b >> 4, light[at + WIDTH])


def planet(face):
    """A ringed planet, rocking slowly so that its rings open and close."""
    cx, cy, r = 10, 3, 2.9
    ball = []
    for y in range(HEIGHT):
        for x in range(WIDTH):
            dx, dy = (x - cx) / r, (y - cy) / r
            d = dx * dx + dy * dy
            if d < 1.2:
                sun = 0.62 - 0.5 * dx - 0.25 * dy
                band = 1 if y % 2 else 0.6
                ball.append((y * WIDTH + x, int(255 * min(1, max(0.17, sun * band)))))
    # For each column, how far the ring is from its middle line, and its angle
    ring = []
    for x in range(WIDTH):
        across = (x - cx) / 9.4
        if abs(across) < 1:
            ring.append((x, int(256 * math.sqrt(1 - across * across)), int(math.acos(across) * 40.7)))
    stars = [s for s in _stars(12) if abs(s[0] % WIDTH - cx) > 5]
    while True:
        t, light = yield
        _twinkle(light, stars, t)
        tip = 8 + (SIN[t // 95 + 40 & 255] * 23 >> 8)  # how open the rings are, in sixteenths
        lean = (SIN[t // 130 & 255] - 128) * 26 >> 7
        for front in (False, True):
            for x, wide, angle in ring:
                y = cy * 16 + (wide * tip >> 8) * (1 if front else -1) + (x - cx) * lean // 9
                # Brighter clumps travel round, towards you along the front
                v = 70 + (SIN[(angle if front else 256 - angle) * 3 + t // 26 & 255] * (150 if front else 70) >> 8)
                j, b = y >> 4, _SHARE[y & 15]
                for row, part in ((j, 16 - b), (j + 1, b)):
                    if part and 0 <= row < HEIGHT:
                        at = row * WIDTH + x
                        light[at] = max(v * part >> 4, light[at] * (16 - part) >> 4)
            if not front:
                for at, v in ball:
                    light[at] = v


_SHIP = (
    "   7   ",
    "  675  ",
    " 6675  ",
    "   3   ",
    "4777774",
    " 47774 ",
)
_TAIL = (
    "6   6",
    "77 77",
    " 777 ",
    "  7  ",
    "  7  ",
    "  7  ",
)


def _sprite(light, rows, x, y):
    """Draw a picture over what's there, in sixteenths of a dot, with dark around it."""
    for solid in (True, False):
        for dy, row in enumerate(rows):
            for dx, c in enumerate(row):
                if c != " ":
                    if not solid:
                        _dot(light, x + dx * 16, y + dy * 16, int(c) * 36)
                        continue
                    i, j = (x + 8 >> 4) + dx, (y + 8 >> 4) + dy
                    if 0 <= j < HEIGHT:
                        for k in (i - 1, i, i + 1):
                            if 0 <= k < WIDTH:
                                light[j * WIDTH + k] = 0


def sea(face):
    """A night sea. A boat goes by, and later a whale dives."""
    stars = [s for s in _stars(12) if s[0] < 3 * WIDTH and s[0] % WIDTH < 16]
    swell = lambda x, t: 78 + (
        (SIN[x * 15 - t // 19 & 255] - 128) * 9 + (SIN[x * 33 + t // 31 & 255] - 128) * 5 >> 7
    )
    while True:
        t, light = yield
        _twinkle(light, stars, t)
        for at, v in ((19, 255), (20, 60), (40, 255), (41, 40), (63, 255), (64, 60)):  # a crescent moon
            light[at] = v
        for x in range(WIDTH):
            top = swell(x, t)
            j, b = top >> 4, top & 15
            at = j * WIDTH + x
            crest = 60 + (SIN[x * 15 - t // 19 + 64 & 255] * 150 >> 8)
            light[at] = crest * (16 - b) >> 4
            for y in range(j + 1, HEIGHT):
                at += WIDTH
                glint = SIN[x * 41 + t // 23 & 255] * SIN[x * 19 + y * 70 - t // 31 & 255] >> 8
                v = 30 + (glint * glint >> 9)
                if y == j + 1:
                    v = max(v, crest * b >> 4)
                light[at] = v
        lap = (t + 3000) % 46000
        if lap < 27000:
            x = lap // 58 - 112
            y = swell(min(WIDTH - 1, max(0, (x >> 4) + 3)), t) - 74
            _sprite(light, _SHIP, x, y)
        elif 30000 < lap < 39000:
            up = SIN[(lap - 30000) * 128 // 9000]  # 128 up to 255 and back
            _sprite(light, _TAIL, 112 + (lap - 30000) // 250, 112 - ((up - 128) * 98 >> 7))


def fire(face):
    """A log fire."""
    fine = _noise(WIDTH, 64, 8, 16)
    broad = _noise(WIDTH, 64, 4, 7)
    embers = [[0, -1, 0, 0] for _ in range(3)]
    while True:
        t, light = yield
        up = t // 9  # sixteenths of a dot
        slow = t // 16
        for y in range(HEIGHT):
            a = (y * 16 + up) & 1023
            ai, ab = (a >> 4) * WIDTH, a & 15
            an = (ai + WIDTH) % len(fine)
            b = (y * 16 + slow) & 1023
            bi, bb = (b >> 4) * WIDTH, b & 15
            bn = (bi + WIDTH) % len(broad)
            low = (HEIGHT - 1 - y) * 36 - 95
            for x in range(WIDTH):
                v = (fine[ai + x] * (16 - ab) + fine[an + x] * ab) * (broad[bi + x] * (16 - bb) + broad[bn + x] * bb) >> 15
                v = (v * 13 >> 3) - low
                if v > 0:
                    v = v * v >> 8
                    light[y * WIDTH + x] = v if v < 255 else 255
        for e in embers:
            age = t - e[1]
            if e[1] < 0 or age > 2600:
                e[0], e[1], e[2] = random.randint(20, 320), t + random.randint(0, 2500), random.randint(0, 255)
            elif age > 0:
                _dot(light, e[0] + (SIN[e[2] + age // 14 & 255] >> 4), 80 - age * 100 // 2600, 200 - age * 150 // 2600)


def aurora(face):
    """The northern lights."""
    stars = _stars(12)
    rays = _noise(64, 32, 21, 8)
    while True:
        t, light = yield
        _twinkle(light, stars, t)
        j, b = divmod(t, 2600)
        row, nxt = (j & 31) * 64, (j + 1 & 31) * 64
        for x in range(WIDTH):
            hem = 58 + (SIN[x * 11 + t // 60 & 255] * 40 + SIN[x * 17 - t // 90 & 255] * 14 >> 8)
            at = x + (SIN[t // 140 & 255] >> 5)
            ray = (rays[row + at] * (2600 - b) + rays[nxt + at] * b) // 2600
            ray = max(0, ray - 70) * 11 >> 3
            broad = SIN[x * 6 - t // 75 & 255]  # whole stretches fade away and come back
            ray = min(255, ray * (40 + broad) >> 7)
            tall = 40 + (ray >> 1)
            for y in range(HEIGHT):
                d = hem - y * 16  # how far above the hem
                if -16 < d < tall:
                    v = (d + 16) * 16 if d < 0 else 256 - d * 256 // tall
                    i = y * WIDTH + x
                    v = light[i] + (v * ray >> 8)
                    light[i] = v if v < 255 else 255


def rain(face):
    """Raindrops on a pond, seen from the bank."""
    far = bytes(min(255, int(8 * math.sqrt(x * x + 5 * y * y))) for y in range(HEIGHT) for x in range(WIDTH))
    drops = []  # x, y, when it lands
    due = 0
    while True:
        t, light = yield
        if t >= due:
            drops.append((random.randint(1, WIDTH - 2), random.randint(2, HEIGHT - 1), t + 700))
            due = t + random.randint(900, 2400)
        drops = [d for d in drops if t - d[2] < 4200]
        for cx, cy, lands in drops:
            age = t - lands
            if age < 0:
                y = cy * 16 + age * (cy * 16 + 16) // 700
                _dot(light, cx * 16, y, 230)
                _dot(light, cx * 16, y - 16, 70)
                continue
            r = age * 34 // 1000  # eighths of a dot
            bright = (4200 - age) * 230 // 4200
            bright = bright * bright // 230
            for y in range(HEIGHT):
                row = (y - cy if y > cy else cy - y) * WIDTH
                for x in range(WIDTH):
                    d = far[row + (x - cx if x > cx else cx - x)] - r
                    if -36 < d < 9:
                        if d > -9:
                            v = bright * (9 - (d if d > 0 else -d)) // 9
                        elif d < -18:
                            d += 27
                            v = bright * (9 - (d if d > 0 else -d)) // 20
                        else:
                            continue
                        i = y * WIDTH + x
                        v += light[i]
                        light[i] = v if v < 255 else 255


def lava(face):
    """A lava lamp."""
    blobs = [(random.randint(0, 255), random.randint(0, 255), 56 + 74 * i, 92 + 17 * i, 150 + 23 * (i * 3 % 5), size)
             for i, size in enumerate((900, 1500, 1150, 1500, 850))]
    while True:
        t, light = yield
        now = []
        for px, py, x, vx, vy, size in blobs:
            now.append((x + ((SIN[px + t // vx & 255] - 128) >> 2), -22 + (SIN[py + t // (vy >> 1) & 255] * 140 >> 8), size))
        i = 0
        for y in range(0, HEIGHT * 16, 16):
            pool = 34 * 60 // (112 - y) + 20 * 60 // (y + 22)  # wax at the bottom, a little at the top
            for x in range(0, WIDTH * 16, 16):
                f = pool
                for bx, by, size in now:
                    dx, dy = x - bx, y - by
                    f += size * 60 // (dx * dx + dy * dy + 160)
                f -= 105
                if f > 0:
                    f = f * 3 >> 1
                    light[i] = f if f < 255 else 255
                i += 1


def warp(face):
    """Drifting through the stars, then a slow surge to light speed and back."""
    def star(z):
        a = random.random() * 6.2832
        r = random.randint(260, 1300)
        return [int(math.cos(a) * r), int(math.sin(a) * r * 0.6), z]

    stars = [star(random.randint(20, 255) * 16) for _ in range(24)]
    last = 0
    while True:
        t, light = yield
        gone = min(100, t - last)
        last = t
        surge = SIN[t // 55 + 190 & 255]
        surge = surge * surge >> 8
        speed = 70 + surge  # how much nearer every 100 ms
        for i, s in enumerate(stars):
            s[2] -= speed * gone // 100
            z = s[2]
            x = 168 + s[0] * 256 // max(z, 1)
            y = 48 + s[1] * 256 // max(z, 1)
            if z < 60 or not (-60 < x < 400 and -60 < y < 160):
                stars[i] = star(4080)
                continue
            v = 40 + ((4096 - z) * 300 >> 12)
            v = v if v < 255 else 255
            tail = z + 60 + surge * 5
            x2 = 168 + s[0] * 256 // tail
            y2 = 48 + s[1] * 256 // tail
            n = max(abs(x2 - x), abs(y2 - y)) >> 4
            for k in range(min(n, 9), -1, -1):  # a streak, one dot wide, brightest at the head
                i = x + (x2 - x) * k // (n or 1) + 8 >> 4
                j = y + (y2 - y) * k // (n or 1) + 8 >> 4
                if 0 <= i < WIDTH and 0 <= j < HEIGHT:
                    at = j * WIDTH + i
                    light[at] = max(light[at], v * (n + 1 - k) // (n + 1))


def fireworks(face):
    """Fireworks over a city."""
    city = []
    x = 0
    while x < WIDTH:
        w = random.randint(2, 4)
        h = random.randint(1, 2)
        for i in range(x, min(WIDTH, x + w - (w > 2))):
            for y in range(HEIGHT - h, HEIGHT):
                city.append((y * WIDTH + i, random.randint(0, 60000), random.random() < 0.5))
        x += w
    shells = []
    due = 0
    side = 0
    while True:
        t, light = yield
        if t >= due:
            count = random.choice((8, 10, 12))
            size = random.randint(66, 104)
            turn = random.random()
            sparks = []
            for i in range(count):
                a = (i + turn) * 6.2832 / count
                sparks.append((int(math.cos(a) * size * 1.25), int(math.sin(a) * size * 0.75), random.randrange(256)))
            side = 170 - side if side else random.choice((0, 170))
            shells.append((random.randint(50, 120) + side, random.randint(28, 44), t, sparks))
            due = t + random.randint(2000, 3400)
        shells = [s for s in shells if t - s[2] < 4500]
        for at, phase, lit in city:
            light[at] = 40 if lit and (t + phase) % 60000 > 9000 else 0
        for x, y, began, sparks in shells:
            age = t - began
            if age < 1100:
                left = 1100 - age
                y += left * left * (112 - y) // 1210000
                _dot(light, x, y, 220)
                _dot(light, x, y + 16, 80)
                _dot(light, x, y + 32, 38)
                continue
            age -= 1100
            if age < 300:  # the flash
                for i in range(5 * WIDTH):
                    light[i] = max(light[i], 38)
                for dx, dy, v in ((0, 0, 255), (16, 0, 150), (-16, 0, 150), (0, 16, 150), (0, -16, 150)):
                    _dot(light, x + dx, y + dy, v)
            # Sparks shoot out, slow down in the air, then sink and die away
            out = 256 - 256 * 420 // (420 + age)
            fall = age * age // 300000
            bright = 255 if age < 1200 else max(0, 255 - (age - 1200) * 255 // 2200)
            for dx, dy, phase in sparks:
                v = bright
                if age > 1500:
                    v = v * SIN[phase + age // 3 & 255] >> 7
                _dot(light, x + (dx * out >> 8), y + (dy * out >> 8) + fall, v if v < 255 else 255)
                if age < 1300:  # a trail behind each
                    o = out * 5 >> 3
                    _dot(light, x + (dx * o >> 8), y + (dy * o >> 8), 90 * (1300 - age) // 1300)


SCENES = (
    ("sand", sand), ("fireworks", fireworks), ("sea", sea), ("helix", helix), ("fire", fire),
    ("planet", planet), ("aurora", aurora), ("rain", rain), ("lava", lava), ("warp", warp),
)
NAMES = [name for name, _ in SCENES]
