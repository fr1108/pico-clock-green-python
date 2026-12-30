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
from ledbox import settings, story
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

    def record(columns, start=0):
        draw(columns, start)
        if box.current == "story":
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
        box._press(1, False)
        await asyncio.sleep_ms(500)
        assert len(starts) == 2 and box.modes["story"].text.startswith(story.NIGHT)
    finally:
        story.mood = real
        task.cancel()


def test_bad_commands():
    box = new_box()
    for bad in ({"story": 1}, {"story": None}):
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
