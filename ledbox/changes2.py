"""More ways for the clock to change. See changes.py."""
import math
import random

from .changes import CHANGES, DIGITS, _art, _column, _dim, _go, _mixed, _on, _pairs, _show, _spot
from .display import HEIGHT, WIDTH
from .scenes import SIN, SIZE, _dot, _ease

ENGINE = _art(
    " ##  ####",
    " ##  #  #",
    " ##  #  #",
    "#########",
    "#########",
    "#########",
    " #  #  # ",
)


def storm(old, new):
    """Three strikes of lightning."""
    left = random.getrandbits(1)
    bolts = []
    for when, x in ((500, 4 if left else 17), (1200, 17 if left else 4), (2000, 11)):
        path = []
        for y in range(HEIGHT):
            path.append((x, y))
            step = random.randint(-1, 1)
            if step and random.getrandbits(1):
                path.append((x + step, y))
            x += step
        bolts.append((when, path))

    def draw(t, light):
        dim = _dim(t, 2900, 50)
        for when, path in bolts:
            age = t - when
            if 0 <= age < 500:
                flash = (500 - age) * 120 // 500
                for i in range(SIZE):
                    light[i] = max(light[i], flash)
                if age < 90 or 150 < age < 330:
                    for x, y in path:
                        _spot(light, x, y, 255)
        for x in range(WIDTH):
            struck = t >= (2000 if 9 < x < 13 else 500 if (x < 11) == bool(left) else 1200)
            _column(light, x, (new if struck else old)[x], dim)

    return draw


