"""The whole walk test in as little memory as the box has. MicroPython on a computer uses twice as much for
each object, so half a megabyte stands in for the box's 256 KB:

    micropython -X heapsize=512K tests/test_path_memory.py
"""
import gc
import sys

here = __file__.rsplit("/", 2)[0] if __file__.count("/") > 1 else "."
sys.path[:0] = sys.argv[1:] + [here + "/native/radio", here]
import random
import struct


class Clock:
    now = 0

    def ticks_ms(self):
        return Clock.now

    def ticks_diff(self, a, b):
        return a - b

    def sleep_ms(self, ms):
        Clock.now += ms


class Listener:
    """Hands over notes the way listen.Listener does, garbage included."""

    def __init__(self, *a):
        self.noted, self.next = 0, 0

    def on(self, value):
        pass

    senders = on

    def notes(self):
        out = bytearray(16)
        struct.unpack("<4I", out)
        found = []
        while self.next <= Clock.now:
            for kind in (0x80, 0x88) if self.noted % 2 else (0x80,):
                out = bytearray(8)
                struct.pack_into("<BbBBI", out, 0, 0, -50 - random.randint(0, 5), 2, kind, (self.next * 1000 + 3000000000) & 0xFFFFFFFF)
                found += [struct.unpack_from("<BbBBI", out, 0)]
            self.next += 102
            self.noted += 1
        return found, 0


class Probe:
    radio = None

    def strength(self):
        return -50

    def log(self, line):
        print(line)

    def show(self, word):
        pass

    feed = lambda self: None


class Module:
    def __init__(self, **names):
        for k, v in names.items():
            setattr(self, k, v)


class WLAN:
    def __init__(self, i):
        pass

    def isconnected(self):
        return True


sys.modules["network"] = Module(WLAN=WLAN, STA_IF=0)
import listen
import path

path.time = Clock()
listen.Listener = Listener
ballast = [bytearray(1000) for _ in range(150)]  # what the box's own display, font and settings take, and more
gc.collect()
with open("/tmp/ledbox-path.csv", "wb") as out:
    path.work(Probe(), out, ("Box", b"123456", ""))
gc.collect()
bytearray(20000)  # there's still a big gap
print("ok, %d bytes free" % gc.mem_free())
