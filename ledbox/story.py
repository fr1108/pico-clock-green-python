"""Endless stories, written by a small language model as they scroll past.

The model is native/llm, which is only in the story firmware; without it this mode has
nothing to show. The room sets the mood: the warmer it is, the wilder the writing, and
in the dark every story begins at night.

The middle button looks inside the model instead. Each dot is then one of its neurons,
lit when it fires. As each word settles, the words it nearly chose appear and are crossed
out, and the one it did choose flashes. It slows down where it is least sure.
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

LAYER_MS = 80  # how long each of the model's five layers stays on screen
RIVAL_MS = 450
CHOSEN_MS = 650
NEARLY = 0.05  # the chance a word needs to count as nearly chosen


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
        self.word = ""  # the last word looked at, and what it nearly was
        self.rivals = []  # (word, chance)
        self._opening = None  # words someone asked for, until they're used
        self._blink = False
        self._begin_again()

    def _begin_again(self):
        self._writing = False
        self._columns = bytearray()  # written but not yet scrolled away
        self._at = -WIDTH  # the column at the left-hand edge
        self._begun = None  # when looking, the next word's first piece and its rivals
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
        ms = box.display.ms
        if self._begun:
            self._add(self._begun[0])
            self._begun = None
        due = time.ticks_ms()
        resting = False
        while True:
            box.display.draw(self._columns, self._at)
            due = time.ticks_add(due, ms)
            while not resting:
                ready = len(self._columns) - self._at - WIDTH
                spare = time.ticks_diff(due, time.ticks_ms())
                if ready > AHEAD or (ready > 0 and spare < SLICE_MS):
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

    async def _next_piece(self, box):
        """The next text, or False, showing each layer of neurons on the way to it."""
        while True:
            new = self._write(box)
            if new is not None:
                return new
            box.display.draw(llm.scan(WIDTH))
            await self._hold(LAYER_MS)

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

    async def _word(self, box, word, ms):
        """Show a word, sliding along it if it's too long. Returns the columns on screen."""
        columns = render(word)
        spare = WIDTH - len(columns)
        if spare >= 0:
            left = spare // 2
            columns = bytes(left) + columns + bytes(spare - left)
        for start in range(max(0, -spare)):
            box.display.draw(columns, start)
            await self._hold(200 if start == 0 else 40)
        columns = columns[-WIDTH:]
        box.display.draw(columns)
        await self._hold(ms)
        return columns

    async def _think(self, box, stop):
        self._columns = bytearray()
        self._at = -WIDTH
        while True:
            word, rivals = self._begun or ("", [])
            self._begun = None
            while True:
                new = await self._next_piece(box)
                if new is False:
                    break
                if word and new[:1] in (" ", "\n"):
                    self._begun = (new, [])
                    nearly = await self._nearly(word.strip())
                    if self._changed:
                        raise _Changed
                    self._begun = (new, nearly)
                    break
                word += new
            word = word.strip()
            self.word = word
            self.rivals = [r for r in rivals if r[0] != word]
            for rival, _ in self.rivals:
                columns = bytearray(await self._word(box, rival, RIVAL_MS))
                for x in range(WIDTH):  # cross it out
                    columns[x] |= 8
                    if x % 4 == 3:
                        box.display.draw(columns)
                        await self._hold(20)
                box.display.draw(columns)
                await self._hold(150)
            if word:
                columns = await self._word(box, word, 0)
                box.display.draw(bytes(c ^ 127 for c in columns))
                await self._hold(120)
                box.display.draw(columns)
                await self._hold(CHOSEN_MS)
            if new is False:
                box.display.draw(b"")
                await self._hold(1000)
            if self._time_to_go(box, stop, False if new is False else word):
                return

    # Buttons

    def middle(self, box):
        self.look(not self.looking)

    def hold_middle(self, box):
        self.tell(None)

    def bottom(self, box):
        pass
