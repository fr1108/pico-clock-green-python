"""Easter eggs. Spoilers below!

Send the box one of WORDS as a message, or hold the bottom button for a random one.
A few also turn up by themselves: see occasion().
"""
import asyncio
import random
import time

from .display import WIDTH
from .font import render


def _art(*rows):
    """Columns from a picture made of text."""
    return bytes(
        sum(1 << y for y, row in enumerate(rows) if row[x] == "#") for x in range(len(rows[0]))
    )


PAC = (
    _art("  ###  ", " ##### ", "#######", "#######", "#######", " ##### ", "  ###  "),
    _art("  ###  ", " ##### ", "#####  ", "###    ", "#####  ", " ##### ", "  ###  "),
)
GHOST = (
    _art("  ###  ", " ##### ", "# ## ##", "#######", "#######", "#######", "# # # #"),
    _art("  ###  ", " ##### ", "# ## ##", "#######", "#######", "#######", " # # # "),
)
SCARED = (
    _art("  ###  ", " #   # ", "# # # #", "#     #", "# # # #", "##   ##", "# # # #"),
    _art("  ###  ", " #   # ", "# # # #", "#     #", "# # # #", "##   ##", " # # # "),
)
CAT = (
    _art("#       # #", "#       ###", " #      ###", " ######### ", "  ######   ", "  #    #   ", " #      #  "),
    _art(" #      # #", "#       ###", " #      ###", " ######### ", "  ######   ", "   #  #    ", "   #  #    "),
)
INVADER = (
    _art("  #   #  ", "   # #   ", "  #####  ", " ## # ## ", "#########", "# ##### #", "  #   #  "),
    _art("  #   #  ", "#  # #  #", "# ##### #", "### # ###", " ####### ", "  #   #  ", " #     # "),
)


def _put(frame, sprite, x, y=0):
    for i, column in enumerate(sprite):
        if 0 <= x + i < WIDTH:
            frame[x + i] |= (column << y if y >= 0 else column >> -y) & 127


async def _show(box, frame, ms):
    box.display.draw(frame)
    await asyncio.sleep_ms(ms)


