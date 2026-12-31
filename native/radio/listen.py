"""Counts how often the box hears each of your own Wi-Fi devices, and how strongly.

    mpremote cp devices.csv :devices.csv + run native/radio/listen.py

devices.csv has a line for each device: name,hardware address,network address. Your own router is
added by itself, so without the file this still checks that listening works. Up to 12 in all.
It needs firmware whose Wi-Fi chip has the listening code added; it says so if not. That code notes
only the packets of the devices on the list, inside the chip: which device, how strong, how fast, what
kind and when. Nothing about anyone else is kept, and nobody's packets are passed on or stored.

It listens for two minutes, then for two more while asking each device to answer twice a second. It
needs nobody there. listen.log says how it went, and listen.csv has every note.
"""
import struct
import time

import radio_probe
from radio_probe import Stop

SHARED, MAGIC = 0x1000, 0x4C424F58
SENDERS, NOTES = 12, 64
LIST = SHARED + 16
FIRST_NOTE = LIST + 8 * SENDERS
SET_MONITOR = 108 << 1 | 1
SECONDS = 120


def routers(wlan, name, gateway):
    """The boxes that make up the home network, such as a router and an extender, strongest first."""
    found = sorted((-seen[3], bytes(seen[1]), seen[2]) for seen in wlan.scan() if seen[0] == name.encode())
    return [("Router %02x%02x on channel %d" % (mac[4], mac[5], channel), mac, "" if i else gateway) for i, (_, mac, channel) in enumerate(found[:3])]


def read_devices(path="devices.csv"):
    devices = []
    try:
        f = open(path)
    except OSError:
        return devices
    with f:
        for line in f:
            parts = [p.strip() for p in line.split(",")]
            if len(parts) < 2 or parts[1].count(":") + parts[1].count("-") != 5:
                continue  # a heading, or a device whose address isn't known
            mac = bytes(int(p, 16) for p in parts[1].replace("-", ":").split(":"))
            devices.append((parts[0], mac, parts[2] if len(parts) > 2 else ""))
    return devices


