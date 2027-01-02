"""Run with the Unix build of MicroPython, from the top folder:

    micropython tests/test_box.py
"""
import sys

sys.path[:0] = [".", "tests"]
import asyncio
import json
import os
import random
import time
from array import array

from fake import FakeHardware
from ledbox import box as box_module
from ledbox import alive, changes2, eggs, faces, faces2, faces3, feeds, font, ghost, mega, modes, net, settings, web

box_module.STATE_FILE = "/tmp/ledbox-test-state.json"


def forget():
    """Each test starts with a box that has only the living clock saved."""
    with open(box_module.STATE_FILE, "w") as f:
        json.dump({"face": "living"}, f)

RSS = """<rss><channel><title>Not a headline</title><item><title><![CDATA[Tea & "cake"]]></title>
<description>x</description></item><item><title>Caf\u00e9 &#163;5 &amp; up</title></item>
<item><title>Third</title></item></channel></rss>""".encode()

FORECAST = {
    "utc_offset_seconds": 3600,
    "current": {"temperature_2m": -4.6, "weather_code": 61, "wind_speed_10m": 12.2},
    "daily": {
        "weather_code": [61, 3], "temperature_2m_max": [2.4, 5.0],
        "temperature_2m_min": [-6.0, 1.0], "precipitation_probability_max": [80, None],
    },
}


def test_headlines_at_every_chunk_size():
    for size in range(1, len(RSS) + 1):
        h = feeds.Headlines(10)
        for i in range(0, len(RSS), size):
            h.feed(RSS[i:i + size])
        assert h.titles == ['Tea & "cake"', "Caf\u00e9 \u00a35 & up", "Third"], (size, h.titles)
    h = feeds.Headlines(1)
    assert h.feed(RSS) and len(h.titles) == 1


def test_unescape():
    assert feeds.unescape("AT&T; a & b &bogus; &#x41;&lt;") == "AT&T; a & b &bogus; A<"


def test_font():
    assert len(font.render_time(12, 34)) == len(font.render_time(12, 34, False)) == 22
    assert font.render("\u201cna\u00efve\u201d\u2026") == font.render('"naive"...')
    assert font.render("\u6f22") == font.render("?")
    assert font.render("") == b""


def new_box():
    settings.CLOCK_SECONDS = 1
    settings.SCROLL_SPEED = 200
    settings.ROTATION = ("clock", "weather", "news", "message")
    return box_module.Box(FakeHardware(), settings)


async def running(box, check):
    task = asyncio.create_task(box.run())
    try:
        await asyncio.sleep_ms(100)
        await check(box)
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


async def press(box, button, ms=60):
    box.hw.down[button] = True
    await asyncio.sleep_ms(ms)
    box.hw.down[button] = False
    await asyncio.sleep_ms(80)


async def test_buttons():
    async def check(box):
        assert box.current == "clock"
        await press(box, 0)
        assert box.pinned == "clock"
        await press(box, 0)
        assert box.pinned == "art"
        await press(box, 0)
        assert box.pinned == "news"
        await press(box, 0, 700)
        assert box.pinned is None
        box.pick("timer")
        await asyncio.sleep_ms(100)
        assert box.current == "timer"
        await press(box, 2)
        assert box.timer.minutes == 30 and box.brightness == "auto"
        await press(box, 1)
        assert box.timer.running
        await press(box, 2)
        assert box.brightness == 0
        await asyncio.sleep_ms(300)
        assert box.hw.level == box_module.BRIGHTNESS[0]
        await press(box, 1)
        assert not box.timer.running
        assert 0 < box.timer.left() < 30 * 60_000
        await press(box, 1, 700)
        assert box.timer.left() == 30 * 60_000

    await running(new_box(), check)


async def test_mode_names_start_at_the_left():
    def showing(box):
        return [box.hw.rows[y] >> 2 for y in range(1, 8)]

    def dots(columns, start=0):
        return [sum((c >> y & 1) << x for x, c in enumerate(columns[start:start + 22])) for y in range(7)]

    async def check(box):
        await press(box, 0)  # clock: whole at once, in narrow letters, and it stays put
        name = font.render("clock", narrow=True)
        assert len(name) <= 22 and showing(box) == dots(name)
        box.alert("later")
        await asyncio.sleep_ms(600)
        assert showing(box) == dots(name)
        await press(box, 0)  # the next press shows the next name straight away
        assert showing(box) == dots(font.render("art"))
        box.pinned = "news"
        await press(box, 0)  # weather: too long, so it moves along to its end and stops
        name = font.render("weather", narrow=True)
        assert len(name) > 22 and showing(box) == dots(name)
        await asyncio.sleep_ms(1400)
        assert showing(box) == dots(name, len(name) - 22)
        await asyncio.sleep_ms(1000)
        assert not box._title and box._alerts == []  # then the alert has its turn

    await running(new_box(), check)


async def test_timer_goes_off():
    async def check(box):
        box.command({"timer": 1})
        box.timer._left = 200
        box.timer.start()
        await asyncio.sleep(2)
        assert box.hw.beeps == 3 and not box.timer.running

    await running(new_box(), check)


async def test_rotation_and_message():
    async def check(box):
        box.command({"message": "hi"})
        seen = []
        for _ in range(120):
            if not seen or seen[-1] != box.current:
                seen.append(box.current)
            await asyncio.sleep_ms(50)
        assert "message" in seen and seen.count("clock") >= 2, seen
        box.command({"say": "x" * 50, "beep": True})
        await asyncio.sleep_ms(900)
        assert box.hw.beeps == 3 and any(box.hw.rows[1:])

    await running(new_box(), check)
    assert new_box().message == "hi"  # survives a restart


async def test_alerts_queue():
    async def check(box):
        shown = []
        original = box._alert

        async def record(text, times, beep):
            await original(text, times, beep)
            shown.append(text)

        box._alert = record
        box.command({"say": "one"})
        await asyncio.sleep_ms(100)
        box.command({"say": "two"})
        await asyncio.sleep_ms(1500)
        assert shown == ["one", "two"], shown

    await running(new_box(), check)


