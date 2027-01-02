"""The things the box can show.

To add one, write a class with a `name` and an async `show(box)`, and add it to
MODES. `show` draws one turn and returns; the box then moves on, or calls it again
if that mode has been picked. A mode with nothing to show should just return False.
"""
import asyncio
import time
from array import array

from . import faces2, ghost, scenes
from .alive import Face
from .changes2 import Deck
from .dark import STEP_MS, Flock, Shade
from .display import FULL, WIDTH, blank
from .feeds import describe
from .font import render, render_number, render_time
from .story import Story

ICONS = {
    "sun": b"\x08\x2a\x1c\x7f\x1c\x2a\x08",
    "partly": b"\x04\x1e\x3b\x31\x3b\x36\x18",
    "cloud": b"\x18\x3c\x3c\x3e\x3e\x3c\x18",
    "fog": b"\x2a\x2a\x2a\x2a\x2a\x2a\x2a",
    "rain": b"\x0c\x5e\x2f\x5f\x2f\x5e\x0c",
    "snow": b"\x2a\x1c\x7f\x1c\x2a",
    "storm": b"\x0c\x0e\x4f\x3f\x1f\x0e\x0c",
}


class Mode:
    empty = None  # what to say when picked with nothing to show

    def middle(self, box):
        """Middle button."""

    def hold_middle(self, box):
        pass

    def bottom(self, box):
        """Bottom button. Return True to use it instead of changing brightness."""


def face_at(box, hour, minute, colon=True):
    """A time, as columns of dots."""
    if not box.settings.HOUR_24:
        hour = hour % 12 or 12
    return render_time(hour, minute, colon)


def clock_face(box, colon=True):
    """The time now, as columns of dots."""
    t = time.localtime()
    if not box.settings.HOUR_24:
        box.display.light("PM", t[3] >= 12)
        box.display.light("AM", t[3] < 12)
    return face_at(box, t[3], t[4], colon)


