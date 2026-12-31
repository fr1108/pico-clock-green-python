"""Run with a Unix build of MicroPython that includes the story model, from the top folder:

    make -C path/to/micropython/ports/unix USER_C_MODULES=$PWD/native
    path/to/micropython/ports/unix/build-standard/micropython tests/test_story.py
"""
import sys

sys.path[:0] = [".", "tests"]
import asyncio

import llm
from fake import FakeHardware
from ledbox import box as box_module
from ledbox import display, settings, story
from ledbox.font import render

box_module.STATE_FILE = "/tmp/ledbox-test-story.json"

# How karpathy/tinyllamas says the full-size model starts when it always picks the
# likeliest word. Later on, rounding to 8 bits sends the story another way.
PUBLISHED = (
    "Once upon a time, there was a little girl named Lily. She loved to play outside in the "
    "park. One day, she saw a big, red ball. She wanted to play with it, but it was too high.\n"
    "Lily's mom said, \""
)


def write(prompt="", temperature=0.0, seed=1):
    llm.start(prompt, temperature, seed)
    out = b""
    while True:
        new = llm.step()
        if new is False:
            return out.decode()
        if new:
            out += new


def test_model_writes_what_was_published():
    assert write().startswith(PUBLISHED)


def test_seeds():
    assert write("", 0.9, 5) == write("", 0.9, 5) != write("", 0.9, 6)


def test_openings():
    for opening in ("One day, a robot named Finlay", "Zebra 42 \u00a3!", "x" * 200):
        assert write(opening, 0.8).startswith(opening), opening
    assert llm.step() is False


def test_mood():
    assert story.mood(None) == 0.8
    assert 0.4 == story.mood(5) < story.mood(18) < story.mood(25) < story.mood(40) == 1.3


async def run(box, ms):
    task = asyncio.create_task(box.run())
    await asyncio.sleep_ms(ms)
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


def new_box():
    settings.SCROLL_SPEED = 200
    settings.CLOCK_SECONDS = 0
    settings.ROTATION = ("clock", "story")
    return box_module.Box(FakeHardware(), settings)


async def test_every_column_scrolls_past_once():
    box = new_box()
    seen = bytearray()
    draw = box.display.draw

    def record(columns, start=0, part=0):
        draw(columns, start, part)
        if box.current == "story" and part == 0:
            seen.append(sum((box.hw.rows[y + 1] >> 23 & 1) << y for y in range(7)))

    box.display.draw = record
    box.command({"story": "A cat"})
    await run(box, 4000)
    assert box.pinned == "story"
    words = box.modes["story"].text
    assert words.startswith("A cat") and len(seen) > 400, (words, len(seen))
    # The right-hand column shows each column of the text in turn, starting one frame in.
    want = render(words)
    n = min(len(want), len(seen) - 1)
    assert bytes(seen[1:n + 1]) == bytes(want[:n])


async def test_rotation_ends_on_a_sentence():
    settings.STORY_SECONDS = 1
    box = new_box()
    ends = []
    real = box.modes["story"].show

    async def show(b):
        await real(b)
        ends.append(box.modes["story"].text[-1:])

    box.modes["story"].show = show
    await run(box, 12000)
    settings.STORY_SECONDS = 60
    assert len(ends) >= 2 and all(e in '.!?"' for e in ends), ends


async def test_dark_rooms_and_new_stories():
    starts = []
    real = story.mood

    def mood(celsius):  # worked out once for each story
        starts.append(celsius)
        return real(celsius)

    story.mood = mood
    box = new_box()
    box.hw.dark = 65000
    box.command({"mode": "story"})
    task = asyncio.create_task(box.run())
    try:
        await asyncio.sleep_ms(500)
        assert len(starts) == 1 and box.modes["story"].text.startswith(story.NIGHT)
        box._press(1, True)
        await asyncio.sleep_ms(500)
        assert len(starts) == 2 and box.modes["story"].text.startswith(story.NIGHT)
    finally:
        story.mood = real
        task.cancel()


def test_looking_inside_leaves_the_story_alone():
    plain = write("", 0.8, 3)
    llm.start("", 0.8, 3)
    out, found = b"", 0
    while True:
        new = llm.step()
        if new is False:
            break
        if new is None:
            scan = llm.scan()
            assert len(scan) == 154 and max(scan) == 7 and 30 < scan.count(b"\0") < 154
            continue
        out += new
        assert 0 < llm.odds() <= 1
        last = 1
        for i in range(llm.rivals(0.05)):
            llm.consider(i)
            word = b""
            piece = llm.step()
            first = llm.chance()
            assert 0.05 <= first <= last
            last = first
            while piece is not False:
                word += piece or b""
                piece = llm.step()
            assert word.strip() and 0 < llm.chance() <= first
            found += 1
    assert out.decode() == plain and found > 50


