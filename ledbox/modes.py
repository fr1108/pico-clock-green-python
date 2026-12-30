"""The things the box can show.

To add one, write a class with a `name` and an async `show(box)`, and add it to
MODES. `show` draws one turn and returns; the box then moves on, or calls it again
if that mode has been picked. A mode with nothing to show should just return False.
"""
import asyncio
import time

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


class Clock(Mode):
    name = "clock"

    async def show(self, box):
        for _ in range(box.settings.CLOCK_SECONDS * 2):
            t = time.localtime()
            hour = t[3]
            if not box.settings.HOUR_24:
                box.display.light("PM", hour >= 12)
                box.display.light("AM", hour < 12)
                hour = hour % 12 or 12
            box.display.draw(render_time(hour, t[4], t[5] % 2 == 0))
            await asyncio.sleep_ms(500)
        room = box.hw.temperature()
        if room is not None:
            box.display.light("C", True)
            box.display.centre(render_number(round(room)))
            await asyncio.sleep(3)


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


MODES = (Clock, News, Weather, Message, Timer, Story)