async def test_every_egg_plays():
    class Quick:  # skips the waiting
        def __getattr__(self, name):
            return getattr(asyncio, name)

        async def sleep(self, _):
            await asyncio.sleep(0)

        sleep_ms = sleep

    from ledbox import display

    eggs.asyncio = display.asyncio = Quick()
    try:
        for word, egg in eggs.WORDS.items():
            box = new_box()
            drawn = []
            draw = box.display.draw
            paint = box.display.paint

            def record(columns, start=0, part=0):
                draw(columns, start, part)
                drawn.append(any(r >> 2 for r in box.hw.rows[1:]))
                assert not any(r >> 24 for r in box.hw.rows), word

            def record_paint(frame):
                paint(frame)
                drawn.append(any(frame))

            box.display.draw = record
            box.display.paint = record_paint
            await egg(box)
            assert sum(drawn) > 20, word
            assert eggs.find(" " + word.upper()) is egg and word not in box.modes
    finally:
        eggs.asyncio = display.asyncio = asyncio
    assert eggs.find("dinner") is None
    assert all(eggs.find(eggs.surprise()) for _ in range(20))


def test_scenes():
    """Ten minutes of each, checking every frame."""
    from ledbox import scenes

    for name, scene in scenes.SCENES:
        show = scene(lambda: font.render_time(23, 59))
        next(show)
        busy = 0
        frames = range(0, 600_000, 240)
        for t in frames:
            light = bytearray(154)
            show.send((t, light))
            frame = scenes.levels(light)
            assert len(frame) == 154 and max(frame) <= 7, name
            busy += any(frame)
        assert busy > len(frames) * 0.8, (name, busy)


async def test_art():
    async def check(box):
        box.command({"art": "sea"})
        await asyncio.sleep_ms(200)
        art = box.modes["art"]
        assert box.pinned == "art" and art.current == "sea" and box.status()["picture"] == "sea"
        # It starts as the time, exactly as the clock mode draws it
        clock = modes.clock_face(box)
        for y in range(7):
            want = sum(1 << (x + 2) for x in range(22) if clock[x] >> y & 1)
            assert all(box.hw.rows[p + y + 1] >> 2 << 2 == want for p in (0, 8, 16))
        await asyncio.sleep_ms(300)
        assert box.hw.rows[0] >> 2 and not box.hw.rows[8] >> 2 and not box.hw.rows[7] & 3
        await press(box, 1)
        assert art.current == "helix" and art.only is None and box.pinned == "art"
        await press(box, 1)
        assert art.current == "fire"
        for bad in ("nope", 3, None):
            try:
                box.command({"art": bad})
            except ValueError:
                continue
            assert False, bad

    await running(new_box(), check)


async def test_art_ends_on_the_time():
    """Every picture starts and ends as the plain time, so that they join up."""
    class Fast:  # each frame takes 200 ms of pretend time and none of ours
        now = 0

        def __getattr__(self, name):
            return getattr(real, name)

        def ticks_ms(self):
            return self.now

        def localtime(self):
            return (2026, 12, 31, 23, 59, 0, 3, 365)

    async def skip(_):
        fast.now += 200

    class Quick:
        sleep_ms = staticmethod(skip)

    real, fast, modes.time, modes.asyncio = modes.time, Fast(), Fast(), Quick()
    modes.time = fast
    try:
        box = new_box()
        seen = []
        box.display.paint = seen.append
        plain = bytearray(7 if c >> y & 1 else 0 for y in range(7) for c in font.render_time(23, 59))
        for _ in modes.scenes.NAMES:
            seen.clear()
            await box.modes["art"].show(box)
            assert seen[0] == seen[-1] == plain, box.modes["art"].current
            assert any(f != plain for f in seen)
    finally:
        modes.time, modes.asyncio = real, asyncio


def dots(columns):
    return bytearray(7 if c >> y & 1 else 0 for y in range(7) for c in columns)


def test_changes():
    """Every frame of each, for all sorts of times. They must begin and end near the plain time."""
    from ledbox import scenes

    def apart(light, columns):
        return sum(abs(a - b) for a, b in zip(scenes.levels(light), dots(columns)))

    times = [font.render_time(h, m) for h, m in ((12, 34), (12, 35), (9, 59), (10, 0), (11, 11), (23, 58), (0, 0))]
    for name, change, length in changes2.CHANGES:
        assert length <= 4500, name
        for old, new in zip(times, times[1:] + times[:1]):
            was = bytes(old), bytes(new)
            draw = change(old, new)
            for t in list(range(0, length, 60)) + [length]:
                light = bytearray(154)
                draw(t, light)
                assert len(light) == 154, name
                if t == 0:
                    assert apart(light, old) < 80, name
            assert apart(light, new) < 30, name
            assert was == (bytes(old), bytes(new)), name
    assert len(changes2.NAMES) == len(set(changes2.NAMES)) == 29


def test_changes_do_not_repeat():
    deck = changes2.Deck()
    seen = [deck.deal()[0] for _ in range(600)]
    n = len(changes2.CHANGES)
    assert set(seen[:n + 30]) == set(changes2.NAMES)
    for i in range(len(seen)):
        assert seen[i] not in seen[i + 1:i + n - 3]


