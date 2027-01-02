"""Every look the clock has, and "mega", which has a different one each minute. See faces.py."""
import random

from . import alive
from .changes import _mixed, _show
from .changes2 import Deck
from .faces import TICKS, Alarm, Drums, Look, Pong, Small, Studio, _after
from .faces2 import Blast, Bricks, Dance, Melt, Snake, Tetris
from .faces3 import Cycles, Lighthouse, Pinball, Radar, Scanner, Sonar
from .faces4 import Etch, Laser, Magnet, Printer, Scope
from .scenes import SIZE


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
            self._act.weather = self.weather
            if self._act.arrive(t, old):
                self._length = -self.FADE_MS  # no need to fade in
            elif self._skip or not last.ROLLS:
                name, change, self._length = self._deck.deal()
                while name in self.WIDE and (isinstance(last, Small) or isinstance(self._act, Small)):
                    name, change, self._length = self._deck.deal()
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
         ("dance", Dance), ("pong", Pong), ("drums", Drums), ("studio", Studio), ("alarm", Alarm), ("radar", Radar),
         ("lighthouse", Lighthouse), ("scanner", Scanner), ("sonar", Sonar), ("cycles", Cycles), ("pinball", Pinball),
         ("scope", Scope), ("etch", Etch), ("printer", Printer), ("laser", Laser), ("magnet", Magnet)]
USUAL, LIVING = "mega", "living"
NAMES = [USUAL, LIVING] + [name for name, _ in FACES[1:]]
