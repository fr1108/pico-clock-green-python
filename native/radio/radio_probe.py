"""Finds out whether the Wi-Fi chip will show how a room changes the signal.

To decode a packet, a Wi-Fi radio first measures how the room has bent the signal at each
of about 52 frequencies: the channel estimate. People change it when they move. This chip's
firmware doesn't pass it on, and nobody seems to have published where it is kept. So there
are two steps:

    mpremote exec "import radio_probe; radio_probe.survey()"

takes about two minutes and needs nobody there. It looks for anything inside the radio that
changes as packets arrive. Then

    mpremote exec "import radio_probe; radio_probe.walk(sources)"

records the signal strength, and whatever `sources` lists, while someone sits still and
walks about when the display says so. It checks its own readings and stops early if they're
no good. `sources` is a list of (what, number, first, count):

    ("table", id, first entry, entries)    4 bytes each
    ("reg", 0, first register, registers)  2 bytes each
    ("shm", 0, first byte, words)          4 bytes each

Both only read, apart from choosing what to read. Nothing they do outlasts a restart, and
both restart the box when they finish. They leave survey.log, survey.map, walk.log and
walk.bin on the box.

survey.map is every table, 64 of 1024 words. walk.bin is a series of records: a byte for the
phase, counting from 0, a byte for which source (255 for signal strength), the time in ms
(4 bytes), then the readings. Signal strength is one signed byte of dBm.
"""
import gc
import struct
import time

PHASES = (("SIT", 20), ("Walk", 20), ("SIT", 20), ("Walk", 20))  # seconds; words must fit the display
WIDTHS = {"table": 4, "reg": 2, "shm": 4}
BLOCK = 64  # entries read at a time

EROM_POINTER = 0x180000FC
D11 = 0x812  # the 802.11 core's part number
# The PHY's (table address, data high, data low) registers, from Linux's brcmsmac driver.
# This chip's PHY says it is type 12, a later design with no public driver.
PORTS = (0x455, 0x457, 0x456)
SHM_BYTES = 0x2000

_hw = None  # kept, because the display goes blank if this is garbage collected


class Stop(Exception):
    pass


def cores(read):
    """[(part number, address)] from the list of parts that the chip keeps of itself."""
    at = read(EROM_POINTER, 4)
    found = []
    part = None
    for _ in range(256):
        word = read(at, 4)
        at += 4
        if word == 0xF or word == 0xFFFFFFFF:  # the end, or nobody answering
            break
        if word & 7 == 1:  # a part takes two words
            part = word >> 8 & 0xFFF
            at += 4
        elif word & 6 == 4:  # an address
            if part is not None and word & 0xC0 == 0:  # the first is where its registers are
                found.append((part, word & 0xFFFFF000))
                part = None
            if word & 8:  # 64-bit
                at += 4
            if word & 0x30 == 0x30:  # an odd size, given in another word or two
                size = read(at, 4)
                at += 8 if size & 8 else 4
    return found


def changes(looks):
    """Which entries of several looks at the same thing aren't always the same."""
    return [i for i in range(len(looks[0])) if any(look[i] != looks[0][i] for look in looks)]


def spread(values):
    mean = sum(values) / len(values)
    return mean, (sum((v - mean) ** 2 for v in values) / len(values)) ** 0.5