async def test_clock_changes():
    class Clock:
        minute = 58

        def __getattr__(self, name):
            return getattr(time, name)

        def localtime(self):
            return (2026, 6, 1, 14, self.minute, 0, 0, 152)

    def plain(box, minute):
        want = dots(font.render_time(14, minute))
        rows = box.hw.rows
        lit = [(rows[y + 1] | rows[y + 9] | rows[y + 17]) >> (x + 2) & 1 for y in range(7) for x in range(22)]
        extra = sum(1 for v, w in zip(lit, want) if v and not w)  # a few sparks may be going up
        return extra <= 8 and all(v for v, w in zip(lit, want) if w)

    dealt = []

    def quick(old, new):
        def draw(t, light):
            light[0] = 255

        dealt.append((bytes(old), bytes(new)))
        return draw

    async def check(box):
        clock = box.modes["clock"]
        clock.READ_MS = 100
        clock._deck.deal = lambda: ("quick", quick, 300)
        box.pick("clock")
        await asyncio.sleep_ms(150)
        assert plain(box, 58) and not dealt  # nothing to change from when it's first switched on
        modes.time.minute = 59
        await asyncio.sleep_ms(250)
        assert not plain(box, 59)
        await asyncio.sleep_ms(300)
        assert plain(box, 59)
        assert dealt == [(bytes(font.render_time(14, 58)), bytes(font.render_time(14, 59)))]
        box.pick("timer")  # a minute that passes during another mode is made up for afterwards
        modes.time.minute = 0
        await asyncio.sleep_ms(100)
        box.pick("clock")
        await asyncio.sleep_ms(150)
        assert len(dealt) == 2 and not plain(box, 0)
        await asyncio.sleep_ms(400)
        assert plain(box, 0)
        await press(box, 1)  # the middle button plays another, and goes on to the next
        await press(box, 1)
        assert len(dealt) == 4 and dealt[3][0] == dealt[3][1]
        assert box.problem is None

    modes.time = Clock()
    try:
        await running(new_box(), check)
    finally:
        modes.time = time


