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
