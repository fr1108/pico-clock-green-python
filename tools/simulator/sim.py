"""Runs the real box code in a browser, with JavaScript standing in for the hardware."""
import asyncio
import json
import random
import time
from array import array

import js

from ledbox import box as box_module
from ledbox import eggs, modes, settings


class LocalTime:
    """`time`, but in the viewer's time zone: MicroPython only knows UTC here."""

    def __getattr__(self, name):
        return getattr(time, name)

    def localtime(self):
        return time.localtime(time.time() + int(js.utcOffset()))


box_module.time = modes.time = eggs.time = LocalTime()


class Hardware:
    def __init__(self):
        self.rows = array("I", [0] * 24)

    def brightness(self, level):
        js.setLevel(level)

    def stream(self, words):
        if hasattr(js, "stream"):  # the page works out what eyes and cameras see
            js.stream(*words)
        else:
            self._blend(words)

    def steady(self):
        if hasattr(js, "stream"):
            js.stream()

    def _blend(self, words):
        """Put what an eye would see in `rows`."""
        for row in range(1, 8):
            total = [0] * 24
            for i in range(2 * (row - 1), len(words), 14):
                ticks = (words[i + 1] >> 7 & 0xFFF) + 2
                for x in range(24):
                    if words[i] >> x & 1:
                        total[x] += ticks
            most = max(1, max(total))
            for bit in range(3):
                self.rows[row + 8 * bit] = sum(
                    1 << x for x in range(24) if total[x] * 6 // most >> bit & 1
                )

    def darkness(self):
        return int(js.darkness())

    def pressed(self, button):
        return bool(js.isPressed(button))

    def buzzer(self, on):
        js.buzzer(on)

    def set_clock(self, seconds):
        pass

    def temperature(self):
        return js.temperature()


async def draw(rows):
    last = None
    while True:
        now = tuple(rows)
        if now != last:
            last = now
            js.drawRows(*now)
        await asyncio.sleep_ms(10)


random.seed(int(time.time() * 1000) & 0x3FFFFFFF)  # a browser starts the same way every time
hw = Hardware()
box = box_module.Box(hw, settings)


def command(text):
    """Same commands as the box's web page. Returns its status, or the error."""
    try:
        box.command(json.loads(text))
    except Exception as e:
        return json.dumps({"error": str(e)})
    return json.dumps(box.status())


def speed(pixels):
    """Change the scrolling speed, in pixels a second."""
    box.display.set_speed(pixels)


def story():
    tale = box.modes["story"]
    return json.dumps({
        "looking": tale.looking, "text": tale.told if tale.looking else tale.text,
        "stage": tale.stage, "layer": tale.layer, "at": tale.at,
        "word": tale.word, "chance": tale.chance, "rivals": tale.rivals,
    })


asyncio.create_task(box.run(draw(hw.rows)))