async def pacman(box):
    for x in range(-18, WIDTH + 1):  # chased, eating the dots as he goes
        frame = bytearray(8 if i % 4 == 2 and i > x + 14 else 0 for i in range(WIDTH))
        _put(frame, PAC[x // 2 & 1], x + 10)
        _put(frame, GHOST[x // 2 & 1], x)
        await _show(box, frame, 90)
    for x in range(WIDTH, -20, -1):  # and then the tables turn
        frame = bytearray(WIDTH)
        _put(frame, bytes(reversed(PAC[x // 2 & 1])), x + 10)
        _put(frame, SCARED[x // 2 & 1], x)
        await _show(box, frame, 70)


async def cat(box):
    for x in range(-11, WIDTH + 1):
        if x == 6:  # stops for a think
            frame = bytearray(WIDTH)
            _put(frame, CAT[0], x)
            await _show(box, frame, 1200)
        frame = bytearray(WIDTH)
        _put(frame, CAT[x // 2 & 1], x)
        await _show(box, frame, 110)
    await box.display.scroll(render("meow"))


async def invaders(box):
    x, step = 0, 1
    for y in (0, 1, 2, 3, 4, 5, 6):
        for _ in range(WIDTH - len(INVADER[0])):
            frame = bytearray(WIDTH)
            _put(frame, INVADER[x & 1], x, y)
            await _show(box, frame, 90)
            x += step
        step = -step
    await box.display.scroll(render("GAME OVER"))


async def matrix(box):
    drops = [random.randint(-14, 0) for _ in range(WIDTH)]
    for _ in range(110):
        frame = bytearray(WIDTH)
        for x in range(WIDTH):
            drops[x] += 1
            if drops[x] > 11:
                drops[x] = random.randint(-10, 0)
            for tail in range(4):
                if 0 <= drops[x] - tail < 7:
                    frame[x] |= 1 << (drops[x] - tail)
        await _show(box, frame, 80)
    await box.display.scroll(render("Wake up, " + box.settings.HOSTNAME + "..."))


async def life(box):
    """Conway's Game of Life, on a screen that wraps round."""
    cells = bytearray(random.getrandbits(7) for _ in range(WIDTH))
    before = older = None
    for _ in range(90):
        await _show(box, cells, 150)
        new = bytearray(WIDTH)
        for x in range(WIDTH):
            trio = (cells[x - 1], cells[x], cells[(x + 1) % WIDTH])
            for y in range(7):
                near = sum((c >> (y + d) % 7) & 1 for c in trio for d in (-1, 0, 1))
                if near == 3 or (near == 4 and cells[x] >> y & 1):
                    new[x] |= 1 << y
        if new in (cells, before, older):  # settled down
            await asyncio.sleep(1)
            return
        older, before, cells = before, cells, new


async def fireworks(box):
    for _ in range(7):
        cx, cy = random.randint(4, WIDTH - 5), random.randint(2, 4)
        for y in range(6, cy, -1):
            frame = bytearray(WIDTH)
            frame[cx] = 1 << y
            await _show(box, frame, 60)
        for size in range(1, 6):
            frame = bytearray(WIDTH)
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
                for r in (size, size - 2):
                    x, y = cx + dx * r, cy + dy * r
                    if r > 0 and 0 <= x < WIDTH and 0 <= y < 7:
                        frame[x] |= 1 << y
            await _show(box, frame, 80)
        await _show(box, bytearray(WIDTH), 150)


async def answer(box):
    await box.display.scroll(render("Thinking..."))
    await asyncio.sleep(2)
    await box.display.scroll(render("The answer is 42. What was the question?"))


async def countdown(box):
    """The last seconds of the year."""
    while True:
        t = time.localtime()
        if t[1:5] != (12, 31, 23, 59):
            break
        box.display.centre(render(str(60 - t[5])))
        await asyncio.sleep_ms(50)
    await new_year(box)


async def new_year(box):
    t = time.localtime()
    year = t[0] + (1 if t[1] == 12 else 0)
    await fireworks(box)
    await box.display.scroll(render("Happy New Year %d!" % year))
    await fireworks(box)


async def party(box):
    for i in range(24):
        frame = bytearray((0x55 if (x + i) & 1 else 0x2A) for x in range(WIDTH))
        await _show(box, frame, 100)
    await box.display.scroll(render("It's the weekend!"))


WORDS = {
    "pacman": pacman, "cat": cat, "invaders": invaders, "matrix": matrix, "life": life,
    "fireworks": fireworks, "42": answer, "new year": new_year, "party": party,
}
# Only started by occasion().
_HIDDEN = {"\0countdown": countdown}
_RANDOM = ("pacman", "cat", "invaders", "matrix", "life", "fireworks")


def find(text):
    """The egg for a message, or None if it's an ordinary one."""
    word = text.strip().lower()
    return WORDS.get(word) or _HIDDEN.get(word)


def surprise():
    return random.choice(_RANDOM)


def occasion(t):
    """What to show by itself at local time `t`, if anything. Called about 4 times a
    second; the box shows each answer once."""
    month, day, hour, minute, second, weekday = t[1:7]
    if (month, day, hour, minute) == (12, 31, 23, 59) and second >= 50:
        return "\0countdown"
    if (hour, minute) == (13, 37):
        return "1337"
    if (weekday, hour, minute) == (4, 17, 0):
        return "party"
    if (month, day, minute) == (12, 25, 0):
        return "Ho ho ho! Merry Christmas!"
    if (month, day, hour, minute) == (3, 14, 15, 9):
        return "3.14159265358979323846..."
    if (month, day, hour, minute) == (5, 4, 12, 0):
        return "May the Fourth be with you"
    if (hour, minute) == (3, 33):
        return "cat"
    return None
