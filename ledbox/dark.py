"""Put Out the Light: a flock of lights that will only tell you the time in the dark.

`Shade` turns the light sensor into something you can play, and `Flock` moves the lights.
The mode that joins them up is `Dark`, in modes.py.

The sensor looks out of the right-hand end of the case, above the USB socket, so that is
where a hand goes. All it knows is how much light arrives. It's a light-dependent resistor
under a 100k resistor, so the readings are squashed together at both ends, and everything
here is done in stops instead: each stop is the sensor's resistance doubling. That way a
hand looks about the same in a bright room as in a dim one.
"""
import math
import random

from .display import HEIGHT, WIDTH
from .scenes import SIN

HAND = 1.6  # stops of shade that count as a hand right over the sensor
# Stops to become dark, and to stop. On the real clock in the afternoon, a hand against the
# end was 1.6 to 2.3, and one a few centimetres away was 0.8 to 1.1.
COVER, UNCOVER = 1.25, 0.95
NIGHT, MORNING = 3.1, 2.6  # so dark that there's no light left to put out; about 58700 and 56300
SETTLE_MS = 90_000  # shaded for this long, it must be the room and not a hand


def stops(reading):
    return math.log(max(reading, 64) / max(65536 - reading, 64)) / math.log(2)


class Shade:
    """What is happening to the light. Call `update` often, then read the attributes."""

    def __init__(self, reading):
        self.now = self.room = stops(reading)  # the light, and the light without a hand
        self.dark = self.now > NIGHT
        self.lean = 0  # how near a hand is, 0 to 256
        self.glare = 0  # how much brighter than the room, such as a torch, 0 to 256
        self.held = 0  # how long it has been dark, in ms

    def update(self, reading, ms):
        self.now += (stops(reading) - self.now) * min(1, ms / 70)
        over = self.now - self.room
        if self.dark:
            self.held += ms
            self.dark = over > UNCOVER or self.now > MORNING
        elif over > COVER or self.now > NIGHT:
            self.dark = True
            self.held = 0
        # Get used to more light in a few seconds. Dusk takes longer, and a hand much longer,
        # or lingering near it would use up the shade that covering it needs.
        if over < 0:
            slow = 2500
        elif not self.dark:
            slow = 25_000 if over < 0.35 else 200_000
        else:
            slow = 8000 if self.held > SETTLE_MS else 0
        if slow:
            self.room += over * min(1, ms / slow)
        self.lean = max(0, min(256, int((over - 0.12) * 256 / HAND)))
        self.glare = max(0, min(256, int((-over - 0.4) * 200)))

    def room_reading(self):
        """What the sensor would say without the hand, for the automatic brightness."""
        r = math.pow(2, self.room)
        return int(65535 * r / (1 + r))


MOTES = 64  # the most dots a time can have, which is at 08:08
STEP_MS = 40
ASK_MS = 45_000
_W, _H = WIDTH << 8, HEIGHT << 8  # places and speeds are in 256ths of a dot
_WAVE = 45  # ms for the dark, or the light, to cross one column
# How lights form the digits: a spring with just enough drag not to overshoot
_PULL, _DRAG = 7, 82


