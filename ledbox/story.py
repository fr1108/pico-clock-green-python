"""Endless stories, written by a small language model as they scroll past.

The model is native/llm, which is only in the story firmware; without it this mode has
nothing to show. The room sets the mood: the warmer it is, the wilder the writing, and
in the dark every story begins at night.

The middle button looks inside the model instead, slowed down enough to follow. First comes
a scan of its neurons as it picks the next word, with each of its five layers washing over
the one before. Then the words it nearly picked roll past dimly, and the one it did pick
lights up.
"""
import asyncio
import random
import time

try:
    import llm
except ImportError:
    llm = None

from .display import FULL, WIDTH, blank, fade, roll, sweep, text
from .font import render

AHEAD = 40  # columns to have ready beyond the right-hand edge
SLICE_MS = 12  # more than one llm.step() should take
DARK = 58000
NIGHT = "One night,"

# Looking inside: how long each part takes when scrolling at 12 pixels a second. A slower
# or faster scroll changes these to match.
PACE = 1000 // 12
LAYER_MS = 800
ROLL_MS = 700
RIVAL_MS = 1100
GLOW_MS = 500
CHOSEN_MS = 1800
FRAME_MS = 25
DIM = 2
NEARLY = 0.1  # the chance a word needs to count as nearly chosen


def mood(celsius):
    """Sampling temperature for a room temperature."""
    if celsius is None:
        return 0.8
    return min(1.3, max(0.4, 0.8 + (celsius - 21) * 0.06))


def _str(piece):
    try:
        return str(piece, "utf-8")
    except UnicodeError:  # part of a character
        return "?"


class _Changed(Exception):
    """A button or command wants something else on screen."""