def glitch(old, new):
    """The signal breaks up."""
    rows = [(0, old)] * HEIGHT
    last = -1

    def draw(t, light):
        nonlocal last
        if t // 90 != last:
            last = t // 90
            wild = min(_go(t, 0, 900), 256 - _go(t, 1300, 1100)) * 9 >> 8
            for y in range(HEIGHT):
                slip = random.randint(-wild, wild) if random.random() < 0.7 else 0
                rows[y] = slip, new if random.randrange(256) < _go(t, 500, 1300) else old
        for y, (slip, face) in enumerate(rows):
            for x in range(WIDTH):
                if face[(x + slip) % WIDTH] >> y & 1:
                    light[y * WIDTH + x] = 255 if not slip else 170
        for _ in range(min(t, 2300 - t) // 60):
            light[random.randrange(SIZE)] = random.randint(30, 200)

    return draw


def bars(old, new):
    """A burst of music."""
    notes = [(random.randrange(256), random.randint(4, 8), random.randint(5, 11)) for _ in range(WIDTH // 2)]
    peaks = [0] * len(notes)

    def draw(t, light):
        loud = min(_go(t, 200, 500), 256 - _go(t, 2500, 500))
        _show(light, old if t < 1500 else new, max(256 - _go(t, 0, 450), _go(t, 2650, 450)) * 255 >> 8)
        beat = 256 - (t % 480) * 150 // 480
        for i, (a, p, q) in enumerate(notes):
            high = (SIN[a + t // p & 255] + SIN[a * 3 + t // q & 255]) * beat * loud >> 16  # out of about 500
            high = max(0, min(HEIGHT * 16, high * 2 // 5 - 40 * loud // 256))
            peaks[i] = max(high, peaks[i] - 4)
            for y in range(HEIGHT):
                v = high - (HEIGHT - 1 - y) * 16
                if v > 0:
                    _spot(light, i * 2 + 1, y, min(16, v) * 170 >> 4)
            if peaks[i] and loud > 40:
                _spot(light, i * 2 + 1, HEIGHT - 1 - min(HEIGHT - 1, peaks[i] >> 4), 255)

    return draw


def swarm(old, new):
    """The dots take off like fireflies and settle somewhere new."""
    flies = [(x * 16, y * 16, nx * 16, ny * 16, random.randrange(256), random.randint(7, 12), random.randint(0, 600))
             for (x, y), (nx, ny) in _pairs(_mixed(_on(old)), _mixed(_on(new)))]

    def draw(t, light):
        for x, y, nx, ny, a, ms, wait in flies:
            s = _ease(_go(t, wait, 2900))
            roam = s * (256 - s) >> 7
            x += ((nx - x) * s >> 8) + ((SIN[a + t // ms & 255] - 128) * roam >> 8)
            y += ((ny - y) * s >> 8) + ((SIN[a * 3 + t // (ms - 2) & 255] - 128) * roam >> 9)
            _dot(light, x, y, 255 - (SIN[a + t // 3 & 255] * roam >> 8))

    return draw


def tilt(old, new):
    """Someone tips the clock up, and the dots slide down to one end and back."""
    way = random.choice((-1, 1))
    slide = lambda dots: sorted(dots, key=lambda d: (-way * d[0], random.random()))
    moves = []
    for i, ((x, y), (nx, ny)) in enumerate(_pairs(slide(_on(old)), slide(_on(new)))):
        end, j = divmod(i, HEIGHT)
        moves.append((x * 16, y * 16, (WIDTH - 1 - end if way > 0 else end) * 16, (HEIGHT - 1 - j) * 16,
                      nx * 16, ny * 16, i * 9))

    def draw(t, light):
        for x, y, hx, hy, nx, ny, wait in moves:
            if t < 1900:
                s = max(0, t - 100 - wait)
                gone = s * s // 2600
                far = abs(hx - x)
                if gone < far:
                    y += (hy - y) * gone // far
                    x += way * gone
                else:
                    x, y = hx, hy
            else:
                s = _ease(_go(t, 1900 + wait, 1100))
                x = hx + ((nx - hx) * s >> 8)
                y = hy + ((ny - hy) * s >> 8)
            _dot(light, x, y, 255)

    return draw


def drop(old, new):
    """New digits land on the old ones and knock them out."""
    order = list(enumerate(_mixed(DIGITS)))

    def draw(t, light):
        _show(light, new[10:12], 255, 10)
        for i, (start, end) in order:
            s = max(0, t - 100 - i * 420)
            fall = s * s // 1400  # sixteenths of a dot
            for x, y in _on(old[start:end]):
                _dot(light, (start + x) * 16, y * 16 + fall, 255)
            if fall < 128:
                up = 128 - fall
            else:  # a bounce, and a smaller one
                s -= 423
                up = s * (320 - s) // 900 if s < 320 else max(0, (s - 320) * (520 - s) // 900)
            for x, y in _on(new[start:end]):
                _dot(light, (start + x) * 16, y * 16 - up, 255)

    return draw


def radar(old, new):
    """The first sweep loses the old time, and the second finds the new."""
    first = random.randrange(256)
    angles = bytes(
        int(math.atan2(2 * (y - 3), x - 10.5) * 40.74) - first & 255 for y in range(HEIGHT) for x in range(WIDTH)
    )

    def draw(t, light):
        beam = t * 520 // 3400
        dim = _dim(t, 3800, 90)
        for i, a in enumerate(angles):
            since = beam - a
            face = new if since >= 256 else old
            v = 0
            if face[i % WIDTH] >> i // WIDTH & 1:
                if since < 0:
                    v = dim
                elif since < 256:
                    v = max(0, 255 - since * 2)  # fading like an old screen
                else:
                    v = max(dim, 511 - since)
            since &= 255
            if since < 40 and beam < 512 and beam >= a:
                v = max(v, 160 - since * 4)
            light[i] = v

    return draw


def pen(old, new):
    """The new time is written by hand."""
    path = []
    for start, end in ((0, 4), (5, 9), (10, 12), (13, 17), (18, 22)):
        left = [(start + x, y) for x, y in _on(new[start:end])]
        x, y = start, 0
        while left:  # on to the nearest dot each time
            x, y = min(left, key=lambda d: (d[0] - x) ** 2 + (d[1] - y) ** 2)
            left.remove((x, y))
            path.append((x, y))
    gone = [(x, y, random.randint(0, 500)) for x, y in _on(old)]

    def draw(t, light):
        for x, y, wait in gone:
            _spot(light, x, y, 255 - _go(t, wait, 400) * 255 // 256)
        each = 2700 // len(path)
        for i, (x, y) in enumerate(path):
            age = t - 800 - i * each
            if age < 0:
                break
            _spot(light, x, y, max(150, 255 - age // 3) if t < 3500 else 150 + (_go(t, 3500, 400) * 105 >> 8))
            if age < each:  # a spark where the pen is
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    _spot(light, x + dx, y + dy, random.randint(0, 130))

    return draw


def comet(old, new):
    """A comet blows the old time away. The new one is in its dust."""
    way = random.choice((-1, 1))
    y1, y2 = random.choice(((8, 80), (80, 8), (48, 48)))
    blown = [(x, y, random.randint(1000, 2600), random.randint(-30, 30)) for x, y in _on(old)]
    dust = [(x, y, random.randint(500, 1400), random.randrange(256)) for x, y in _on(new)]
    when = lambda x: 200 + (x if way > 0 else WIDTH - 1 - x) * 60

    def draw(t, light):
        dim = _dim(t, 3600, 200)
        for x, y, slow, lift in blown:
            s = t - when(x)
            if s < 0:
                _spot(light, x, y, dim)
            elif s < 900:
                _dot(light, x * 16 + way * (s * s // slow), y * 16 + lift * s // 500, 200 - s * 200 // 900)
        for x, y, wait, a in dust:
            s = _go(t, when(x) + wait, 700)
            if s:
                _spot(light, x, y, min(255, s) * (255 - (SIN[a + t // 3 & 255] * (256 - s) >> 8)) >> 8)
        x = (t - 200) * 16 // 60
        if x < 800:
            for k in range(15, -1, -1):
                back = x - k * 13
                y = y1 + (y2 - y1) * back // 352
                v = 255 - k * 16
                _dot(light, back if way > 0 else 336 - back, y, v)
                if k < 4:
                    for dy in (-16, 16):
                        _dot(light, back if way > 0 else 336 - back, y + dy, 130 - k * 32)

    return draw


def melt(old, new):
    """The old time runs down the screen."""
    waits = [random.randint(100, 500)]
    while len(waits) < WIDTH:
        waits.append(max(0, min(800, waits[-1] + random.choice((-170, -90, 90, 170)))))

    def draw(t, light):
        for x, wait in enumerate(waits):
            s = max(0, t - wait)
            down = s * s // 9000 + s // 60  # sixteenths of a dot
            for y in range(HEIGHT):
                if y * 16 < down - 24 and new[x] >> y & 1:
                    _spot(light, x, y, 255)
                if old[x] >> y & 1:
                    _dot(light, x * 16, y * 16 + down, 255)
            if down:  # a wet edge
                _dot(light, x * 16, down - 16, 75)

    return draw


def zip_(old, new):
    """Rows slide past each other."""
    way = random.choice((-1, 1))
    waits = [abs(y - 3) * 170 for y in range(HEIGHT)] if random.getrandbits(1) else [y * 100 for y in range(HEIGHT)]
    before, after = _on(old), _on(new)

    def draw(t, light):
        for dots, begin in ((before, 0), (after, -384)):
            for x, y in dots:
                s = begin + (_ease(_go(t, 100 + waits[y], 1700)) * 384 >> 8)
                if -400 < s < 400:
                    _dot(light, x * 16 + (s if y & 1 else -s) * way, y * 16, 255)

    return draw


def train(old, new):
    """A steam train pushes the old time off and pulls the new one in."""
    engine = _on(ENGINE)
    before, after = _on(old), _on(new)

    def draw(t, light):
        s = 256 - _go(t, 100, 3900)
        s = 256 - (s * s >> 9) - (s >> 1)
        at = 368 - (544 * s >> 8)  # the front, in sixteenths; it stops 11 columns off the edge
        for dots, by, v in ((before, min(0, at - 368), max(190, 255 - t // 4)), (after, at + 176, 190), (engine, at, 255)):
            for x, y in dots:
                x = x * 16 + by
                if -16 < x < 352:
                    if y == 6 and v == 255:
                        x += (at >> 4) % 3 * 16 - 16  # wheels
                    _dot(light, x, y * 16, v if s < 230 else v + (255 - v) * (s - 230) // 26)
        if at < 330:  # the coupling
            for x in (9, 10):
                _dot(light, at + x * 16, 80, 90)

    return draw


def _pieces(left):
    """Cut some dots into pieces of up to 4 that touch, lowest first."""
    pieces = []
    while left:
        piece = [max(left, key=lambda d: d[1])]
        for x, y in piece:
            for dot in left:
                if len(piece) < 4 and dot not in piece and abs(dot[0] - x) < 2 and abs(dot[1] - y) < 2:
                    piece.append(dot)
        left = [d for d in left if d not in piece]
        pieces.append(piece)
    return pieces


def blocks(old, new):
    """The old rows clear, and the new time is stacked up from falling pieces."""
    pieces = []
    for start, end in DIGITS + ((10, 12),):
        pieces += _pieces([(start + x, y) for x, y in _on(new[start:end])])
    pieces.sort(key=lambda p: random.random() - p[0][1])

    def draw(t, light):
        for y in range(HEIGHT):
            age = t - 100 - (HEIGHT - 1 - y) * 90
            for x in range(WIDTH):
                if age < 0 and old[x] >> y & 1:
                    _spot(light, x, y, 255)
                elif 0 <= age < 260:
                    _spot(light, x, y, 255 - age)
        for i, piece in enumerate(pieces):
            left = 800 + i * 1700 // len(pieces) + 490 - t
            if left < 490:
                for x, y in piece:
                    _spot(light, x, y - (left + 69) // 70 if left > 0 else y, 255 if left > -120 else 210)
        if t > 3000:
            _show(light, new, 210 + (_go(t, 3000, 200) * 45 >> 8))

    return draw


def ripple(old, new):
    """A stone in a pond. The new time is under the first wave."""
    cx, cy = random.randint(1, WIDTH - 2), random.randint(1, HEIGHT - 2)
    far = [int(14 * math.sqrt((x - cx) ** 2 + 2 * (y - cy) ** 2)) for y in range(HEIGHT) for x in range(WIDTH)]
    late = max(far)

    def draw(t, light):
        edge = (t - 400) * (late + 230) // 2500
        if t < 400:
            _dot(light, cx * 16, cy * 16 - (400 - t) * (cy * 16 + 32) // 400, 255)
        for i, d in enumerate(far):
            d = edge - d
            v = 0
            if (new if d > 0 else old)[i % WIDTH] >> i // WIDTH & 1:
                v = 130 + min(125, max(0, d - 130)) if d > 0 else 255 - _go(t, 0, 400) * 100 // 256
            for behind, strong in ((0, 255), (55, 150), (110, 80)):
                near = 20 - abs(d - behind)
                if near > 0:
                    v = max(v, strong * near // 20)
            light[i] = v

    return draw


def pulse(old, new):
    """The old time flatlines. A few heartbeats later there's a new one."""
    beat = b"\3\3\2\3\3\0\6\2\3\3\3"  # the row for each column of it

    def draw(t, light):
        flat = min(_go(t, 100, 500), 256 - _go(t, 3000, 500))
        flat = _ease(flat)
        if flat < 256:
            for x, y in _on(old if t < 1500 else new):
                _dot(light, x * 16, 48 + ((y * 16 - 48) * (256 - flat) >> 8), 255 - flat // 2)
        if flat > 200:
            head = (t - 600) * 58 // 2400  # columns
            for x in range(WIDTH):
                back = (head - x) % 29
                v = max(40, 255 - back * 14) if head - x >= 0 else 40
                k = x - 5
                y, y2 = 3, 3
                if head >= x and 0 <= k < 11:
                    y, y2 = beat[k], beat[k - 1] if k else 3
                for j in range(min(y, y2 + (y2 < y)), max(y, y2 - (y2 > y)) + 1):
                    _spot(light, x, j, v)

    return draw


def torch(old, new):
    """The lights go out. Someone looks for the time with a torch."""
    a = random.randrange(256)

    def draw(t, light):
        lamp = _dim(t, 3800, 0)
        x = 168 + ((SIN[a + t // 11 & 255] - 128) * 170 >> 7)
        y = 48 + ((SIN[a * 3 + t // 7 & 255] - 128) * 44 >> 7)
        on = min(_go(t, 350, 250), 256 - _go(t, 3300, 300))
        for i in range(SIZE):
            j, k = divmod(i, WIDTH)
            dx, dy = k * 16 - x, j * 16 - y
            d = 256 - (dx * dx + dy * dy) * 256 // 4500
            lit = (old if t < 1700 else new)[k] >> j & 1
            v = lamp if lit else 0
            if d > 0:
                v = max(v, (min(255, d * 2) if lit else d // 6) * on >> 8)
            light[i] = v

    return draw


def rocket(old, new):
    """The old digits blast off, and the new ones land."""
    order = list(enumerate(_mixed(DIGITS)))

    def draw(t, light):
        _show(light, new[10:12], 255, 10)
        for i, (start, end) in order:
            go = t - 200 - i * 260
            up = max(0, go) ** 2 // 4500
            down = 3000 - go
            for face, high, burning in ((old, up, go > -200 and up < 200),
                                        (new, max(0, down - 700) ** 2 // 9000, 600 < down < 1900)):
                if high < 200 and (face is old or down < 2100):
                    for x, y in _on(face[start:end]):
                        _dot(light, (start + x) * 16, y * 16 - high, 255)
                    if burning:
                        for x in (1, 2):
                            for y in range(1, 4):
                                _dot(light, (start + x) * 16, 96 - high + y * 16, random.randint(60, 255) // y)

    return draw


CHANGES += [
    ("storm", storm, 2900), ("glitch", glitch, 2500), ("bars", bars, 3100), ("swarm", swarm, 3600),
    ("tilt", tilt, 3600), ("drop", drop, 2700), ("radar", radar, 3800), ("pen", pen, 3900),
    ("comet", comet, 3600), ("melt", melt, 2400), ("zip", zip_, 2400), ("train", train, 4000),
    ("blocks", blocks, 3200), ("ripple", ripple, 2900), ("pulse", pulse, 3600), ("torch", torch, 3800),
    ("rocket", rocket, 3900),
]
NAMES = [name for name, _, _ in CHANGES]


class Deck:
    """Deals out changes so that each has a long rest before it comes round again."""

    def __init__(self):
        self._waiting = _mixed(range(len(CHANGES)))

    def deal(self):
        n = self._waiting.pop(random.randrange(4))
        self._waiting.append(n)
        return CHANGES[n]