class Flock:
    """64 lights. Each is a list: where it is, its speed, its angle, speed and distance out
    in the flock, its home among the digits, and whether it's loose from there."""

    def __init__(self):
        self.motes = []
        for i in range(MOTES):
            side = random.choice((-100, _W - 156))  # they wander in from both sides
            k = i // 3  # laid out like the seeds of a sunflower, which leaves no gaps or clumps
            out = int(256 * math.pow((k + 0.5) / 22, 0.65))
            self.motes.append([side, random.randint(0, _H), 0, 0, k * 158 & 255, 40 + i % 3 * 17, out, 0, True])
        self.time = 0  # ms
        self.turn = 0  # how far round the flock has gone
        self.stir = 0  # 0 to 256; waving at it winds it up
        self.dark = False
        self.since = 0  # when it last became dark or light
        self.power = 0  # of the last burst
        self._last_lean = 0
        self._touched = 0  # when it was last played with
        self._columns = None

    def aim(self, columns):
        """Share the lights out among the dots of the time."""
        if columns == self._columns:
            return
        self._columns = columns
        dots = [(x << 8, y << 8) for x in range(len(columns)) for y in range(HEIGHT) if columns[x] >> y & 1]
        # Left to right in both, so that they flow into place without crossing over
        for i, m in enumerate(sorted(self.motes, key=lambda m: m[0])):
            m[7] = dots[i * len(dots) // MOTES]

    def step(self, dark, lean=0, glare=0, held=0):
        """Move everything on by STEP_MS."""
        self.time += STEP_MS
        if dark != self.dark:
            self.dark = dark
            self.since = self.time
            if not dark:  # the longer it was held, the harder they fly
                self.power = 90 + min(held, 9000) * 330 // 9000
        since = self.time - self.since
        moved = lean - self._last_lean
        self._last_lean = lean
        if not dark:
            self.stir = min(256, self.stir + (moved if moved > 0 else -moved) // 3 + (glare >> 5))
        self.stir -= (self.stir + 63) >> 6
        self.turn = (self.turn + 26 + (self.stir >> 1)) % (16384 << 5)  # where every orbit lines up
        # Left alone, they go over to the sensor now and then, as if to ask for a hand
        if lean > 20 or dark:
            self._touched = self.time
        ask = (self.time - self._touched) % ASK_MS - ASK_MS + 7000
        if ask > 0:
            lean = max(lean, (SIN[ask * 255 // 7000 - 64 & 255]) * 5 >> 3)

        t = self.time
        turn = self.turn >> 5
        # Three glows that keep meeting and parting. All of them come to a hand.
        middles = []
        for a, b in ((t // 91, t // 73), (t // 117 + 90, t // 61 + 90), (t // 143 + 170, t // 83 + 180)):
            x = 2688 + (SIN[a & 255] - 128) * 17
            y = 768 + (SIN[b & 255] - 128) * 4
            middles.append((x + ((5000 - x) * lean >> 8), y + ((768 - y) * lean >> 8)))
        wide = (SIN[t // 83 & 255] * 2 + 540 + self.stir * 3) * (300 - lean) >> 8
        tall = (SIN[t // 59 + 70 & 255] + 430) * (340 - lean) >> 8
        slant = SIN[t // 127 & 255] - 128
        front = _W - since * 256 // _WAVE  # where the dark or light has reached, from the right
        power = self.power

        for i, m in enumerate(self.motes):
            x, y, vx, vy, place, orbit, out, home, loose = m
            if dark:
                if loose and x > front:
                    m[8] = loose = False
            elif not loose and x > front:  # the light hits it
                m[8] = loose = True
                vx -= power + random.randint(0, power)
                vy += (random.randint(-power, power) >> 1) + ((y - 768) * power >> 11)
            if loose:
                a = place + (turn * orbit >> 6)
                across = (SIN[a & 255] - 128) * out >> 8
                cx, cy = middles[i % 3]
                tx = cx + (across * wide >> 7)
                ty = cy + (((SIN[a + 64 & 255] - 128) * out >> 8) * tall + across * slant * 3 >> 7)
                vx += ((tx - x) * 3 >> 9) - (vx * 26 >> 8) - (glare * (x + 1200) >> 15)
                vy += ((ty - y) * 3 >> 8) - (vy * 30 >> 8)
            else:
                dx, dy = home[0] - x, home[1] - y
                if -40 < dx < 40 and -40 < dy < 40 and -24 < vx < 24 and -24 < vy < 24:
                    x, y = home
                    vx = vy = 0
                else:
                    vx += (dx * _PULL >> 8) - (vx * _DRAG >> 8)
                    vy += (dy * _PULL >> 8) - (vy * _DRAG >> 8)
            m[0], m[1], m[2], m[3] = x + vx, y + vy, vx, vy

    def draw(self, light, lean=0, glare=0, held=0):
        """Add the lights to `light`, 22x7 dots of 0 to 255."""
        soft = 56 + (lean >> 2) + (glare >> 2) + (self.stir >> 3)
        breath = self.time // 11
        full = held > 3000  # settled, so let it breathe
        for x, y, vx, vy, place, _, _, home, loose in self.motes:
            if loose:
                v = soft + (SIN[place * 5 + breath & 255] >> 3)
            else:
                far = abs(home[0] - x) + abs(home[1] - y)
                if far:
                    v = 255 - (far >> 3) if far < 1200 else 105
                else:
                    v = 255
                    if full:  # a slow swell runs through the digits from the right
                        v = 165 + (SIN[(x >> 5) + breath // 2 & 255] * 90 >> 8)
            i, a = x >> 8, x & 255
            j, b = y >> 8, y & 255
            for row, share in ((j, 256 - b), (j + 1, b)):
                if share and 0 <= row < HEIGHT:
                    s = v * share >> 8
                    at = row * WIDTH + i
                    if 0 <= i < WIDTH:
                        n = light[at] + (s * (256 - a) >> 8)
                        light[at] = n if n < 255 else 255
                    if a and -1 <= i < WIDTH - 1:
                        n = light[at + 1] + (s * a >> 8)
                        light[at + 1] = n if n < 255 else 255
