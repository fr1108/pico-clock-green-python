"""Endless stories, written by a small language model as they scroll past.

The model is native/llm, which is only in the story firmware; without it this mode has
nothing to show. The room sets the mood: the warmer it is, the wilder the writing, and
in the dark every story begins at night.
"""
import asyncio
import random
import time

try:
    import llm
except ImportError:
    llm = None

from .display import WIDTH
from .font import render

AHEAD = 40  # columns to have ready beyond the right-hand edge
SLICE_MS = 12  # more than one llm.step() should take
DARK = 58000
NIGHT = "One night,"


def mood(celsius):
    """Sampling temperature for a room temperature."""
    if celsius is None:
        return 0.8
    return min(1.3, max(0.4, 0.8 + (celsius - 21) * 0.06))


class Story:
    name = "story"
    empty = "Stories need the story firmware"

    def __init__(self):
        self.text = ""  # the story so far
        self._opening = None  # words someone asked for, until they're used
        self._begin_again()

    def _begin_again(self):
        self._writing = False
        self._columns = bytearray()  # written but not yet scrolled away
        self._at = -WIDTH  # the column at the left-hand edge

    def tell(self, opening):
        """Start a new story with these words."""
        self._opening = opening
        self._begin_again()

    def _think(self, box):
        """A few milliseconds of writing. True if that finished a sentence."""
        if not self._writing:
            opening = self._opening
            self._opening = None
            if opening is None:
                opening = NIGHT if box.hw.darkness() > DARK else ""
            llm.start(opening, mood(box.hw.temperature()), random.getrandbits(30))
            self._writing = True
            self.text = ""
        new = llm.step()
        if new is None:
            return False
        if new is False:
            self._writing = False
            self._columns.extend(bytes(WIDTH))
            return True
        if not new:  # a story's first piece can be just the space before a word
            return False
        try:
            new = str(new, "utf-8")
        except UnicodeError:  # part of a character
            new = "?"
        self.text += new
        self._columns.extend(render(new))
        self._columns.append(0)
        self._blink = not self._blink
        box.display.light("move", self._blink)
        return new[-1] in ".!?\""

    async def show(self, box):
        """Runs until picked away from, or in the rotation, for about a minute."""
        if not llm:
            return False
        self._blink = False
        ms = box.display.ms
        stop = time.ticks_add(time.ticks_ms(), box.settings.STORY_SECONDS * 1000)
        due = time.ticks_ms()
        resting = False
        try:
            while True:
                box.display.draw(self._columns, self._at)
                due = time.ticks_add(due, ms)
                while not resting:
                    ready = len(self._columns) - self._at - WIDTH
                    spare = time.ticks_diff(due, time.ticks_ms())
                    if ready > AHEAD or (ready > 0 and spare < SLICE_MS):
                        break
                    if self._think(box) and not box.pinned:
                        resting = time.ticks_diff(time.ticks_ms(), stop) >= 0
                    await asyncio.sleep_ms(0)
                late = time.ticks_diff(time.ticks_ms(), due)
                if late > 0:
                    due = time.ticks_add(due, late)
                await asyncio.sleep_ms(max(0, -late))
                self._at += 1
                if self._at > 200:  # forget what has gone
                    self._columns = self._columns[200:]
                    self._at -= 200
                if resting and self._at >= len(self._columns):
                    self._columns = bytearray()
                    self._at = -WIDTH
                    return
        finally:
            box.display.light("move", False)

    def middle(self, box):
        self.tell(None)
        box.restart()

    def hold_middle(self, box):
        pass

    def bottom(self, box):
        pass