def echo(number):
    """A ping."""
    body = struct.pack(">HHHH", 0x0800, 0, 0x4C42, number & 0xFFFF) + b"ledbox.."
    total = sum(struct.unpack(">%dH" % (len(body) // 2), body))
    total = (total & 0xFFFF) + (total >> 16)
    total = ~((total & 0xFFFF) + (total >> 16)) & 0xFFFF
    return body[:2] + struct.pack(">H", total) + body[4:]


class Listener:
    def __init__(self, radio, wlan, devices):
        self.radio, self.wlan = radio, wlan
        magic, _, noted, _ = self.counts()
        if magic != MAGIC:
            raise Stop("this firmware's Wi-Fi chip has no listening code (%08x)" % magic)
        self.seen = noted
        listed = b"".join(mac + b"\0\0" for _, mac, _ in devices)
        self.senders(0)
        radio.write(LIST, listed)
        self.senders(len(devices))

    def senders(self, count):
        self.radio.write(SHARED + 12, struct.pack("<I", count))

    def counts(self):
        out = bytearray(16)
        self.radio.copy(SHARED, out)
        return struct.unpack("<4I", out)

    def on(self, value):
        self.wlan.ioctl(SET_MONITOR, bytearray(struct.pack("<I", value)))

    def notes(self):
        """What's new: a list of (device, signal, rate, kind, time), and how many were missed."""
        _, _, noted, _ = self.counts()
        new = noted - self.seen & 0xFFFFFFFF
        missed = max(0, new - NOTES)
        found = []
        at = noted - (new - missed)
        while at < noted:
            count = min(noted - at, NOTES - at % NOTES)
            out = bytearray(8 * count)
            self.radio.copy(FIRST_NOTE + 8 * (at % NOTES), out)
            found += [struct.unpack_from("<BbBBI", out, 8 * i) for i in range(count)]
            at += count
        self.seen = noted
        return found, missed


def phase(probe, listener, devices, name, out, ask=None):
    signals = [[] for _ in devices]
    data = [0] * len(devices)  # the box we're joined to sends us the answers to our pings
    gaps, last = [0] * len(devices), [None] * len(devices)
    missed = 0
    heard = listener.counts()[1]
    start = time.ticks_ms()
    turn = 0
    while time.ticks_diff(time.ticks_ms(), start) < SECONDS * 1000:
        probe.feed()
        if ask and time.ticks_diff(time.ticks_ms(), start) >= turn * 500:
            for _, _, ip in devices:
                if ip:
                    ask(ip, turn)
            turn += 1
        new, lost = listener.notes()
        missed += lost
        for who, signal, rate, kind, at in new:
            if who >= len(devices):
                raise Stop("a note makes no sense: device %d" % who)
            signals[who].append(signal)
            data[who] += kind & 0x0C == 8
            if last[who] is not None:
                gaps[who] = max(gaps[who], at - last[who] & 0xFFFFFFFF)
            last[who] = at
            out.write(b"%s,%s,%d,%d,%d,%d\n" % (name, devices[who][0], at, signal, rate, kind))
        time.sleep_ms(20)
    heard = listener.counts()[1] - heard & 0xFFFFFFFF
    probe.log("%s: %d packets of any kind, %d missed" % (name, heard, missed))
    for (label, _, _), got, gap, carried in zip(devices, signals, gaps, data):
        if got:
            mean, spread = radio_probe.spread(got)
            probe.log("  %s: %d packets (%d data), %.1f a second, longest gap %.1f s, %.1f dBm, spread %.1f" % (
                label, len(got), carried, len(got) / SECONDS, gap / 1e6, mean, spread))
        else:
            probe.log("  %s: not heard" % label)
    return sum(len(got) >= SECONDS for got in signals)


def work(probe, out):
    import network
    import socket

    from ledbox import settings

    wlan = network.WLAN(network.STA_IF)
    devices = routers(wlan, settings.WIFI_NAME, wlan.ifconfig()[2])
    probe.feed()
    if not devices:
        raise Stop("the box can't find its own router")
    known = [mac for _, mac, _ in devices]
    devices = (devices + [d for d in read_devices() if d[1] not in known])[:SENDERS]
    probe.log("listening for: " + ", ".join(name for name, _, _ in devices))
    listener = Listener(probe.radio, wlan, devices)
    probe.show("HEAR")
    before = listener.counts()[1]
    listener.on(1)
    try:
        for _ in range(20):
            probe.nudge()
            time.sleep_ms(50)
        if listener.counts()[1] == before:
            raise Stop("the chip didn't start listening")
        try:
            raw = socket.socket(socket.AF_INET, 3, 1)
        except OSError as e:
            raise Stop("can't send pings: %r" % e)
        failed = [0]

        def ask(ip, turn):
            try:
                raw.sendto(echo(turn), (ip, 0))
            except OSError:
                failed[0] += 1  # it's busy, or the device is away

        phase(probe, listener, devices, "just listening", out)
        if not wlan.isconnected():
            raise Stop("listening cut the box off from Wi-Fi")
        often = phase(probe, listener, devices, "asking", out, ask)
        probe.log("%d pings couldn't be sent" % failed[0])
        joined = wlan.isconnected()
    finally:
        listener.on(0)
        listener.senders(0)
    time.sleep_ms(200)
    after = listener.counts()[1]
    time.sleep_ms(1000)
    probe.log("still on Wi-Fi while listening: %s. Stopped listening: %s" % (joined, listener.counts()[1] == after))
    probe.check_strength()
    probe.log("RESULT: %d of %d devices heard at least once a second when asked" % (often, len(devices)))


if __name__ == "__main__":
    radio_probe._run("listen.log", "listen.csv", work)