class Probe:
    def __init__(self, radio, strength, nudge, show, log):
        self.radio = radio
        self._strength = strength
        self.nudge = nudge  # sends the router a packet, which it answers at once
        self.show = show  # puts a word on the display
        self.log = log
        parts = cores(radio.read)
        self.d11 = dict(parts).get(D11)
        if self.d11 is None:
            raise Stop("the 802.11 core isn't listed: %s" % ["%x@%x" % c for c in parts])
        log("chip %08x, 802.11 core at %x, phy version %04x" % (
            radio.read(0x18000000, 4), self.d11, radio.read(self.d11 + 0x3E0, 2)))

    def strength(self):
        """In dBm, or None if the chip gave nonsense."""
        value = self._strength()
        return value if -110 < value < 0 else None

    def get(self, source):
        """The readings as bytes, or None if the chip's firmware kept getting in the way."""
        what, number, first, count = source
        out = bytearray(count * WIDTHS[what])
        for _ in range(5):
            if what == "table":
                ok = self.radio.table(self.d11, PORTS, number, first, out)
            elif what == "shm":
                ok = self.radio.shm(self.d11, first, out)
            else:
                ok = True
                for i in range(count):
                    value = self.radio.phy(self.d11, first + i)
                    if value is None:
                        ok = False
                        break
                    struct.pack_into("<H", out, 2 * i, value)
            if ok:
                return out
        return None

    def look(self, source, times):
        """The numbers from several looks, each just after a packet."""
        looks = []
        for _ in range(times):
            self.nudge()
            time.sleep_ms(5)
            got = self.get(source)
            if got:
                looks.append(struct.unpack("<%d%s" % (source[3], "H" if source[0] == "reg" else "I"), got))
        return looks

    def check_strength(self):
        values = []
        for _ in range(50):
            self.nudge()
            time.sleep_ms(20)
            values.append(self.strength())
        good = [v for v in values if v is not None]
        if len(good) < 45:
            raise Stop("signal strength can't be read: %d of 50 made sense" % len(good))
        moves = sum(a != b for a, b in zip(good, good[1:]))
        self.log("signal strength: mean %.1f, spread %.2f, changed %d times in 50 readings" % (spread(good) + (moves,)))

    def survey(self, tables_out):
        self.check_strength()
        self.log("registers that change:")
        for first in range(0, 0x1000, BLOCK):
            self.report("reg", 0, first, 12)
        self.log("shared memory that changes:")
        if not hasattr(self.radio, "shm"):
            self.log("skipped, because this firmware is too old to read it")
        for first in range(0, SHM_BYTES if hasattr(self.radio, "shm") else 0, 4 * BLOCK):
            self.report("shm", 0, first, 12)
        self.log("tables that change:")
        for number in range(64):
            for first in range(0, 1024, BLOCK):
                looks = self.report("table", number, first, 4)
                tables_out.write(struct.pack("<%dI" % BLOCK, *looks[0]) if looks else bytes(4 * BLOCK))
        self.log("RESULT: survey finished")

    def report(self, what, number, first, times):
        """Log the entries of one block that change, with their values."""
        looks = self.look((what, number, first, BLOCK), times)
        if len(looks) < 2:
            self.log("%s %d from %x: couldn't be read" % (what, number, first))
            return looks
        for i in changes(looks):
            at = first + i * (4 if what == "shm" else 1)
            self.log("%s %d %x: %s" % (what, number, at, " ".join("%x" % look[i] for look in looks)))
        return looks

    def walk(self, sources, out, phases):
        for source in sources:
            if not self.get(source):
                raise Stop("can't read %s" % (source,))
        self.check_strength()
        self.show("SET")
        time.sleep_ms(5000)
        began = time.ticks_ms()
        for phase, (word, seconds) in enumerate(phases):
            self.show(word)
            time.sleep_ms(5000)  # to read it and get going
            values = []
            counts = [0] * len(sources)
            start = time.ticks_ms()
            checked = False
            while True:
                gone = time.ticks_diff(time.ticks_ms(), start)
                if gone >= seconds * 1000:
                    break
                self.nudge()
                time.sleep_ms(5)
                now = time.ticks_diff(time.ticks_ms(), began)
                for i, source in enumerate(sources):
                    got = self.get(source)
                    if got:
                        counts[i] += 1
                        out.write(struct.pack("<BBI", phase, i, now))
                        out.write(got)
                value = self.strength()
                if value is not None:
                    values.append(value)
                    out.write(struct.pack("<BBIb", phase, 255, now, value))
                if gone > 1500 and not checked:
                    checked = True
                    if len(values) < 5 or 0 in counts:
                        raise Stop("too few readings: %d of strength, %s of the rest" % (len(values), counts))
                time.sleep_ms(40)
            out.flush()
            self.log("%s: strength %.1f dBm, spread %.2f, from %d readings; %s of the rest" % (
                (word,) + spread(values) + (len(values), counts)))
        self.log("RESULT: walk finished")


def _refreshing():
    """Whether the display is still being driven."""
    from ledbox import hw

    gc.collect()
    seen = set()
    for _ in range(5):
        seen.add(hw._state[2])
        time.sleep_us(700)
    return len(seen) > 1


def _run(name, data_name, work):
    global _hw
    import machine
    import network
    import radio
    import socket

    from ledbox import settings
    from ledbox.display import Display
    from ledbox.font import render
    from ledbox.hw import Hardware

    _hw = Hardware()
    _hw.brightness(0.3)
    display = Display(_hw, 12)

    def show(word):
        display.centre(render(word))

    with open(name, "w") as f, open(data_name, "wb") as out:
        def log(line):
            print(line)
            f.write(line + "\n")
            f.flush()  # so that a crash shows how far it got

        try:
            show("WIFI")
            wlan = network.WLAN(network.STA_IF)
            wlan.active(True)
            if not wlan.isconnected():
                wlan.connect(settings.WIFI_NAME, settings.WIFI_PASSWORD)
                for _ in range(60):
                    if wlan.isconnected():
                        break
                    time.sleep_ms(500)
                else:
                    raise Stop("can't join Wi-Fi")
            wlan.config(pm=network.WLAN.PM_NONE)  # keep the radio awake
            router = socket.getaddrinfo(wlan.ifconfig()[2], 9)[0][-1]
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

            def nudge():
                try:
                    sock.sendto(b"ledbox", router)
                except OSError:
                    pass  # it's busy; the next one will do

            show("WAIT")
            if not _refreshing():
                raise Stop("the display isn't running")
            work(Probe(radio, lambda: wlan.status("rssi"), nudge, show, log), out)
            show("END")
        except Exception as e:
            log("STOPPED: " + (str(e) if isinstance(e, Stop) else repr(e)))
            show("BAD")
    time.sleep(5)
    machine.reset()  # which restarts the Wi-Fi chip too


def survey():
    _run("survey.log", "survey.map", lambda probe, out: probe.survey(out))


def walk(sources=()):
    _run("walk.log", "walk.bin", lambda probe, out: probe.walk(sources, out, PHASES))
