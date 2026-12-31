"""A stand-in for ledbox.hw.Hardware, so the box can run without one."""
import time
from array import array


class FakeHardware:
    def __init__(self):
        self.rows = array("I", [0] * 24)
        self.level = None
        self.dark = 20000
        self.down = [False] * 3
        self.beeps = 0
        self.clock = None
        self.streams = []  # what was streamed since steady(), oldest first
        self.streaming = False

    def stream(self, words):
        self.streaming = True
        self.streams.append(tuple(words))

    def steady(self):
        self.streaming = False

    def brightness(self, level):
        self.level = level

    def darkness(self):
        return self.dark

    def pressed(self, button):
        return self.down[button]

    def buzzer(self, on):
        self.beeps += 1 if on else 0

    def set_clock(self, seconds):
        self.clock = time.localtime(seconds)

    def temperature(self):
        return 21.25
