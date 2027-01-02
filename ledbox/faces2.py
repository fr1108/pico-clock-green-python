"""More looks for the clock, and "mega", which has a different one every minute. See faces.py."""
import random

from . import alive
from .changes import DIGITS, _column, _go, _mixed, _on, _pairs, _show, _spot
from .changes2 import Deck, _pieces
from .display import HEIGHT, WIDTH
from .faces import TICKS, Alarm, Drums, Look, Pong, Small, Studio, _after
from .scenes import SIN, SIZE, _dot, _ease


class Stunt(Look):
    """Something happens to the digits every so often, and whenever the time changes.

    `plan` is like one of the changes in changes.py. It's given the old and new time, often the same.
    """

    FIRST = 9000  # how far into the minute the first one is
    EVERY = 16000

    def __init__(self, h24=True):
        super().__init__(h24)
        self._stunt = None  # what's going on
        self._key = None  # which one it is

    def busy(self, t):
        return self._stunt is not None

    def draw(self, light, t, h, m, ms):
        new = self._keep(t, h, m)
        columns = self.face(h, m)
        n, gone = divmod(ms - self.FIRST, self.EVERY)
        if new and self._was != self._now:
            self._played = None  # the change matters more
        for key, age in ((("played", self._played), self._age(t, self._played)),
                         (("changed", self._changed), self._age(t, self._changed) if self._was != self._now else 99999),
                         (("due", n), gone if n >= 0 and ms - gone + self.LASTS < 57000 else 99999)):
            if age < self.LASTS:
                if key != self._key:
                    self._key = key
                    self._stunt = self.plan(self.face(*self._was) if key[0] == "changed" else columns, columns)
                self._stunt(age, light)
                return
        self._stunt = None
        self.rest(light, t, columns)
        colon = 255 - (ms % 1000) * 170 // 1000
        for y in (1, 2, 4, 5):
            light[y * WIDTH + 10] = light[y * WIDTH + 11] = colon

    def rest(self, light, t, columns):
        _show(light, columns)


