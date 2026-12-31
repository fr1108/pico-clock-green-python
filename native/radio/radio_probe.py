"""Finds out whether the Wi-Fi chip will show how a room changes the signal.

    mpremote exec "import radio_probe; radio_probe.run()"

To decode a packet, a Wi-Fi radio first measures how the room has bent the signal at each
of about 52 frequencies: the channel estimate. People change it when they move. This chip's
firmware doesn't pass it on, and nobody seems to have published where it is kept. So this
looks through the radio's internal tables for one that changes with every packet, then
records it, with the ordinary signal strength, while someone stands still and then walks.

It changes nothing that outlasts a restart, and restarts the box when it finishes. The
findings go in radio.log and the recording in radio.bin, on the box.

radio.bin is a series of records: a byte for the phase (0 still, 1 walking), a byte for the
table (255 for signal strength), the time in ms (4 bytes), then 256 bytes of table, or one
signed byte of dBm.
"""
import struct
import time

LOG, DATA = "radio.log", "radio.bin"
PHASES = (("STILL", 20), ("WALK", 20), ("STILL", 20), ("WALK", 20))  # seconds
TABLES = 64
ENTRIES = 64  # one for each frequency in a 20 MHz channel
LOOKS = 6
WATCH = 2  # how many tables to record
GET_PHYREG, GET_RSSI = 94, 127  # commands to the chip's firmware

EROM_POINTER = 0x180000FC
D11 = 0x812  # the 802.11 core's part number
# The PHY's (table address, data high, data low) registers, from Linux's brcmsmac driver
LCN = (0x455, 0x457, 0x456)
N = (0x72, 0x74, 0x73)
# By the type the chip reports. 10 and 12 are later LCN designs with no public driver, so
# using LCN's registers for those is a guess, which `check_ports` tests.
PORTS = {4: N, 8: LCN, 10: LCN, 12: LCN}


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