async def test_brain_shows_every_word():
    box = new_box()
    tale = box.modes["story"]
    shown = []
    real = tale._move

    async def move(b, how, frame, ms):  # no waiting, but check where each move ends
        await real(b, how, frame, 0)
        assert len(frame) == 154 and max(frame) <= 7
        if tale.stage == "chosen" and max(frame) == 7:
            assert (tale.told.split() or [""])[-1] == tale.word, (tale.told, tale.word)
            shown.append((tale.word, tale.chance, tale.rivals))

    async def hold(ms):
        await asyncio.sleep_ms(0)
        if tale._changed:
            raise story._Changed

    tale._move, tale._hold = move, hold
    box.command({"brain": True, "story": "A cat"})
    assert box.status()["brain"]
    await run(box, 500)
    words = [w for w, _, _ in shown]
    assert words[:2] == ["A", "cat"] and len(words) > 20, words
    assert shown[0][1:] == shown[1][1:] == (1, [])  # those were given, not chosen
    assert any(rivals for _, _, rivals in shown)
    for w, chance, rivals in shown:
        assert 0 < chance <= 1
        assert all(w != r and c >= story.NEARLY for r, c in rivals)


def test_moves_start_and_end_in_the_right_place():
    a = display.text(render("ab"), 7)
    b = display.text(render("hi"), 3, -4)
    assert max(b) == 3
    for how in (display.fade, display.sweep, display.roll):
        assert how(a, b, 0) == a and how(a, b, 256) == b, how
        for t in range(0, 257, 8):
            frame = how(a, b, t)
            assert len(frame) == 154 and max(frame) <= 7


def test_levels_reach_the_leds():
    hw = FakeHardware()
    screen = display.Display(hw, 12)
    level = lambda x, y: sum((hw.rows[p * 8 + y + 1] >> (x + 2) & 1) << p for p in range(3))
    screen.light("alarm", True)
    screen.paint(bytes(i % 8 for i in range(154)))
    assert all(level(x, y) == (y * 22 + x) % 8 for y in range(7) for x in range(22))
    # Part-way between columns, an edge is shared between two dots.
    screen.draw(b"\0\x01\0")
    assert (level(0, 0), level(1, 0)) == (0, 7)
    screen.draw(b"\0\x01\0", 0, 1)
    assert (level(0, 0), level(1, 0)) == (2, 5)
    assert all(hw.rows[p * 8 + 1] & 3 == 3 for p in range(3))  # the alarm light is still on
    for speed in (1, 12, 30, 200):
        screen.set_speed(speed)
        assert sum(screen.wait(p) for p in range(screen.parts)) == screen.ms


async def test_switching_in_and_out():
    box = new_box()
    tale = box.modes["story"]
    box.command({"story": "A cat"})
    task = asyncio.create_task(box.run())
    try:
        for looking in (True, False, True, False):
            await asyncio.sleep_ms(400)
            before = tale.text
            await press(box, 1)
            assert tale.looking is looking
            await asyncio.sleep_ms(1500)
            assert tale.text.startswith(before) and len(tale.text) > len(before)
            assert box.pinned == "story" and any(box.hw.rows[1:])
        await press(box, 1)
        await press(box, 1, 700)  # a new story, still looking inside
        await asyncio.sleep_ms(800)
        assert tale.looking and not tale.text.startswith("A cat")
    finally:
        task.cancel()


async def press(box, button, ms=60):
    box.hw.down[button] = True
    await asyncio.sleep_ms(ms)
    box.hw.down[button] = False
    await asyncio.sleep_ms(80)


def test_bad_commands():
    box = new_box()
    for bad in ({"story": 1}, {"story": None}, {"brain": 1}):
        try:
            box.command(bad)
        except ValueError:
            continue
        assert False, bad


failed = 0
for name, test in sorted(globals().items()):
    if name.startswith("test_"):
        try:
            result = test()
            if hasattr(result, "send"):
                asyncio.run(result)
            print("ok  ", name)
        except Exception as e:
            failed += 1
            print("FAIL", name)
            sys.print_exception(e)
        asyncio.new_event_loop()
sys.exit(1 if failed else 0)