class Story:
    name = "story"
    empty = "Stories need the story firmware"

    def __init__(self):
        self.text = ""  # the story so far
        self.looking = False  # inside the model, rather than at the story
        # What the inside view is showing, for the simulator's page.
        self.stage = "thinking"  # then "nearly", then "chosen"
        self.layer = self.at = 0
        self.word, self.chance, self.rivals = "", 1, []  # rivals are (word, chance)
        self.told = ""  # the story up to the word on show
        self._frame = None
        self._opening = None  # words someone asked for, until they're used
        self._blink = False
        self._begin_again()

    def _begin_again(self):
        self._writing = False
        self._columns = bytearray()  # written but not yet scrolled away
        self._at = -WIDTH  # the column at the left-hand edge
        self._begun = None  # when looking, the start of the next word: see _next_word
        self._changed = True

    def tell(self, opening):
        """Start a new story with these words."""
        self._opening = opening
        self._begin_again()

    def look(self, inside):
        """Look inside the model, or go back to the story."""
        self.looking = inside
        self._changed = True

    def _write(self, box):
        """A few milliseconds of writing: None, or some text, or False at the end."""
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
            return None
        if new is False:
            self._writing = False
            return False
        new = _str(new)
        self.text += new
        self._blink = not self._blink
        box.display.light("move", self._blink)
        return new

    async def show(self, box):
        """Runs until picked away from, or in the rotation, for about a minute."""
        if not llm:
            return False
        stop = time.ticks_add(time.ticks_ms(), box.settings.STORY_SECONDS * 1000)
        try:
            while True:
                self._changed = False
                try:
                    await (self._think if self.looking else self._scroll)(box, stop)
                    return
                except _Changed:
                    pass
        finally:
            box.display.light("move", False)

    def _time_to_go(self, box, stop, text):
        """Whether to let the rotation move on, now that `text` has been written."""
        return (not box.pinned and time.ticks_diff(time.ticks_ms(), stop) >= 0
                and (text is False or text[-1:] in (".", "!", "?", '"')))

    # Reading the story

    def _add(self, text):
        if text is False:
            self._columns.extend(bytes(WIDTH))
        elif text:  # a story's first piece can be just the space before a word
            self._columns.extend(render(text))
            self._columns.append(0)

    async def _scroll(self, box, stop):
        if self._begun:
            self._add(self._begun[0])
            self._begun = None
        due = time.ticks_ms()
        resting = False
        part = 0
        while True:
            box.display.draw(self._columns, self._at, part)
            due = time.ticks_add(due, box.display.wait(part))
            while not resting:
                ready = len(self._columns) - self._at - WIDTH
                spare = time.ticks_diff(due, time.ticks_ms())
                if ready > AHEAD or (ready > 1 and spare < SLICE_MS):
                    break
                new = self._write(box)
                if new is not None:
                    self._add(new)
                    resting = self._time_to_go(box, stop, new)
                await asyncio.sleep_ms(0)
                if self._changed:
                    raise _Changed
            late = time.ticks_diff(time.ticks_ms(), due)
            if late > 0:
                due = time.ticks_add(due, late)
            await asyncio.sleep_ms(max(0, -late))
            if self._changed:
                raise _Changed
            part += 1
            if part < box.display.parts:
                continue
            part = 0
            self._at += 1
            if self._at > 200:  # forget what has gone
                self._columns = self._columns[200:]
                self._at -= 200
            if resting and self._at >= len(self._columns):
                self._columns = bytearray()
                self._at = -WIDTH
                return

    # Looking inside

    async def _hold(self, ms):
        while ms > 0:
            await asyncio.sleep_ms(min(ms, 40))
            ms -= 40
            if self._changed:
                raise _Changed

    async def _move(self, box, how, frame, ms):
        """Go from what's on screen to `frame`, by display.fade, sweep or roll."""
        ms = ms * box.display.ms // PACE
        old = self._frame
        start = time.ticks_ms()
        while True:
            done = time.ticks_diff(time.ticks_ms(), start)
            if done >= ms:
                break
            t = done * 256 // ms
            t = t * t * (768 - 2 * t) >> 16  # start and stop gently
            self._frame = how(old, frame, t)
            box.display.paint(self._frame)
            await self._hold(FRAME_MS)
        self._frame = frame
        box.display.paint(frame)

    async def _rest(self, box, ms):
        await self._hold(ms * box.display.ms // PACE)

    async def _nearly(self, before):
        """The words that could have come next. `before` is the word already there."""
        found = []
        for i in range(llm.rivals(NEARLY)):
            llm.consider(i)
            word = ""
            new = None
            try:
                while new is not False:
                    if new:
                        word += _str(new)
                    new = llm.step()
                    await asyncio.sleep_ms(0)
            finally:
                while new is not False:  # interrupted, so let the model finish the thought
                    new = llm.step()
            if word[:1] not in (" ", "\n"):  # more of the word before, such as "friend" + "s"
                word = before + word
            word = word.strip()
            if word and llm.chance() >= NEARLY:
                found.append((word, llm.chance()))
        return found

    async def _next_word(self, box):
        """Work out one word: (word, its chance, its rivals, five scans, whether the story
        ended, the story up to there). The scans are from the moment the model chose how the word would start."""
        word, chance, rivals, scans = self._begun or ("", 1, [], None)
        self._begun = None
        while True:
            seen = []
            new = None
            while new is None:
                new = self._write(box)
                if new is None:
                    seen.append(llm.scan())
                await asyncio.sleep_ms(0)
                if self._changed:
                    raise _Changed
            if new is False:
                break
            if word and new[:1] in (" ", "\n"):
                odds = llm.odds()
                self._begun = (new, odds, [], seen)
                rivals_next = await self._nearly(word.strip())
                if self._changed:
                    raise _Changed
                self._begun = (new, odds, rivals_next, seen)
                break
            word += new
            chance *= llm.odds()
            scans = scans or seen
        told = self.text
        if self._begun:
            told = told[:len(told) - len(self._begun[0])]
        word = word.strip()
        return word, chance, [r for r in rivals if r[0] != word], scans, new is False, told

    async def _show_word(self, box, word, how, level):
        """Bring a word on, and slide along it if it's too long. Returns where it ended."""
        columns = render(word, narrow=True)
        spare = WIDTH - len(columns)
        start = -(spare // 2) if spare >= 0 else 0
        await self._move(box, how, text(columns, level, start), ROLL_MS)
        if spare < 0:
            await self._rest(box, 400)
            for start in range(-spare):
                for part in (0, 4, 8, 12):
                    self._frame = text(columns, level, start, part)
                    box.display.paint(self._frame)
                    await self._hold(box.display.ms // 4)
            start = -spare
            self._frame = text(columns, level, start)
            box.display.paint(self._frame)
        return columns, start

    async def _think(self, box, stop):
        self._columns = bytearray()
        self._at = -WIDTH
        self._frame = blank()
        self.stage = "thinking"
        if self._writing and not self._begun:  # part-way through a word, so finish that first
            await self._next_word(box)
        ahead = await self._next_word(box)
        while True:
            word, chance, rivals, scans, over, told = ahead
            self.stage = "thinking"
            for i, scan in enumerate(scans or ()):
                self.layer = i + 1
                await self._move(box, sweep, scan, LAYER_MS)
            self.word = word
            self.chance = chance
            self.rivals = rivals
            how = fade  # the first word forms out of the scan, and the rest roll up after it
            for i, (rival, _) in enumerate(rivals):
                self.stage = "nearly"
                self.at = i
                await self._show_word(box, rival, how, DIM)
                await self._rest(box, RIVAL_MS)
                how = roll
            self.stage = "chosen"
            self.told = told
            began = time.ticks_ms()
            if word:
                columns, start = await self._show_word(box, word, how, DIM)
                await self._move(box, fade, text(columns, FULL, start), GLOW_MS)
                began = time.ticks_ms()
            leaving = self._time_to_go(box, stop, False if over else word)
            if not leaving:  # think of the next one while this one is up
                ahead = await self._next_word(box)
            await self._hold(CHOSEN_MS * box.display.ms // PACE - time.ticks_diff(time.ticks_ms(), began))
            if over or leaving:
                await self._move(box, fade, blank(), 1000)
            if leaving:
                return

    # Buttons

    def middle(self, box):
        self.look(not self.looking)

    def hold_middle(self, box):
        self.tell(None)

    def bottom(self, box):
        pass