class Clock(Mode):
    """The time, with light, weather and a build-up to each new minute moving through it: see
    alive.py. Whenever the time has changed since it was last on screen, the old one turns into the
    new one, in a different way each time. Middle plays the next way now.

    It has other looks too: see faces.py. Hold middle to go between this one and mega, which has
    a different one each minute.

    When it's been picked, it's the only thing on screen. When it's rotating, it keeps to a time
    that lets the next thing finish before the minute changes.
    """

    name = "clock"
    FRAME_MS = 40
    ALIVE_MS = 50  # a frame between changes, when things move slowly
    READ_MS = 5000  # to show the time for after a change, even if its turn is over
    LEAVE = 8, 22  # the seconds past a minute when its turn can end, if it's a long one

    def __init__(self):
        self._deck = Deck()
        self._last = None  # the time last shown, as columns of dots
        self._play = False
        self.face = Face()
        self._look = None  # the other look being shown, and its name
        self._name = None

    def middle(self, box):
        self._play = True

    def hold_middle(self, box):
        box.wear(faces2.LIVING if box.face == faces2.USUAL else faces2.USUAL)

    def _over(self, box, end, now, second):
        """Whether to make way for something else."""
        if box.pinned == self.name or time.ticks_diff(end, now) > 0:
            return False
        return box.settings.CLOCK_SECONDS < 60 or self.LEAVE[0] <= second < self.LEAVE[1]

    async def show(self, box):
        end = time.ticks_add(time.ticks_ms(), box.settings.CLOCK_SECONDS * 1000)
        while await (self._living if box.face == faces2.LIVING else self._other)(box, end):
            pass  # until its turn is over, as another look was chosen
        room = box.hw.temperature()
        if room is not None:
            box.display.light("C", True)
            box.display.centre(render_number(round(room)))
            await asyncio.sleep(3)

    async def _other(self, box, end):
        """Show one of the looks in faces.py or faces2.py. True if another was chosen, or False if its turn is over."""
        name = box.face
        if name != self._name:
            self._look, self._name = dict(faces2.FACES)[name](box.settings.HOUR_24), name
            self._play = False
            self._look.enter(time.ticks_ms())
        look = self._look
        self._last = None  # the living clock needn't change from a time it didn't show
        moment = None  # the hour, minute and second on screen
        beat = 0  # when the second began
        while box.face == name:
            now = time.ticks_ms()
            t = time.localtime()
            if t[3:6] != moment:
                beat = now
                if not moment or t[3:5] != moment[:2]:
                    clock_face(box)  # for AM and PM
                moment = t[3:6]
            light = blank()
            look.weather = box.weather
            look.draw(light, now, t[3], t[4], t[5] * 1000 + min(999, time.ticks_diff(now, beat)))
            if self._play:
                self._play = False
                look.play(now)
            elif not look.busy(now) and self._over(box, end, now, t[5]):
                return False
            box.display.paint(scenes.levels(light))
            await asyncio.sleep_ms(max(5, self.FRAME_MS - time.ticks_diff(time.ticks_ms(), now)))
        return True

    async def _living(self, box, end):
        """Show the usual look. True if another was chosen, or False if its turn is over."""
        face = self.face
        self._name = self._look = None
        moment = None  # the hour, minute and second on screen
        beat = 0  # when the second began
        while box.face == faces2.LIVING:
            now = time.ticks_ms()
            t = time.localtime()
            second = t[5]
            if t[3:6] != moment:
                beat = now
                if not moment or t[3:5] != moment[:2]:
                    columns = clock_face(box)
                    later = t[3] * 60 + t[4] + 1
                    after = face_at(box, later // 60 % 24, later % 60)
                moment = t[3:6]
            if self._play or self._last and self._last != columns:
                old, self._last, self._play = self._last or columns, columns, False
                await self._change(box, face.squeeze(old), face.squeeze(columns))
                now = time.ticks_ms()
                face.turn(now)
                read = time.ticks_add(now, self.READ_MS)
                if time.ticks_diff(read, end) > 0:
                    end = read
                continue
            self._last = columns
            if self._over(box, end, now, second):
                return False
            light = blank()
            since = min(999, time.ticks_diff(now, beat))
            face.weather(box.weather)
            face.draw(light, now, columns, since, 60000 - second * 1000 - since, after)
            box.display.paint(scenes.levels(light))
            await asyncio.sleep_ms(max(5, self.ALIVE_MS - time.ticks_diff(time.ticks_ms(), now)))
        return True

    async def _change(self, box, old, new):
        _, change, length = self._deck.deal()
        draw = change(old, new)
        start = time.ticks_ms()
        while not self._play and box.face == faces2.LIVING:  # middle again goes on to the next
            now = time.ticks_ms()
            t = time.ticks_diff(now, start)
            if t >= length:
                break
            light = blank()
            draw(t, light)
            box.display.paint(scenes.levels(light))
            await asyncio.sleep_ms(max(5, self.FRAME_MS - time.ticks_diff(time.ticks_ms(), now)))


def _ramp(t, start, ms):
    """0 before `start`, then up to 256 over `ms`."""
    return max(0, min(256, (t - start) * 256 // ms))


class Art(Mode):
    """Moving pictures. Each melts out of the time, and the time forms again at the end."""

    name = "art"
    FRAME_MS = 40

    def __init__(self):
        self._next = 0
        self.only = None  # the name of one to stay on, or None to go round them all
        self.current = None

    def choose(self, name):
        self.only = name or None

    def middle(self, box):
        if self.only:
            self._next = scenes.NAMES.index(self.only) + 1
        self.only = None
        box.pick(self.name)  # `_next` has already moved on

    async def show(self, box):
        name = self.only
        if not name:
            name = scenes.NAMES[self._next % len(scenes.NAMES)]
            self._next = (self._next + 1) % len(scenes.NAMES)
        self.current = name
        scene = dict(scenes.SCENES)[name](lambda: clock_face(box))
        next(scene)
        sand = name == "sand"  # is made of the time already
        length = 2 * scenes.SAND_MS if sand else max(12, box.settings.ART_SECONDS) * 1000
        start = time.ticks_ms()
        while True:
            t = time.ticks_diff(time.ticks_ms(), start)
            if t >= length:
                return
            light = blank()
            scene.send((t, light))
            if sand:
                box.display.paint(scenes.levels(light))
            else:
                clock = 256 - _ramp(t, 1000, 2000) + _ramp(t, length - 6500, 2000)
                glow = _ramp(t, 1000, 2000) - _ramp(t, length - 2000, 1500)
                box.display.paint(self._blend(box, light, clock, glow))
            took = time.ticks_diff(time.ticks_ms(), start) - t
            await asyncio.sleep_ms(max(5, self.FRAME_MS - took))

    @staticmethod
    def _blend(box, light, clock, glow):
        """The picture with the time over it. `clock` and `glow` are how much of each, to 256."""
        if clock:
            glow = glow * (256 - (clock * 212 >> 8)) >> 8  # only a glimmer behind the time
        if glow < 256:
            light = bytearray([v * glow >> 8 for v in light])
        frame = scenes.levels(light)
        level = (clock * FULL + 128) >> 8
        if level:
            for x, column in enumerate(clock_face(box)):
                at = x
                while column:
                    if column & 1 and frame[at] < level:
                        frame[at] = level
                    column >>= 1
                    at += WIDTH
        return frame


class Dark(Mode):
    """Put Out the Light. Glows drift about, and only tell the time when it's dark.

    Middle puts the light out for a few seconds, for when a hand won't do.
    """

    name = "dark"
    PRETEND_MS = 6000

    def __init__(self):
        self._flock = None
        self._shade = None
        self._pretend = None  # when the middle button was pressed
        self.dark = False

    def middle(self, box):
        self._pretend = time.ticks_ms()

    def reading(self, box):
        """The light sensor, as if there were no hand over it."""
        return self._shade.room_reading() if self._shade else box.hw.darkness()

    @staticmethod
    def _sense(box):
        return sum(box.hw.darkness() for _ in range(8)) >> 3  # it's a noisy sensor

    async def show(self, box):
        self._shade = shade = Shade(self._sense(box))
        if not self._flock:
            self._flock = Flock()
        flock = self._flock
        length = max(12, box.settings.DARK_SECONDS) * 1000
        start = last = played = time.ticks_ms()
        late = 0
        ends = None  # when it began to fade out
        try:
            while True:
                now = time.ticks_ms()
                gone = min(200, time.ticks_diff(now, last))
                last = now
                shade.update(self._sense(box), gone)
                dark, lean, held = shade.dark, shade.lean, shade.held
                if self._pretend is not None:
                    since = time.ticks_diff(now, self._pretend)
                    if 0 <= since < self.PRETEND_MS:
                        dark, lean, held = True, 256, max(since, held if dark else 0)
                    else:
                        self._pretend = None
                self.dark = dark
                if dark:
                    flock.aim(clock_face(box))
                else:
                    box.display.light("AM", False)
                    box.display.light("PM", False)
                if dark or lean > 40 or shade.glare:
                    played = now
                late += gone
                while late >= STEP_MS:
                    late -= STEP_MS
                    flock.step(dark, lean, shade.glare, held)
                light = blank()
                flock.draw(light, lean, shade.glare, held)

                # Its turn is up, unless someone is playing with it
                if box.pinned == self.name or time.ticks_diff(now, played) < 8000:
                    ends = None
                elif ends is None and time.ticks_diff(now, start) > length:
                    ends = now
                if ends is not None:
                    fade = 256 - _ramp(time.ticks_diff(now, ends), 0, 1500)
                    if not fade:
                        return
                    light = bytearray([v * fade >> 8 for v in light])
                box.display.paint(scenes.levels(light))
                await asyncio.sleep_ms(max(5, STEP_MS - time.ticks_diff(time.ticks_ms(), now)))
        finally:
            self.dark = False
            self._shade = None


class Ghost(Mode):
    """A calm glow with pictures and words hidden in it, for a phone's camera to find.

    Middle goes on to the next hidden thing.
    """

    name = "ghost"
    FRAME_MS = 60
    HOLD_MS = 6000  # for each thing; on video it comes and goes about 3 times

    def __init__(self):
        self._skip = False

    def middle(self, box):
        self._skip = True

    async def show(self, box):
        spare, now_on = array("I", [0] * ghost.LENGTH), array("I", [0] * ghost.LENGTH)
        things = ghost.programme(box.secret or box.settings.GHOST_WORDS, lambda: clock_face(box, True))
        start = time.ticks_ms()
        try:
            for thing in things:
                self._skip = False
                began = time.ticks_ms()
                while not self._skip:
                    now = time.ticks_ms()
                    t = time.ticks_diff(now, began)
                    if t >= self.HOLD_MS:
                        break
                    light = ghost.glow(time.ticks_diff(now, start))
                    ghost.weave(spare, light, thing(t), box.power, box.ghost_hz)
                    box.hw.stream(spare)
                    spare, now_on = now_on, spare
                    took = time.ticks_diff(time.ticks_ms(), now)
                    await asyncio.sleep_ms(max(20, self.FRAME_MS - took))
        finally:
            box.display.draw(b"")  # not whatever was up before the ghosts came
            box.hw.steady()


class News(Mode):
    name = "news"
    empty = "No news yet"

    def __init__(self):
        self._next = 0

    async def show(self, box):
        if not box.news:
            return False
        for _ in range(min(box.settings.HEADLINES_PER_TURN, len(box.news))):
            source, title = box.news[self._next % len(box.news)]
            self._next = (self._next + 1) % len(box.news)
            await box.display.scroll(render("%s: %s" % (source, title)))

    def middle(self, box):
        box.restart()  # `_next` has already moved on, so this skips the headline


class Weather(Mode):
    name = "weather"
    empty = "No weather yet"

    async def show(self, box):
        w = box.weather
        if not w:
            return False
        words, icon = describe(w["code"])
        picture = bytearray(ICONS[icon]) + b"\0\0" + render_number(w["temp"])
        box.display.light("C", True)
        box.display.centre(picture)
        await asyncio.sleep(5)
        today, tomorrow = w["today"], w["tomorrow"]
        await box.display.scroll(render(
            "%s: %s, wind %d km/h. Today %d° to %d°, %d%% chance of rain. "
            "Tomorrow: %s, %d° to %d°, %d%% chance of rain." % (
                w["place"], words.lower(), w["wind"],
                today["low"], today["high"], today["rain"],
                describe(tomorrow["code"])[0].lower(),
                tomorrow["low"], tomorrow["high"], tomorrow["rain"],
            )
        ))


class Message(Mode):
    name = "message"
    empty = "No message set"

    async def show(self, box):
        if not box.message:
            return False
        await box.display.scroll(render(box.message))


class Timer(Mode):
    """Middle starts and pauses, hold middle to reset, bottom changes the length."""

    name = "timer"
    LENGTHS = (1, 3, 5, 10, 15, 20, 25, 30, 45, 60, 90)

    def __init__(self):
        self.minutes = 25
        self._left = self.minutes * 60_000
        self._end = None

    @property
    def running(self):
        return self._end is not None

    def left(self):
        """Milliseconds to go."""
        return time.ticks_diff(self._end, time.ticks_ms()) if self.running else self._left

    def set(self, minutes):
        self.minutes = minutes
        self._left = minutes * 60_000
        self._end = None

    def start(self):
        self._end = time.ticks_add(time.ticks_ms(), self._left)

    def finished(self):
        """True once, when the time runs out."""
        if self.running and self.left() <= 0:
            self.set(self.minutes)
            return True
        return False

    def middle(self, box):
        if self.running:
            self._left = max(0, self.left())
            self._end = None
        else:
            self.start()

    def hold_middle(self, box):
        self.set(self.minutes)

    def bottom(self, box):
        if self.running:
            return False
        longer = [m for m in self.LENGTHS if m > self.minutes]
        self.set(longer[0] if longer else self.LENGTHS[0])
        return True

    async def show(self, box):
        for _ in range(50):
            seconds = max(0, self.left() + 999) // 1000
            box.display.draw(render_time(seconds // 60, seconds % 60))
            await asyncio.sleep_ms(100)


MODES = (Clock, Art, News, Weather, Message, Timer, Story, Dark, Ghost)