class Melt(Stunt):
    """The digits melt into a puddle on the ground, which builds them up again."""

    LASTS = 5000

    def rest(self, light, t, columns):
        """Still a little soft: warm light runs down them."""
        for x, c in enumerate(columns):
            for y in range(HEIGHT):
                if c >> y & 1:
                    light[y * WIDTH + x] = 150 + (SIN[t // 8 - y * 30 + x * 9 & 255] * 105 >> 8)

    def plan(self, old, new):
        waits = [random.randint(0, 500)]
        while len(waits) < WIDTH:
            waits.append(max(0, min(700, waits[-1] + random.choice((-210, -110, 110, 210)))))
        order = [n * 180 for n in _mixed(range(5))]  # which digit gets up first
        before, after = _on(old), _on(new)

        def draw(t, light):
            tall = []
            for x, wait in enumerate(waits):
                if t < 2500:
                    s = _go(t, wait, 1500)
                    s = 256 - (s * s >> 8)
                else:
                    s = _ease(_go(t, 2900 + order[x * 5 // WIDTH], 1200))
                tall.append(s)
            # The puddle is as deep as what has gone into it
            deep = (256 * WIDTH - sum(tall)) * 30 // WIDTH >> 8
            for x in range(WIDTH):
                top = 112 - deep - ((SIN[x * 21 + t // 4 & 255] + SIN[x * 34 - t // 6 & 255] - 255) * deep >> 10)
                for y in range(HEIGHT - 3, HEIGHT):
                    v = (y * 16 + 16 - top) * 16
                    if v > 0:
                        light[y * WIDTH + x] = min(150, v * 150 >> 8)
            for x, y in before if t < 2500 else after:
                s = tall[x]
                if s > 12:
                    _dot(light, x * 16, 96 - ((96 - y * 16) * s >> 8), 255)

        return draw


class Blast(Stunt):
    """The digits blow up. The bits rain down, lie about on the ground, then fly back together."""

    LASTS = 4600

    def rest(self, light, t, columns):
        """Hot, with the odd flicker."""
        _show(light, columns, 225 + (SIN[t // 6 & 255] * 30 >> 8))

    def plan(self, old, new):
        cx, cy = random.choice((40, 168, 296)), 72
        bits = []
        for (x, y), (nx, ny) in _pairs(_on(old), _on(new)):
            x, y = x * 16, y * 16
            bits.append((x, y, (x - cx) * random.randint(50, 130) // 128 + random.randint(-60, 60),
                         -random.randint(40, 200), nx * 16, ny * 16, random.randint(0, 500)))

        def draw(t, light):
            if t < 500:  # about to blow
                shake = random.choice((-1, 0, 1)) if t > 150 else 0
                _show(light, old, 255, shake if t & 64 else 0, 0 if t & 64 else shake)
                return
            s = t - 500
            flash = 255 - s * 255 // 350
            if flash > 0:
                for i in range(SIZE):
                    d = abs(i % WIDTH * 16 - cx) + abs(i // WIDTH * 16 - cy)
                    light[i] = max(0, flash - abs(d - s) // 2)
            for x, y, dx, dy, nx, ny, wait in bits:
                back = _ease(_go(t, 2700 + wait, 1100))
                x += dx * min(s, 1100) // 700
                y = min(96, y + dy * s // 500 + s * s // 3600)
                x %= 704  # off the walls
                x = x if x <= 336 else max(0, 672 - x) if x < 688 else 0
                v = 255 if back > 200 or s < 300 else 110 + (SIN[wait + t // 5 & 255] * 110 >> 8)
                _dot(light, x + ((nx - x) * back >> 8), y + ((ny - y) * back >> 8), v)

        return draw


class Tetris(Stunt):
    """One digit at a time clears, and is stacked up again from falling pieces."""

    LASTS = 4400
    FIRST = 7000
    EVERY = 6000
    GAP_MS = 400  # between one digit and the next

    def __init__(self, h24=True):
        super().__init__(h24)
        self._turn = random.randrange(4)  # the digit done last
        self._all = False  # whether to do all of them next

    def play(self, t):
        self._all = True
        super().play(t)

    def plan(self, old, new):
        doing = [n for n, (a, b) in enumerate(DIGITS) if old[a:b] != new[a:b]]
        if self._all:
            doing, self._all = [0, 1, 2, 3], False
        elif not doing:
            self._turn = (self._turn + random.randint(1, 3)) % 4
            doing = [self._turn]
        digits = []
        for i, n in enumerate(doing):
            start, end = DIGITS[n]
            pieces = [(p, random.choice((-2, -1, 1, 2)))
                      for p in _pieces([(start + x, y) for x, y in _on(new[start:end])])]
            digits.append((i * self.GAP_MS, start, end, pieces))
        still = bytearray(new)
        for _, start, end, _ in digits:
            for x in range(start, end):
                still[x] = 0

        def draw(t, light):
            _show(light, still)
            for wait, start, end, pieces in digits:
                s = t - wait
                if s < 500:  # the old one flashes, then goes
                    if s < 0 or s // 90 & 1:
                        for x in range(start, end):
                            for y in range(HEIGHT):
                                if old[x] >> y & 1:
                                    light[y * WIDTH + x] = 255
                    continue
                step = 2100 // len(pieces)
                for i, (piece, aside) in enumerate(pieces):
                    left = 500 + i * step + 560 - s  # until it lands
                    if left < 560:
                        up = (left + 79) // 80 if left > 0 else 0
                        for x, y in piece:
                            _spot(light, x + (aside if up > 4 else 0), y - up, 255 if left > -150 else 215)

        return draw


class Bricks(Look):
    """A ball bounces about, knocking bricks out of the digits. They soon grow back."""

    GROW_MS = 2600

    def __init__(self, h24=True):
        super().__init__(h24)
        self._balls = [self._ball()]
        self._out = {}  # when each brick was hit, by place
        self._last = None

    @staticmethod
    def _ball():
        return [10.5, 3.0, random.choice((-1, 1)) * 0.0085, random.choice((-1, 1)) * random.uniform(0.004, 0.007)]

    def play(self, t):
        if len(self._balls) < 4:
            self._balls.append(self._ball())

    def enter(self, t):
        pass  # one ball is enough to start with

    def draw(self, light, t, h, m, ms):
        if self._keep(t, h, m):
            self._balls = self._balls[:1]
            self._out = {}
        columns = self.face(h, m)
        gone = min(100, t - self._last & TICKS) if self._last is not None else 0
        self._last = t
        out = self._out
        for place in [p for p, since in out.items() if t - since & TICKS > self.GROW_MS]:
            del out[place]
        _show(light, columns, 165)
        for place, since in out.items():
            age = (t - since & TICKS) * 256 // self.GROW_MS
            light[place] = 70 - age * 3 if age < 16 else 20 + (age * age * 145 >> 16)

        def brick(x, y):
            i, j = int(x + 0.5), int(y + 0.5)
            if 0 <= i < WIDTH and 0 <= j < HEIGHT and columns[i] >> j & 1 and not 9 <= i <= 12:
                place = j * WIDTH + i
                if place not in out:
                    out[place] = t
                    return True
            return False

        for ball in self._balls:
            x, y, dx, dy = ball
            nx, ny = x + dx * gone, y + dy * gone
            if not 0 <= nx <= WIDTH - 1:
                dx, nx = -dx, x
            if not 0 <= ny <= HEIGHT - 1:
                dy, ny = -dy, y
            if brick(nx, y):
                dx, nx = -dx, x
            if brick(nx, ny):
                dy, ny = -dy, y
            ball[:] = nx, ny, dx, dy
            i, j = int(nx * 16), int(ny * 16)
            _dot(light, i - int(dx * 1100), j - int(dy * 1100), 70)
            _dot(light, i, j, 255)


class Dance(Look):
    """The digits nod along to a beat. Middle doubles it for a while."""

    LASTS = 4000
    BEAT_MS = 480
    # Which digits go down on each of 4 beats, a bit for each. The moves change every 8 beats
    MOVES = ((5, 10, 5, 10), (1, 2, 4, 8), (3, 12, 3, 12), (15, 0, 15, 0), (9, 6, 9, 6), (8, 4, 2, 1), (15, 15, 5, 10))

    def enter(self, t):
        pass

    def draw(self, light, t, h, m, ms):
        self._keep(t, h, m)
        beat, part = divmod(ms, self.BEAT_MS // 2 if self._age(t, self._played) < self.LASTS else self.BEAT_MS)
        down = self.MOVES[beat // 8 % len(self.MOVES)][beat & 3] if part < 230 else 0
        columns = self.face(h, m)
        for n, (start, end) in enumerate(DIGITS):
            low = down >> n & 1
            for x in range(start, end):
                _column(light, x, alive.duck(columns[x:x + 1], low)[0], 255 if low else 195)
        _column(light, 10, 0x36, 255 - part // 3)
        _column(light, 11, 0x36, 255 - part // 3)


class Snake(Small):
    """The old phone game, played round the outside of the time."""

    STEP_MS = 130
    LONGEST = 18

    def __init__(self, h24=True):
        super().__init__(h24)
        # Everywhere but the boxes that the digits are in
        self._free = {y * WIDTH + x for y in range(HEIGHT) for x in range(WIDTH)
                      if y in (0, HEIGHT - 1) or not any(a <= x < a + 3 for a in (2, 6, 13, 17))}
        self._body = [WIDTH + 10]  # its head is first
        self._long = 5
        self._food = self._last = None
        self._path = []

    def enter(self, t):
        pass

    def play(self, t):
        self._long = min(self.LONGEST, self._long + 4)

    def _next_to(self, place):
        x = place % WIDTH
        return [p for p in (place - WIDTH, place + WIDTH, place - 1 if x else -1, place + 1 if x < WIDTH - 1 else -1)
                if p in self._free]

    def _find(self):
        """The way to the food, last step first, without going through itself."""
        head = self._body[0]
        came = {head: None}
        edge = [head]
        while edge and self._food not in came:
            further = []
            for place in edge:
                for p in self._next_to(place):
                    if p not in came and p not in self._body:
                        came[p] = place
                        further.append(p)
            edge = further
        path, at = [], self._food
        while at is not None and at in came and at != head:
            path.append(at)
            at = came[at]
        return path

    def _step(self):
        if self._food is None:
            self._food = random.choice([p for p in self._free if p not in self._body])
            self._path = self._find()
        if not self._path:  # stuck, so go anywhere
            ways = self._next_to(self._body[0])
            self._body.insert(0, random.choice([p for p in ways if p not in self._body] or ways))
            self._path = self._find()
        else:
            self._body.insert(0, self._path.pop())
        if self._body[0] == self._food:
            self._food = None
            self._long += 2
            if self._long > self.LONGEST:
                self._long = 5
        # It shrinks a little at a time
        del self._body[max(self._long, len(self._body) - 2):]

    def draw(self, light, t, h, m, ms):
        self._keep(t, h, m)
        if self._last is None or t - self._last & TICKS > 1000:
            self._last = t
        while t - self._last & TICKS >= self.STEP_MS:
            self._last = self._last + self.STEP_MS & TICKS
            self._step()
        _show(light, self.face(h, m))
        for i, place in enumerate(self._body):
            light[place] = 190 if not i else max(45, 120 - i * 6)
        if self._food is not None:
            light[self._food] = 255 if t // 160 & 1 else 90


class Living(Look):
    """The living clock, for when it takes a turn in mega."""

    def __init__(self, h24=True):
        super().__init__(h24)
        self._alive = alive.Face()

    def face(self, h, m):
        return self._alive.squeeze(super().face(h, m))

    def draw(self, light, t, h, m, ms):
        if self._keep(t, h, m):
            self._columns, self._next = super().face(h, m), super().face(*_after(h, m))
        self._alive.weather(self.weather)
        self._alive.draw(light, t, self._columns, ms % 1000, 60000 - ms, self._next)


class Mega(Look):
    """All of them. Each minute one turns into another, in one of the ways in changes.py.

    Middle goes on to another straight away.
    """

    FADE_MS = 600
    WIDE = "reels", "drop", "pen", "rocket"  # changes that would leave bits of small digits behind

    def __init__(self, h24=True):
        super().__init__(h24)
        self._deck = Deck()
        self._waiting = _mixed([Living] + [Look for _, Look in FACES if Look is not Mega])
        self._act = self._change = None
        self._length = self._began = 0
        self._skip = False

    def enter(self, t):
        pass

    def play(self, t):
        self._skip = True

    def busy(self, t):
        return self._skip or self._change is not None or self._act is not None and self._act.busy(t)

    def _deal(self):
        """Another look. Each waits for most of the others before it comes round again."""
        Look = self._waiting.pop(random.randrange(3))
        self._waiting.append(Look)
        return Look(self.h24)

    def draw(self, light, t, h, m, ms):
        new = self._keep(t, h, m)
        if not self._act:
            self._act = self._deal()
        elif new or self._skip:
            last = self._act
            old = last.face(*self._was if new else self._now)
            self._act = self._deal()
            self._began = t
            self._length = 0
            if self._skip or not last.ROLLS:
                name, change, self._length = self._deck.deal()
                while name in self.WIDE and (isinstance(last, Small) or isinstance(self._act, Small)):
                    name, change, self._length = self._deck.deal()
                self._act.weather = self.weather
                self._change = change(old, self._act.face(h, m))
            self._skip = False
        age = t - self._began & TICKS
        if self._change:
            if age < self._length:
                self._change(age, light)
                return
            self._change = None
        act = self._act
        act.weather = self.weather
        act.draw(light, t, h, m, ms)
        s = age - self._length
        if 0 <= s < self.FADE_MS:  # from the plain time, where the change ended
            s = s * 256 // self.FADE_MS
            plain = bytearray(SIZE)
            _show(plain, act.face(h, m))
            for i, v in enumerate(plain):
                light[i] = light[i] * s + v * (256 - s) >> 8


FACES = [("mega", Mega), ("melt", Melt), ("blast", Blast), ("tetris", Tetris), ("snake", Snake), ("bricks", Bricks),
         ("dance", Dance), ("pong", Pong), ("drums", Drums), ("studio", Studio), ("alarm", Alarm)]
USUAL, LIVING = "mega", "living"
NAMES = [USUAL, LIVING] + [name for name, _ in FACES[1:]]