def test_living_time_is_easy_to_read():
    """Every mood, sort of weather and build-up, for several times."""
    from ledbox import scenes

    code = {"clear": 0, "rain": 61, "heavy rain": 65, "storm": 95, "snow": 73, "fog": 45, "wind": 1}
    times = [(font.render_time(h, m), font.render_time(h, m + 1)) for h, m in ((12, 34), (9, 58), (20, 8), (1, 11))]
    for weather, c in code.items():
        for n, (name, mood) in enumerate(alive.MOODS):
            face = alive.Face()
            face.mood = mood
            face.weather({"code": c, "wind": 50 if weather == "wind" else 10})
            now, after = times[n % len(times)]
            total = [0] * 154
            for t in range(0, 54000, 50 if weather == "storm" else 200):
                light = bytearray(154)
                face.draw(light, t, now, t % 1000, 60000 - t, after)
                assert len(light) == 154
                if t >= 4000:
                    total = [a + b for a, b in zip(total, light)]
                    frames = t
            frames = (frames - 4000) // (50 if weather == "storm" else 200) + 1
            want = dots(face.squeeze(now))
            on = [v // frames for i, (v, w) in enumerate(zip(total, want)) if w and i % 22 not in alive.COLON]
            off = [v // frames for v, w in zip(total, want) if not w]
            assert min(on) >= alive.LOW and max(off) <= 64, (weather, name, min(on), max(off))
            assert face.sky == {"rain": 1, "heavy rain": 1, "storm": 1, "snow": 1}.get(weather, 0)
    for name, build in alive.BUILDS:
        for now, after in times:
            another, alive._another = alive._another, lambda things, last: build
            face = alive.Face()
            face.mood = alive.moon
            try:
                for t in range(0, 5000, 50):
                    light = bytearray(154)
                    face.draw(light, t, now, t % 1000, 5000 - t, after)
                    for x in (0, 1, 2, 3):  # nothing much happens to digits that will stay the same
                        if name != "fuse" and now[x] == after[x] and name != "gather":
                            assert [light[y * 22 + x] > 0 for y in range(7)] == [now[x] >> y & 1 > 0 for y in range(7)]
            finally:
                alive._another = another


def test_faces_tell_the_time():
    """Over a minute, each face has all of the right dots bright on average, and the rest dim."""
    for name, Look in mega.FACES[1:]:
        for h, m in ((12, 34), (23, 59), (9, 9), (0, 0)):
            look = Look()
            total, clear, frames = [0] * 154, 0, 0
            want = dots(look.face(h, m))
            middle = lambda i: 9 <= i % 22 <= 12
            # The bats and the snake have the edges to themselves
            edge = lambda i: name in ("pong", "snake", "studio", "cycles") and (i % 22 in (0, 1, 21, 20) or i // 22 in (0, 6))
            lit = [i for i, w in enumerate(want) if w and not middle(i)]
            unlit = [i for i, w in enumerate(want) if not w and not middle(i) and not edge(i)]
            for ms in range(0, 54000, 130):
                light = bytearray(154)
                look.draw(light, ms, h, m, ms)
                assert len(light) == 154
                total = [a + b for a, b in zip(total, light)]
                clear += sum(light[i] >= 90 for i in lit) > 0.9 * len(lit)
                frames += 1
            on, off = min(total[i] // frames for i in lit), max(total[i] // frames for i in unlit)
            assert on >= 90 and on > 1.6 * off, (name, h, m, on, off)
            least = {"melt": 0.7, "blast": 0.7, "tetris": 0.45, "bricks": 0.5, "dance": 0.5, "scope": 0.75, "etch": 0.75, "printer": 0.75, "laser": 0.75, "magnet": 0.75}.get(name, 0.9 if isinstance(look, faces3.Sweep) else 0.97)
            assert clear > least * frames, (name, h, m, clear / frames)
    assert faces.Drums(False).digits(0, 5) == (1, 2, 0, 5) and faces.Drums(False).hour(13) == 1


def test_faces_change_on_time():
    """Whatever the hour, and however long they were away, they end up right, and play as well."""
    for name, Look in mega.FACES:
        for h, m, away in ((12, 34, 0), (12, 59, 0), (23, 59, 0), (23, 50, 30), (8, 20, 500)):
            look = Look()
            t = faces.TICKS - 62000  # the count starts again in the middle
            for ms in range(50000, 60000, 40):
                look.draw(bytearray(154), t + ms & faces.TICKS, h, m, ms)
            h, m = faces._after(h, m, 1 + away)
            t += 60000
            right = 0
            for ms in range(0, 9000, 40):
                light = bytearray(154)
                look.draw(light, t + ms & faces.TICKS, h, m, ms)
                if ms == 5200:
                    look.play(t + ms & faces.TICKS)
                if 4700 < ms < 5200:
                    want = dots((look._act if name == "mega" else look).face(h, m))
                    right = max(right, sum(light[i] >= 90 for i, w in enumerate(want) if w and i % 22 not in (10, 11)) /
                                sum(1 for i, w in enumerate(want) if w and i % 22 not in (10, 11)))
            assert right > 0.8, (name, h, m, right)


def test_mega_goes_round_them_all():
    """A different face each minute, and each change starts and ends on the right time."""
    mix = mega.Mega()
    looks, t = [], 0
    for n in range(70):
        h, m = faces._after(22, 50, n)
        before = mix._act and mix._act.face(*mix._now)
        for ms in list(range(0, 6000, 40)) + list(range(6000, 60000, 2000)):
            light = bytearray(154)
            mix.draw(light, t + ms, h, m, ms)
            if before and mix._change and ms in (0, mix._length // 40 * 40):
                # Some are still settling, or have just begun, so most of it will do
                want = [i for i, w in enumerate(dots(before if ms == 0 else mix._act.face(h, m))) if w]
                assert sum(light[i] > 60 for i in want) > 0.6 * len(want), (type(mix._act), ms)
        looks.append(type(mix._act).__name__)
        t += 60000
    assert len(set(looks)) == len(mega.FACES) and "Living" in looks
    for n in range(len(looks) - 17):
        assert len(set(looks[n:n + 18])) == 18, looks[n:n + 18]
    mix.play(t)  # goes on at once, in the same minute
    act = mix._act
    assert mix.busy(t)
    mix.draw(bytearray(154), t, h, m, 30000)
    assert mix._act is not act and mix.busy(t)


def test_radar_sweeps_in_the_new_time():
    """Dots change only as the hand reaches them, by itself and after another face in mega."""
    def check(draw, old, new):
        for ms in range(0, 4400, 40):
            light = bytearray(154)
            draw(light, ms)
            if ms == 480:  # the hand has only just set off, so the hours are as they were
                assert all(light[i] >= 90 for i, w in enumerate(dots(old)) if w and i % 22 < 9)
        assert all(light[i] >= 90 for i, w in enumerate(dots(new)) if w and not 9 < i % 22 < 12)

    radar = faces3.Radar()
    for ms in range(50000, 60000, 40):
        radar.draw(bytearray(154), ms, 12, 59, ms)
    check(lambda light, ms: radar.draw(light, 60000 + ms, 13, 0, ms), radar.face(12, 59), radar.face(13, 0))

    mix = mega.Mega()
    mix.draw(bytearray(154), 0, 12, 59, 59000)
    mix._act, mix._waiting = faces.Alarm(), [faces3.Radar] * 3
    old = mix._act.face(12, 59)
    check(lambda light, ms: mix.draw(light, 1000 + ms, 13, 0, ms), old, radar.face(13, 0))


def test_machines_make_the_new_time():
    """In mega they start from the face before, and end on the new time. One always crashes in time."""
    for name, Look in mega.FACES:
        if name in ("scope", "etch", "printer", "laser", "magnet"):
            mix = mega.Mega()
            mix.draw(bytearray(154), 0, 12, 59, 59000)
            mix._act, mix._waiting = faces.Alarm(), [Look] * 3
            old, new = mix._act.face(12, 59), Look().face(13, 0)
            for ms in range(0, 6500, 40):
                light = bytearray(154)
                mix.draw(light, 1000 + ms, 13, 0, ms)
                assert ms >= Look.LASTS or mix.busy(1000 + ms)
                if ms in (0, 6480):
                    want = [i for i, w in enumerate(dots(new if ms else old)) if w and not 9 < i % 22 < 12]
                    assert sum(light[i] >= 90 for i in want) > 0.8 * len(want), (name, ms)
    bikes = faces3.Cycles()
    crashes = 0
    for ms in range(0, 60000, 40):
        was = bikes._crash
        bikes.draw(bytearray(154), ms, 12, 34, ms)
        crashes += was is None and bikes._crash is not None
        assert all(p in bikes._free for _, wall in bikes._bikes for p in wall)
    assert crashes >= 2, crashes


def test_snake_keeps_off_the_time():
    snake = faces2.Snake()
    longest = 0
    for ms in range(0, 60000, 130):
        light = bytearray(154)
        snake.draw(light, ms, 12, 34, ms)
        body = snake._body
        assert all(p in snake._free for p in body)
        assert all(abs(a - b) in (1, 22) for a, b in zip(body, body[1:])), body
        longest = max(longest, len(body))
    assert longest > 8


def test_pong_is_fair():
    """Bats meet every ball but the last of the minute, which gets past the side that loses the point."""
    for m in (20, 59):
        look = faces.Pong()
        for ms in range(0, 60000, 20):
            look.draw(bytearray(154), ms, 9, m, ms)
            leg, gone = divmod(ms, look.LEG_MS)
            if gone == look.LEG_MS - 20 and leg:
                side = 1 if (leg == 39) == (m == 59) and leg == 39 else 0 if leg == 39 else leg + 1 + (m == 59) & 1
                miss = abs(look._bats[side][1] - look._bounce(look._path[1]))
                assert miss > 30 if leg == 39 else miss <= 12, (m, leg, miss)


async def test_choosing_a_face():
    async def check(box):
        assert box.face == "living" and box.current == "clock"
        for name in ("mega", "living"):
            await press(box, 1, 700)
            assert box.face == name
        for name in mega.NAMES + ["living"]:
            box.command({"face": name})
            await asyncio.sleep_ms(60)
            assert box.status()["face"] == name and box.pinned is None, name
            await press(box, 1)
            await asyncio.sleep_ms(100)
            assert box.current == "clock" and any(box.hw.rows[1:8]), name
        box.command({"mode": "art"})
        await asyncio.sleep_ms(100)
        box.command({"face": "blast"})
        await asyncio.sleep_ms(100)
        assert box.current == box.pinned == "clock"
        settings.CLOCK_SECONDS = 1
        box.command({"mode": "auto"})
        box.message = "Hello there. " * 20
        for _ in range(200):  # its entrance, and 3 seconds of the temperature
            await asyncio.sleep_ms(50)
            if box.current != "clock":
                break
        assert box.current != "clock"  # its turn still ends
        box.command({"face": "pong"})
        await asyncio.sleep_ms(100)
        assert box.current == "clock" and box.pinned is None
        try:
            box.command({"face": "sundial"})
            assert False
        except ValueError:
            pass
        assert box.problem is None, box.problem

    box = new_box()
    settings.CLOCK_SECONDS = 30
    await running(box, check)
    assert new_box().face == "pong"
    os.remove(box_module.STATE_FILE)
    assert new_box().face == "mega"


def test_weather_outside():
    def kind(code, wind=5):
        found = alive.outside({"code": code, "wind": wind})
        return found and found[0]

    assert alive.outside(None) is None and kind(0) is None and kind(3) is None
    assert kind(2, 40) is alive.gusts and kind(45) is alive.fog
    assert kind(51) is kind(67) is kind(80) is kind(82) is alive.rain
    assert kind(71) is kind(77) is kind(85) is alive.snow and kind(99) is alive.storm


async def test_just_the_clock():
    """Once it's picked, nothing else comes up by itself, and it's still picked after a restart."""
    async def check(box):
        box.hw.temperature = lambda: 1 / 0  # it would show it between turns
        await press(box, 0)
        box.notice("Updated")
        occasion, eggs.occasion = eggs.occasion, lambda now: "1337"
        try:
            for _ in range(70):
                await asyncio.sleep_ms(50)
                assert box.current == "clock" and not box._alerts
        finally:
            eggs.occasion = occasion
        assert box.problem is None
        box.command({"timer": 5})
        await asyncio.sleep_ms(3500)

    await running(new_box(), check)
    box = new_box()
    assert box.pinned == "clock" and box.status()["mode"] == "clock"

    async def back(box):
        box.command({"mode": "auto"})
        await asyncio.sleep_ms(3500)

    await running(box, back)
    assert new_box().pinned is None


def test_clock_comes_between_visits():
    box = new_box()
    settings.ROTATION = ("clock", "art", "clock", "news", "dark")
    assert [box._next() for _ in range(7)] == ["clock", "art", "clock", "news", "clock", "dark", "clock"]
    settings.ROTATION = ("art", "news")
    assert [box._next() for _ in range(3)] == ["art", "news", "art"]
    settings.ROTATION = ("clock",)
    assert box._next() == box._next() == "clock"
    clock = box.modes["clock"]
    settings.CLOCK_SECONDS = 120  # leaves time for a visit before the minute changes
    now = time.ticks_ms()
    assert [s for s in range(60) if clock._over(box, now, now, s)] == list(range(8, 22))
    assert not clock._over(box, time.ticks_add(now, 10), now, 10)


def reading(stops):
    """What the light sensor says, this many doublings of its resistance up from 100k."""
    return int(65536 * 2 ** stops / (1 + 2 ** stops))


def test_shade():
    """Hands, dusk, lamps and torches, in rooms from sunny to dim."""
    from ledbox.dark import Shade

    def run(shade, stops, ms):
        dark = 0
        for _ in range(ms // 40):
            shade.update(reading(stops + random.uniform(-0.08, 0.08)), 40)
            dark += shade.dark
        return dark * 40

    for room in (-6, -4, -2, 0, 1.5):
        shade = Shade(reading(room))
        assert not run(shade, room, 20_000), room
        assert not run(shade, room + 0.6, 600) and shade.lean > 50, room  # a hand coming near
        assert run(shade, room + 2.2, 1000) > 800 and shade.lean == 256, room  # and over it
        assert run(shade, room + 1.5, 30_000) == 30_000, room  # lit a little by the LEDs
        assert abs(shade.room_reading() - reading(room)) < 3000, room
        assert run(shade, room, 1000) < 300 and shade.lean < 50, room
        assert not shade.glare
        run(shade, room - 2, 300)
        assert shade.glare > 100, room  # a torch
        run(shade, room - 2, 20_000)
        assert not shade.glare, room  # it was only the big light going on
        # Putting out one light of several, or leaving something in front of it for good
        assert run(shade, room, 60_000) > 59_000, room
        run(shade, room, 60_000)
        assert not shade.dark, room

    shade = Shade(reading(-3))
    dark = 0
    for i in range(600):  # dusk, over ten minutes
        dark += run(shade, -3 + i * 0.009, 1000)
    assert not dark
    assert run(shade, 4, 200_000) > 199_000  # with no light at all, it stays dark
    assert not run(shade, 0, 1000) > 400



def test_shade_with_real_hands():
    """Readings from the real clock on an afternoon: a hand on the end of it, then a few cm away."""
    from ledbox.dark import Shade

    def run(shade, reading, seconds):
        """How much of the time it was dark, after the first second."""
        dark = 0
        for i in range(seconds * 25):
            shade.update(reading + random.randint(-reading // 100, reading // 100), 40)
            dark += shade.dark and i >= 25
        return dark / (seconds * 25 - 25)

    for before, after in ((22400, 22400), (22400, 19800), (19800, 19800)):
        for touching in (40000, 41750, 44746):
            shade = Shade(before)
            assert run(shade, before, 10) == 0
            assert run(shade, touching, 4) == 1, (before, touching)
            assert run(shade, 31100, 4) == 0 or before < 20000, before  # moving back a little lets go, unless it was borderline
            run(shade, after, 5)
            assert run(shade, 31100, 4) == 0 and shade.lean > 80, after  # near isn't enough
            assert run(shade, 31100, 20) == 0
            assert run(shade, touching, 4) == 1, (after, touching)  # and lingering there first is fine
            assert run(shade, after, 4) == 0


def test_flock():
    """It makes every time exactly, and leaves nothing of it behind."""
    from ledbox.dark import Flock
    from ledbox.scenes import levels

    flock = Flock()
    for hour, minute in ((8, 8), (11, 11), (23, 59), (0, 0)):
        for _ in range(200):
            flock.step(False)
        face = font.render_time(hour, minute)
        flock.aim(face)
        for _ in range(100):
            flock.step(True, 256, 0, 0)
        light = bytearray(154)
        flock.draw(light)
        assert levels(light) == bytearray(7 if c >> y & 1 else 0 for y in range(7) for c in face), (hour, minute)
        face = font.render_time(hour, minute + 1)  # and the minute turning over
        flock.aim(face)
        for _ in range(100):
            flock.step(True, 256, 0, 9000)
        light = bytearray(154)
        flock.draw(light, 256, 0, 9000)
        assert [v > 3 for v in levels(light)] == [bool(c >> y & 1) for y in range(7) for c in face]
    lit = 0
    for i in range(5000):  # played with at random, it never gets lost
        flock.step(i % 700 > 600, random.randint(0, 256), random.choice((0, 0, 256)), 9000)
        light = bytearray(154)
        flock.draw(light)
        lit += any(light)
    assert lit > 4000, lit
    for _ in range(400):
        flock.step(False)
    assert all(-1024 < m[0] < 6656 and -1024 < m[1] < 2816 for m in flock.motes)


async def test_dark():
    def shown(box):
        clock = modes.clock_face(box)
        want = [sum(1 << (x + 2) for x in range(22) if clock[x] >> y & 1) for y in range(7)]
        return [box.hw.rows[17 + y] >> 2 << 2 for y in range(7)] == want

    async def check(box):
        box.hw.dark = 8000
        box.pick("dark")
        await asyncio.sleep_ms(1200)
        rows = box.hw.rows
        assert box.current == "dark" and any(rows[1:]) and not shown(box)
        assert not rows[0] >> 2 and not rows[7] & 3  # no day either
        level = box.hw.level
        box.hw.dark = 40000  # a hand, which would dim the box if it were the room
        await asyncio.sleep_ms(3600)
        assert shown(box) and rows[0] >> 2 and box.hw.level == level
        box.hw.dark = 8000
        await asyncio.sleep_ms(1500)
        assert not shown(box) and not rows[0] >> 2
        await press(box, 1)  # the button does the same
        await asyncio.sleep_ms(3600)
        assert shown(box) and box.pinned == "dark"
        box.pick("clock")
        await asyncio.sleep_ms(400)
        assert rows[0] >> 2 and box.modes["dark"].reading(box) == 8000

    await running(new_box(), check)


async def test_dark_takes_turns():
    settings.DARK_SECONDS, seconds = 0, settings.DARK_SECONDS  # which means 12
    try:
        box = new_box()
        box.pinned = None
        start = time.ticks_ms()
        await box.modes["dark"].show(box)
        assert 13_000 < time.ticks_diff(time.ticks_ms(), start) < 15_000
        assert not any(r >> 2 for r in box.hw.rows)
    finally:
        settings.DARK_SECONDS = seconds


def unweave(words):
    """What each of the 4 pictures lights, for how long: a dictionary for each. And how long they last."""
    pictures, times = [], []
    for start in range(0, len(words), len(words) // 4):
        lit, ticks = {}, 0
        for i in range(start, start + len(words) // 4, 2):
            dots, how = words[i], words[i + 1]
            row = (how & 1) + (how >> 1 & 2) + (how >> 4 & 4) - 1
            on = (how >> 7 & 0xFFF) + 2
            ticks += 169 + on + (how >> 19)
            for x in range(32):
                if dots >> x & 1:
                    lit[(x - 2, row)] = lit.get((x - 2, row), 0) + on
        pictures.append(lit)
        times.append(ticks)
    return pictures, times


def test_ghost_is_hidden_from_eyes():
    words = array("I", [0] * ghost.LENGTH)
    columns = ghost.haunt(0)
    glow = bytearray([i % 32 for i in range(154)])
    for power in box_module.BRIGHTNESS:
        ghost.weave(words, glow, columns, power)
        pictures, times = unweave(words)
        assert min(times) == max(times)
        assert abs(15_000_000 / sum(times) - 120.5) < 0.2  # slower than this could be seen
        assert pictures[0] == pictures[1] and pictures[2] == pictures[3]
        # Every dot is in one picture or the other, for a time that depends only on the glow
        seen = {}
        for lit, inside in ((pictures[0], 1), (pictures[2], 0)):
            for (x, y), ticks in lit.items():
                assert 0 <= x < 22 and columns[x] >> y & 1 == inside
                assert seen.setdefault(glow[y * 22 + x], ticks) == ticks
        assert len(seen) == 31 and seen[31] >= seen[16] >= seen[8] >= seen[1]
        assert abs(seen[31] - 3410 * power) <= 10


def test_ghost_can_be_tuned():
    words = array("I", [0] * ghost.LENGTH)
    glow = bytearray([31] * 154)
    for tenths in range(1000, 2501, 7):
        ghost.weave(words, glow, ghost.haunt(0), 1, tenths / 10)
        ticks = 0
        for i in range(1, len(words), 2):
            on, off = (words[i] >> 7 & 0xFFF) + 2, words[i] >> 19
            assert words[i] >= 0 and on < 4096 and off < 8192
            ticks += 169 + on + off
        assert abs(15_000_000 / ticks - tenths / 10) < 0.07, tenths


async def test_ghost_tuning_is_live():
    async def check(box):
        box.pick("ghost")
        await asyncio.sleep_ms(200)
        box.command({"ghost_hz": 125})
        await asyncio.sleep_ms(200)
        assert box.current == "ghost" and box.hw.streaming and box.status()["ghost_hz"] == 125
        assert abs(15_000_000 / sum(unweave(box.hw.streams[-1])[1]) - 125) < 0.05
        assert box_module.Box(FakeHardware(), settings).ghost_hz == 125  # it's saved
        box.command({"ghost_hz": ghost.USUAL})

    await running(new_box(), check)


def test_ghost_words():
    assert ghost.split("look closer") == ["look", "closer"]
    assert ghost.split(" I am  here ") == ["I", "am", "here"]
    assert "".join(ghost.split("incomprehensibilities WWWWWWWWWW")) == "incomprehensibilitiesWWWWWWWWWW"
    assert ghost.split("") == []
    for lot in ghost.split("the quick brown fox jumps over 13 lazy dogs, \u00a35 each WWWWWWWWWWW"):
        assert len(ghost.write(lot)) <= 22, lot
    for creature in ghost.CREATURES:
        for t in range(0, 30000, 100):
            assert len(creature(t)) == 22 and any(creature(t))
    for t in range(0, 200000, 997):
        assert 10 <= min(ghost.glow(t)) and max(ghost.glow(t)) <= ghost.TOP


async def test_ghost():
    async def check(box):
        box.command({"ghost": " boo "})
        await asyncio.sleep_ms(400)
        assert box.current == "ghost" and box.hw.streaming and box.status()["ghost"] == "boo"
        assert len(box.hw.streams) > 3
        await press(box, 1)  # on to the word
        await asyncio.sleep_ms(100)
        inside = unweave(box.hw.streams[-1])[0][0]
        want = ghost.still(ghost.write("boo"))(0)
        assert sorted(inside) == [(x, y) for x in range(22) for y in range(7) if want[x] >> y & 1]
        box.alert("hi")  # anything else gets the ordinary display back
        await asyncio.sleep_ms(200)
        assert not box.hw.streaming and any(r >> 2 for r in box.hw.rows)
        box.pick("clock")
        await asyncio.sleep_ms(300)
        assert not box.hw.streaming
        assert box_module.Box(FakeHardware(), settings).secret == "boo"  # it's saved
        box.command({"ghost": ""})
        assert box.secret == ""

    await running(new_box(), check)


def test_occasions():
    assert eggs.occasion((2026, 12, 31, 23, 59, 49, 3, 365)) is None
    assert eggs.find(eggs.occasion((2026, 12, 31, 23, 59, 50, 3, 365))) is eggs.countdown
    assert eggs.occasion((2027, 1, 1, 17, 0, 0, 4, 1)) == "party"
    assert eggs.occasion((2027, 1, 2, 17, 0, 0, 5, 2)) is None


async def test_countdown_reaches_new_year():
    class Clock:
        second = 57

        def localtime(self):
            self.second += 1
            return (2026, 12, 31, 23, 59, self.second, 3, 365) if self.second < 60 else (2027, 1, 1, 0, 0, 0, 4, 1)

    said = []

    class Screen:
        def centre(self, columns):
            said.append(columns)

        async def scroll(self, columns):
            said.append(columns)

        def draw(self, columns):
            pass

    class Fake:
        display = Screen()

    async def no_fireworks(box):
        pass

    real, eggs.time, show, eggs.fireworks = eggs.time, Clock(), eggs.fireworks, no_fireworks
    try:
        await eggs.countdown(Fake())
    finally:
        eggs.time, eggs.fireworks = real, show
    assert said == [font.render("2"), font.render("1"), font.render("Happy New Year 2027!")]


async def test_hold_bottom_for_a_surprise():
    async def check(box):
        shown = []
        box.alert = lambda text, *_: shown.append(text)
        await press(box, 2, 700)
        assert len(shown) == 1 and eggs.find(shown[0]) and box.brightness == "auto"

    await running(new_box(), check)


async def test_every_mode_draws():
    async def check(box):
        for mode in box.modes:
            for full in (False, True):
                box.news = [("BBC News", "Hello")] if full else []
                box.weather = feeds.parse_weather(FORECAST, "Leith") if full else None
                box.message = "Hello" if full else ""
                box.pick(mode)
                await asyncio.sleep_ms(300)
                lit = [r >> 2 for r in box.hw.rows[1:]]
                assert any(lit), (mode, full)
                assert not any(r >> 24 for r in box.hw.rows), "drew off the edge"

    await running(new_box(), check)


def test_bad_commands():
    box = new_box()
    for bad in ([], {"nope": 1}, {"mode": "x"}, {"brightness": 9}, {"timer": 0}, {"timer": "5"},
                {"say": "x", "times": "y"}, {"ghost": 5}, {"ghost_hz": 60}, {"ghost_hz": 251}, {"ghost_hz": "120"}, {"ghost_hz": True}):
        try:
            box.command(bad)
        except ValueError:
            continue
        assert False, bad


async def test_fetching():
    async def site(reader, writer):
        path = (await reader.readline()).split()[1].decode()
        ranged = False
        while True:
            line = (await reader.readline()).strip().lower()
            if not line:
                break
            ranged = ranged or line == b"range: bytes=4-"
        if path == "/moved":
            writer.write(b"HTTP/1.0 302 Found\r\nLocation: /rss\r\n\r\n")
        elif path == "/rss":
            writer.write(b"HTTP/1.0 200 OK\r\n\r\n" + RSS)
        elif path == "/held":  # the connection stays open afterwards
            writer.write(b"HTTP/1.0 200 OK\r\nContent-Length: 7\r\n\r\nonly7..")
            await writer.drain()
            await asyncio.sleep(3)
        elif path == "/part":
            writer.write(b"HTTP/1.0 206 Partial Content\r\nContent-Length: 3\r\n\r\n7.." if ranged
                         else b"HTTP/1.0 200 OK\r\nContent-Length: 7\r\n\r\nonly7..")
        elif path == "/short":
            writer.write(b"HTTP/1.0 200 OK\r\nContent-Length: 10\r\n\r\nonly7..")
        elif path == "/whole":
            writer.write(b"HTTP/1.0 200 OK\r\ncontent-length: 7\r\n\r\nonly7..")
        elif path.startswith("/geo"):
            assert path.endswith("St%20Andrews"), path
            writer.write(b"HTTP/1.0 200 OK\r\n\r\n" + json.dumps(
                {"results": [{"name": "St Andrews", "latitude": 1, "longitude": 2}]}).encode())
        elif path.startswith("/weather"):
            writer.write(b"HTTP/1.0 200 OK\r\n\r\n" + json.dumps(FORECAST).encode())
        else:
            writer.write(b"HTTP/1.0 404 Not Found\r\n\r\n")
        await writer.drain()
        writer.close()
        await writer.wait_closed()

    server = await asyncio.start_server(site, "127.0.0.1", 8123)
    here = "http://127.0.0.1:8123/"
    net.GEOCODE, net.FORECAST = here + "geo?name=", here + "weather?%s,%s"
    box = new_box()
    settings.LOCATION = "St Andrews"
    settings.NEWS_FEEDS = (("Down", here + "gone"), ("BBC", here + "moved"))
    await net.fetch_news(box)
    assert box.news[0] == ("BBC", 'Tea & "cake"') and len(box.news) == 3
    await net.fetch_weather(box)
    assert box.weather["place"] == "St Andrews" and box.weather["temp"] == -5
    assert box.weather["tomorrow"]["rain"] == 0 and box.utc_offset == 3600
    got = []
    await net.get(here + "whole", got.append)
    assert got == [b"only7.."]
    try:
        await net.get(here + "short", got.append)
        assert False
    except OSError as e:
        assert "3 bytes early" in str(e)
    start = time.ticks_ms()
    await net.get(here + "held", got.append)
    assert got[-1] == b"only7.." and time.ticks_diff(time.ticks_ms(), start) < 1000
    await net.get(here + "part", got.append, None, "Range: bytes=4-\r\n")
    assert got[-1] == b"7.."
    try:
        await net.get(here + "whole", got.append, None, "Range: bytes=4-\r\n")
        assert False
    except net.BadStatus:  # it sent the whole file instead
        pass
    await net.get(here + "short", lambda chunk: True)  # stopping on purpose is fine
    server.close()
    await server.wait_closed()


async def ask(raw):
    r, w = await asyncio.open_connection("127.0.0.1", 8124)
    w.write(raw)
    await w.drain()
    reply = b""
    while True:
        chunk = await r.read(1024)
        if not chunk:
            break
        reply += chunk
    w.close()
    head, _, body = reply.partition(b"\r\n\r\n")
    return int(head.split()[1]), body


async def test_web_page_starts_whether_or_not_wifi_was_already_connected():
    class Wlan:
        def __init__(self, connected):
            self.connected = connected

        def isconnected(self):
            return self.connected

        def ifconfig(self):
            return ("192.168.1.2",)

    async def join(box, wlan):
        wlan.connected = True
        return True

    async def nothing(box):
        pass

    async def serve(box):
        served.append(1)

    sys.modules["network"] = type("network", (), {"hostname": lambda name: None})
    names = ("wifi", "_join", "fetch_weather", "fetch_time", "fetch_news")
    old = [getattr(net, n) for n in names] + [web.serve]
    settings.WIFI_NAME, settings.UPDATE_REPO, repo = "x", "", settings.UPDATE_REPO
    net._join = join
    net.fetch_weather = net.fetch_time = net.fetch_news = nothing
    web.serve = serve
    try:
        for connected in (True, False):
            served = []
            net.wifi = lambda: Wlan(connected)
            task = asyncio.create_task(net.run(new_box()))
            await asyncio.sleep_ms(50)
            task.cancel()
            assert served == [1], connected
    finally:
        settings.WIFI_NAME, settings.UPDATE_REPO = "", repo
        for n, f in zip(names, old):
            setattr(net, n, f)
        web.serve = old[-1]
        del sys.modules["network"]


async def test_pause():
    async def check(box):
        for name in ("clock", "news", "art"):
            box.pick(name)
            await asyncio.sleep_ms(60)
            await box.pause("18")
            still = bytes(box.hw.rows)
            draws = []
            paint, draw = box.display.paint, box.display.draw
            box.display.paint = box.display.draw = lambda *a: draws.append(1)
            await asyncio.sleep_ms(300)
            assert not draws and box.hw.rows[17] == still_row(still), name
            box.display.paint, box.display.draw = paint, draw
            box.resume()
            await asyncio.sleep_ms(300)
            assert box.current == name and bytes(box.hw.rows) != still, name

    def still_row(b):
        from array import array
        return array("I", b)[17]

    await running(new_box(), check)


async def test_web():
    box = new_box()
    server = await web.serve(box, 8124)
    status, body = await ask(b"GET / HTTP/1.1\r\n\r\n")
    assert status == 200 and body.startswith(b"<!DOCTYPE") and body.strip().endswith(b"</script>")

    def post(body, kind="application/json"):
        return ("POST /api HTTP/1.1\r\nContent-Type: %s\r\nContent-Length: %d\r\n\r\n%s"
                % (kind, len(body), body)).encode()

    status, body = await ask(post('{"mode": "news"}'))
    assert status == 200 and json.loads(body)["mode"] == "news" and box.pinned == "news"
    for bad in (post('{"mode": "x"}'), post("{"), post("{}", "text/plain"), b"\r\n",
                b"POST /api HTTP/1.1\r\nContent-Length: 99999\r\n\r\n"):
        assert (await ask(bad))[0] == 400, bad
    assert (await ask(b"GET /config.py HTTP/1.1\r\n\r\n"))[0] == 404
    server.close()
    await server.wait_closed()


failed = 0
for name, test in sorted(globals().items()):
    if name.startswith("test_"):
        forget()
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
