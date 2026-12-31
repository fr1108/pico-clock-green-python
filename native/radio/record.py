"""The first try at recording the raw radio signal.

    mpremote run native/radio/record.py

An older relative of this Wi-Fi chip can record what its receiver hears into the memory it
otherwise uses for outgoing packets. This tries the same steps, a little at a time:

1. Do the registers involved exist? They'd keep what's written to them.
2. Can that memory be written and read back?
3. Does a short recording move the chip's own marker along, and change the memory?
4. If so, make longer ones while packets arrive, for working out the room from later.

It takes under a minute, needs nobody there, stops at the first sign of trouble and restarts the
box. record.log says how it went. record.bin has the longer recordings: LONG bytes each, 4 bytes
a sample.
"""
import os
import random
import struct
import time

import radio_probe
from radio_probe import Stop

END = 0xB000
SHORT, LONG = 512, 8192
MARK = 0x5AA5C33C
COUNT = 24
# In the order that Broadcom's open driver sets them, for the older chip. `mode` picks the signal
CLOCK = (0x6DA, 0x2008)


def settings(mode):
    return (
        (0x555, 0), (0x5A6, 5), (0x5A2, mode | mode << 6), (0x5CF, 3), (0x5A5, 3),
        (0x583, 0), (0x584, 0), (0x585, 0x0FFF), (0x586, 0), (0x580, 0x4501), CLOCK,
    )


def packed(pairs):
    return b"".join(struct.pack("<HH", *pair) for pair in pairs)


def words(radio, d11, first, end):
    out = bytearray()
    part = bytearray(SHORT)
    for at in range(first, end, SHORT):
        radio.stored(d11, at, part)
        out += part
    return out


def short(probe, name, pairs):
    """Make a short recording. (did the marker move, how many samples were stored)"""
    radio, d11, first = probe.radio, probe.d11, END - SHORT
    probe.feed()
    radio.mark(d11, first, END, MARK)
    for _ in range(5):
        got = radio.capture(d11, first, END, packed(pairs))
        if got:
            break
    else:
        probe.log("%s: the chip's own software kept getting in the way" % name)
        return False, 0
    data = struct.unpack("<%dI" % (SHORT // 4), words(radio, d11, first, END))
    stored = [w for w in data if w != MARK]
    probe.log("%s: marker went from %04x to %04x in %d us, %d of %d stored, %d different: %s" % (
        name, got[0], got[1], got[2], len(stored), len(data), len(set(stored)), " ".join("%08x" % w for w in data[:12])))
    return got[0] != got[1], len(stored)


def record(probe, out):
    radio, d11, log = probe.radio, probe.d11, probe.log
    log("hardware %08x, clocks %04x, phy control %04x, recording from %04x to %04x at %04x" % (
        (radio.read(d11 + 0x15C, 4),) + tuple(radio.read(d11 + r, 2) for r in (0x4F0, 0x492, 0x552, 0x554, 0x556))))
    probe.check_strength()

    kept = 0
    wanted = [pair for pair in settings(2) if pair[1] and pair[0] != 0x580]
    for reg, value in wanted:
        probe.feed()
        got = radio.keeps(d11, reg, value)
        kept += got == value
        log("register %x: wrote %x, kept %s" % (reg, value, "?" if got is None else "%x" % got))
    log("%d of %d registers keep what's written" % (kept, len(wanted)))

    first = END - SHORT
    radio.mark(d11, first, END, MARK)
    good = sum(w == MARK for w in struct.unpack("<%dI" % (SHORT // 4), words(radio, d11, first, END)))
    log("packet memory: %d of %d words read back" % (good, SHORT // 4))
    if good < SHORT // 4:
        raise Stop("the packet memory can't be used this way")

    # Nothing should change by itself, or a change later would mean nothing
    if short(probe, "no settings", ())[1]:
        raise Stop("the memory changes without a recording")
    best = None
    markers = 0
    for mode in (2, 0, 1, 3, 4, 5, 6, 7):
        moved, stored = short(probe, "mode %d" % mode, settings(mode))
        markers += moved
        if stored > 100 and best is None:
            best = mode
        if probe.strength() is None:
            raise Stop("the signal strength stopped")
    if best is None:
        log("RESULT: nothing was stored, and the marker moved in %d of 8 modes" % markers)
        return
    log("recording works in mode %d" % best)

    space = os.statvfs("/")
    count = min(COUNT, max(0, space[0] * space[3] - 60000) // LONG)
    for i in range(count):
        probe.feed()
        for _ in range(3):
            probe.nudge()
        time.sleep_us(random.randint(0, 3000))
        got = radio.capture(d11, END - LONG, END, packed(settings(best)))
        if got:
            out.write(words(radio, d11, END - LONG, END))
        log("long %d: %s" % (i, got and "marker went from %04x to %04x in %d us" % got))
        time.sleep_ms(30)
    probe.check_strength()
    log("RESULT: recorded")


if __name__ == "__main__":
    radio_probe._run("record.log", "record.bin", record)
