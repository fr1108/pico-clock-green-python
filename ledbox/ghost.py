"""The ghost layer: pictures that only a camera can see.

The display flickers between two pictures. In one, only the dots of the hidden picture are
lit; in the other, only the dots around it. Every dot is lit for just as long either way, so
an eye adds the two together and sees a plain glow. A phone filming with a fast enough shutter
catches one at a time.

They go round about 120 times a second, which can be tuned to suit a camera. Phones film at 30,
60, 120 or 240 pictures a second. At a rate just off a multiple of that, the hidden picture
drifts in and out in ordinary video: bright on dark, then dark on bright. At 120.5 that takes two
seconds. Exactly on it, the picture stands still, though it may stop part-way, where there's
nothing to see. It needs a shutter of 1/200 of a second or faster. At 240, in slow motion, the
shutter is always fast enough, and one shot has the picture and the next has its opposite, so
it's clearest when paused.

Going faster hides it better from eyes, but a phone reads its picture from top to bottom, and
more swaps in that time means more stripes across the words.

Eyes stop seeing flicker at 60 to 90 a second, so never go slower than SLOWEST. Darting your
eyes across the box can still give you a glimpse.
"""
import random

from .display import HEIGHT, WIDTH
from .eggs import GHOST, INVADER, _art, _put
from .font import render
from .scenes import SIN

# Each row is sent 6 times, twice over, for each picture, lit for these many parts. Together they make 0 to 31.
PARTS = (8, 4, 8, 2, 8, 1)
_BITS = (4, 2, 3, 1, 4, 0)  # the bit of the level that each one shows
TOP = 31
# In ticks of stream.HZ, 15 MHz:
_SEND = 169  # the least a row can take: sending 32 columns, then switching
_TICKS = 15_000_000
_ROWS = HEIGHT * len(PARTS)
LENGTH = 2 * 2 * 2 * _ROWS  # in words: 2 pictures, twice over, 2 words a row


SLOWEST, USUAL, FASTEST = 100, 120.5, 250  # times a second


def timing(hz):
    """How long one part is lit, and how long to rest after each 6, in ticks."""
    # Both pictures, twice over, are 4 lots of 7 rows sent 6 times
    spare = int(_TICKS / (4 * HEIGHT * hz) + 0.5) - _SEND * len(PARTS)
    return divmod(spare, sum(PARTS))


def weave(out, glow, picture, power, hz=USUAL):
    """Fill `out`, an array of LENGTH words, with `picture` hidden in `glow`.

    `glow` is 22x7 levels of 0 to TOP, `picture` is 22 columns of dots, and `power` is the
    brightness, from 0 to 1. `hz` is how many times a second to go round.
    """
    long, rest = timing(hz)
    planes = []
    masks = []
    at = 0
    for y in range(HEIGHT):
        p0 = p1 = p2 = p3 = p4 = mask = 0
        bit = 4  # columns 0 and 1 are the status lights
        for x in range(WIDTH):
            v = glow[at]
            at += 1
            if v & 1:
                p0 |= bit
            if v & 2:
                p1 |= bit
            if v & 4:
                p2 |= bit
            if v & 8:
                p3 |= bit
            if v & 16:
                p4 |= bit
            if picture[x] >> y & 1:
                mask |= bit
            bit <<= 1
        planes.append((p0, p1, p2, p3, p4))
        masks.append(mask)
    size = 2 * _ROWS
    second = 2 * size  # where the picture around it starts
    i = 0
    for part, bit in zip(PARTS, _BITS):
        whole = part * long
        lit = max(2, min(whole, int(whole * power + 0.5)))
        dark = whole - lit + (rest if part == 1 else 0)
        how = lit - 2 << 7 | dark << 19
        for y in range(HEIGHT):
            row = y + 1
            plane = planes[y][bit]
            mask = masks[y]
            out[i] = plane & mask
            out[second + i] = plane & ~mask
            out[i + 1] = out[second + i + 1] = how | row & 1 | (row & 2) << 1 | (row & 4) << 4
            i += 2
    out[size:second] = out[:size]
    out[second + size:] = out[second:second + size]


def glow(t):
    """What eyes see at `t` ms: a slow swell of light, never dark enough to hide nothing."""
    a, b, c = t // 47, t // 71, t // 113
    down = [SIN[y * 19 + b & 255] for y in range(HEIGHT)]
    across = [SIN[x * 9 - a & 255] + SIN[x * 5 + c & 255] for x in range(WIDTH)]
    return bytearray([10 + (d + e) * 21 // 765 for d in down for e in across])


_EYE = (
    _art("   #####   ", " ##     ## ", "#   ###   #", "#   ###   #", "#   ###   #", " ##     ## ", "   #####   "),
    _art("           ", "           ", "           ", "#         #", " ##     ## ", "   #####   ", "  #  #  #  "),
)
_HEART = _art(" ## ## ", "#######", "#######", " ##### ", "  ###  ", "   #   ", "       ")


def _place(sprite, x):
    frame = bytearray(WIDTH)
    _put(frame, sprite, x)
    return frame


def haunt(t):
    """A ghost that drifts from side to side."""
    x = t // 400 % 30
    return _place(GHOST[t // 400 & 1], x if x < 16 else 30 - x)


def eye(t):
    look = (0, 0, 2, 2, 0, -2, -2, 0)[t // 700 & 7]
    return _place(_EYE[t % 2900 > 2650], 5 + look)


def invader(t):
    return _place(INVADER[t // 500 & 1], 6 + (t // 500 & 1))


def heart(t):
    frame = _place(_HEART, 7)
    if t // 400 & 1:
        _put(frame, _HEART, 0)
        _put(frame, _HEART, 14)
    return frame


CREATURES = (haunt, eye, invader, heart)


def still(columns):
    """Something that stays put in the middle."""
    frame = _place(columns, (WIDTH - len(columns)) // 2)
    return lambda t: frame


def split(text):
    """One word at a time, and long ones in lots that fit on the screen."""
    lots = []
    for word in text.split():
        while word:
            n = len(word)
            while not _fits(word[:n]):
                n -= 1
            lots.append(word[:n])
            word = word[n:]
    return lots


def _fits(text):
    return len(render(text, narrow=True)) <= WIDTH


def write(text):
    """`text` as columns, in the biggest letters that fit."""
    for big in (render(text.upper()), render(text)):
        if len(big) <= WIDTH:
            return big
    return render(text, narrow=True)


def programme(text, face):
    """What to hide, in order: creatures, the words, and the time. `face` gives the time."""
    words = [still(write(lot)) for lot in split(text)]
    first = random.randrange(len(CREATURES))
    creature = lambda i: CREATURES[(first + i) % len(CREATURES)]
    return [creature(0)] + words + [creature(1), lambda t: face()]