def words(table):
    return struct.unpack("<%dI" % (len(table) // 4), table)


def compare(looks):
    """(how many entries kept changing, the longest run that never did) over several looks
    at a table. A channel estimate has about 52 that change and a gap of about 11 that don't."""
    looks = [words(t) for t in looks]
    live = [sum(a[i] != b[i] for a, b in zip(looks, looks[1:])) * 2 >= len(looks) for i in range(len(looks[0]))]
    gap = run = 0
    for on in live + live:  # it wraps round
        run = 0 if on else run + 1
        gap = max(gap, run)
    return sum(live), min(gap, len(live))


def likeness(live, gap):
    """How much that looks like a channel estimate; lower is closer."""
    return abs(live - 52) + abs(gap - 11)


class Probe:
    def __init__(self, radio, wlan, nudge, show, log):
        self.radio = radio
        self.wlan = wlan
        self.nudge = nudge  # sends the router a packet, which it answers at once
        self.show = show  # puts a word on the display
        self.log = log
        self.missed = 0

    def ask(self, command, value=0):
        """Ask the chip's firmware for a number."""
        buf = bytearray(struct.pack("<ii", value, 0))
        self.wlan.ioctl(command, buf)
        return struct.unpack("<i", buf)[0]

    def table(self, number):
        """The table, or None if the chip's firmware kept getting in the way."""
        out = bytearray(4 * ENTRIES)
        for _ in range(5):
            if self.radio.table(self.d11, self.ports, number, 0, out):
                return out
            self.missed += 1
        return None

    def identify(self):
        parts = cores(self.radio.read)
        self.log("chip %08x, cores %s" % (self.radio.read(0x18000000, 4), ["%x@%x" % c for c in parts]))
        self.d11 = dict(parts).get(D11)
        if self.d11 is None:
            self.log("RESULT: the 802.11 core isn't listed, so its registers can't be read")
            return False
        version = self.radio.read(self.d11 + 0x3E0, 2)
        kind = version >> 8 & 15
        self.ports = PORTS.get(kind)
        self.log("phy version %04x: type %d, revision %d" % (version, kind, version & 15))
        for reg in (0, 1, 2, 5):
            value = self.radio.phy(self.d11, reg)
            self.log("phy register %d: %s directly, %x from the firmware" % (
                reg, "interrupted" if value is None else "%x" % value, self.ask(GET_PHYREG, reg) & 0xFFFFFFFF))
        return True

    def registers(self):
        """Log every PHY register, to work from if the tables aren't where they're expected."""
        for start in range(0, 0x1000, 16):
            row = [self.radio.phy(self.d11, start + i) for i in range(16)]
            if any(v not in (0, 0xFFFF, None) for v in row):
                self.log("reg %03x: %s" % (start, " ".join("----" if v is None else "%04x" % v for v in row)))

    def check_ports(self):
        """Whether the tables can be read: their contents vary, and most stay put."""
        steady = varied = 0
        for number in range(TABLES):
            a, b = self.table(number), self.table(number)
            if a and b:
                steady += a == b
                varied += len(set(words(a))) > 4
        self.log("tables: %d steady, %d with varied contents, %d interrupted reads" % (steady, varied, self.missed))
        return steady >= 8 and varied >= 4

    def search(self):
        """The tables that change with the packets, likeliest first."""
        found = []
        for number in range(TABLES):
            looks = []
            for _ in range(LOOKS):
                self.nudge()
                time.sleep_ms(8)
                t = self.table(number)
                if t:
                    looks.append(t)
            if len(looks) < 3:
                self.log("table %d: couldn't be read" % number)
                continue
            live, gap = compare(looks)
            if live:
                self.log("table %d: %d entries change, longest gap %d" % (number, live, gap))
                self.log("  " + " ".join("%x" % w for w in words(looks[-1])))
                if live >= 16:
                    found.append((likeness(live, gap), number))
        return [number for _, number in sorted(found)]

    def record(self, numbers, out, phases=PHASES):
        """Returns the signal strengths of the (still, walking) phases."""
        strengths = ([], [])
        began = time.ticks_ms()
        for word, seconds in phases:
            walking = word == "WALK"
            self.show(word)
            time.sleep_ms(3000 if seconds > 3 else 0)  # to read it and get going
            start = time.ticks_ms()
            while time.ticks_diff(time.ticks_ms(), start) < seconds * 1000:
                self.nudge()
                time.sleep_ms(8)
                now = time.ticks_diff(time.ticks_ms(), began)
                for number in numbers:
                    t = self.table(number)
                    if t:
                        out.write(struct.pack("<BBI", walking, number, now))
                        out.write(t)
                rssi = self.ask(GET_RSSI)
                if -120 < rssi < 0:
                    strengths[walking].append(rssi)
                    out.write(struct.pack("<BBIb", walking, 255, now, rssi))
                time.sleep_ms(80)
        return strengths

    def run(self, out, phases=PHASES):
        if not self.identify():
            return
        numbers = []
        if self.ports is None:
            self.log("no known table registers for this type of PHY")
        elif self.check_ports():
            numbers = self.search()[:WATCH]
        if not numbers:
            self.registers()
        strengths = self.record(numbers, out, phases)
        for name, s in zip(("still", "walking"), strengths):
            if s:
                mean = sum(s) / len(s)
                spread = (sum((v - mean) ** 2 for v in s) / len(s)) ** 0.5
                self.log("signal strength %s: %.1f dBm, spread %.2f, %d readings" % (name, mean, spread, len(s)))
        if numbers:
            self.log("RESULT: tables %s change with the packets. radio.bin will show if they follow people" % numbers)
        else:
            self.log("RESULT: no channel estimate found this way. Signal strength was recorded")


def _screen():
    from ledbox.display import Display
    from ledbox.font import render
    from ledbox.hw import Hardware

    hw = Hardware()
    hw.brightness(0.3)
    display = Display(hw, 12)
    return lambda word: display.draw(display.centre(render(word)))


def run():
    import machine
    import network
    import radio
    import socket

    from ledbox import settings

    show = _screen()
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
            raise OSError("can't join Wi-Fi")
    wlan.config(pm=network.WLAN.PM_NONE)  # keep the radio awake
    router = socket.getaddrinfo(wlan.ifconfig()[2], 9)[0][-1]
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    def nudge():
        try:
            sock.sendto(b"ledbox", router)
        except OSError:
            pass  # it's busy; the next one will do

    with open(LOG, "w") as f, open(DATA, "wb") as out:
        def log(line):
            print(line)
            f.write(line + "\n")
            f.flush()  # so that a crash shows how far it got

        try:
            show("TEST")
            Probe(radio, wlan, nudge, show, log).run(out)
        except Exception as e:
            log("FAILED: " + repr(e))
    show("DONE")
    time.sleep(3)
    machine.reset()  # which restarts the Wi-Fi chip too
