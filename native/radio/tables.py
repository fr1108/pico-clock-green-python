"""Carries on radio_probe.survey(), a few of the Wi-Fi chip's tables at a time.

    mpremote run native/radio/tables.py

Each run reads the next few tables and restarts the box, so do it again until it says ALL DONE.
Which tables have been tried is kept in tables.txt. A table is noted there before it's touched.
So one that stops the chip, or hangs the box, isn't tried again.

Each run adds to tables.log and to tables.map, which is a series of records: the table (1 byte),
the first entry (1 byte), then the first look at 64 entries, 4 bytes each. The driver's own
messages only go to the USB output, so save that too.
"""
import struct
import time

import radio_probe
from radio_probe import BLOCK, DEEP, LOOKS, Stop, changes

BATCH = 8
# The last search stopped as it started on 1f, so that comes last. If something else stops
# the chip first, 1f wasn't to blame.
ORDER = [n for n in range(0x20, 0x80) if n != 0x21] + [0x1F]
KNOWN = 7  # has plenty in it, and doesn't change


class Counting:
    """The radio module, counting the table reads since the box started."""

    def __init__(self, radio):
        self.reads = 0
        self.read = radio.read
        self.phy = radio.phy
        self.state = radio.state
        self._table = radio.table

    def table(self, *args):
        self.reads += 1
        return self._table(*args)


def progress():
    """{table: what became of it}"""
    try:
        with open("tables.txt") as f:
            return {int(line.split()[0], 16): line.split(None, 1)[1].strip() for line in f if len(line.split()) > 1}
    except OSError:
        return {}


def note(number, what):
    with open("tables.txt", "a") as f:
        f.write("%x %s\n" % (number, what))


def answering(probe):
    """How long the chip takes to answer again, in ms, or None if it doesn't within 3 seconds."""
    start = time.ticks_ms()
    while True:
        probe.feed()
        try:
            if probe.radio.read(0x18000000, 4) & 0xFFFF == 0xA9AF and probe.radio.read(probe.d11 + 0x3E0, 2) == 0xDC00:
                return time.ticks_diff(time.ticks_ms(), start)
        except OSError:
            pass
        if time.ticks_diff(time.ticks_ms(), start) > 3000:
            return None
        time.sleep_ms(50)


def known(probe):
    looks = probe.look(("table", KNOWN, 0, BLOCK), 1)
    if not looks or len(set(looks[0])) < 10:
        raise Stop("table %x, which has plenty in it, didn't read properly" % KNOWN)
    return looks[0]


def one(probe, number, out):
    """Read one table. What became of it, in words."""
    values, moved, missed = set(), 0, 0
    for first in range(0, DEEP, BLOCK):
        try:
            looks = probe.look(("table", number, first, BLOCK), LOOKS)
        except OSError as e:
            took = answering(probe)
            note(number, "STOPPED THE CHIP at entry %x" % first)
            raise Stop("table %x from entry %x, after %d reads: %r. The chip %s" % (
                number, first, probe.radio.reads, e,
                "didn't answer again" if took is None else "answered again after %d ms" % took))
        missed += LOOKS - len(looks)
        if not looks:
            continue
        out.write(struct.pack("<BB%dI" % BLOCK, number, first, *looks[0]))
        for i in changes(looks):
            moved += 1
            probe.log("table %x %x: %s" % (number, first + i, " ".join("%x" % look[i] for look in looks)))
        for look in looks:
            values.update(look)
    what = "%d entries changed" % moved if moved else "nothing changed"
    if len(values) == 1:
        what += ", one value throughout: %x" % list(values)[0]
    if missed:
        what = "NOT READ PROPERLY, %d of %d looks failed; %s" % (missed, LOOKS * DEEP // BLOCK, what)
    return what


def batch(probe, out):
    probe.radio = Counting(probe.radio)
    before = progress()
    for number in [n for n, what in before.items() if what == "started"]:
        note(number, "HUNG THE BOX")  # it never got as far as saying what happened
        probe.log("table %x hung the box last time, so it's being left out" % number)
        before[number] = "HUNG THE BOX"
    left = [n for n in ORDER if n not in before]
    probe.check_strength()
    same = known(probe)
    for number in left[:BATCH]:
        note(number, "started")
        what = one(probe, number, out)
        out.flush()
        note(number, what)
        probe.log("table %x: %s" % (number, what))
    if known(probe) != same:
        raise Stop("table %x changed, so the last few may be wrong" % KNOWN)
    probe.log("%d reads in this run" % probe.radio.reads)
    left = left[BATCH:]
    if left:
        probe.log("RESULT: batch finished, %d tables left. Run it again" % len(left))
        return
    probe.log("RESULT: ALL DONE")
    for number, what in sorted(progress().items()):
        probe.log("  %x: %s" % (number, what))


def main():
    radio_probe._run("tables.log", "tables.map", batch)


class _Append:
    """`open`, adding to the files rather than starting them again."""

    def __call__(self, name, mode="r"):
        return open(name, mode.replace("w", "a"))


radio_probe.open = _Append()  # _run looks here before the built-in one
if __name__ == "__main__":
    main()
