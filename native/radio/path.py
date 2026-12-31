"""Does someone walking through one signal's path change it? For the box and a Wi-Fi box (a router or an
extender) at opposite ends of a room.

Someone sits still when the display says SIT and walks when it says Walk, once each in ROUNDS rounds. About 5
minutes. Every other round starts with walking, so that something changing steadily can't pass for a person.
Two parts in a row can be the same: carry on until the word changes.
It needs listen.py beside it, firmware with the listening code in its Wi-Fi chip, and path.box: a file with
the hardware address of the Wi-Fi box to use. It uses no other, because the path would be a different one.

From a computer:

    mpremote cp listen.py path.py : + exec "import path; path.run()"

After a YES, path.run(control=True) is the same test with someone sitting still all the way through, whatever
the display says. It should end in NO. If it doesn't, something other than walking is behind the YES.

Away from a computer, copy path_boot.py to the box as boot.py as well. The test then starts by itself the next
time the box gets power, and the box goes back to normal afterwards. If the power goes off part way it
starts again, up to three times.

It uses beacons, which a Wi-Fi box sends about ten times a second at one fixed strength. In each WINDOW
seconds it works out how much their strength moved about. It counts as noticing someone only if both hold:

- walking moved it more than sitting still did in at least NEEDED of the ROUNDS rounds, and
- a walking window beats a still one at least CLEAR of the time (0.5 would be a coin toss).

At the end the display says YES, NO or BAD. path.log says how it went, and path.csv has every reading:
part, time in ms, strength, kind of packet. For up to SHARE seconds, or until both have been fetched, other
devices on the home network can read them at http://<the box's address>/path.log and /path.csv.
"""
import gc
import os
import time
from array import array

import radio_probe
from radio_probe import Stop

ROUNDS, NEEDED, CLEAR = 6, 5, 0.8
READY, SECONDS = 60, 20
SHARE = 600
SETTLE, WINDOW = 3000, 2000  # ms: ignore the start of each part, while someone gets up or sits down
BEACON = 0x80


class Movement:
    """The spread of the strength in each window of one part.

    It keeps totals, not readings: thousands of small objects would leave no gap in the memory big enough
    for anything else.
    """

    def __init__(self, seconds):
        size = max(0, 1000 * seconds - SETTLE) // WINDOW + 2
        self.count, self.total, self.squares = (array("i", [0] * size) for _ in range(3))

    def add(self, at, strength):
        """A beacon, `at` ms since the part began."""
        i = (at - SETTLE) // WINDOW
        if 0 <= i < len(self.count):
            self.count[i] += 1
            self.total[i] += strength
            self.squares[i] += strength * strength

    def spreads(self):
        return [max(0, q / n - (t / n) ** 2) ** 0.5
                for n, t, q in zip(self.count, self.total, self.squares) if n >= 10]


def walks(number):
    """Whether part `number` is a walking one: still, walking, walking, still, and round again."""
    return (number ^ number >> 1) & 1


def verdict(parts):
    """(rounds won by walking, how often a walking window beats a still one, noticed?), from each part's spreads"""
    still = [p for i, p in enumerate(parts) if not walks(i)]  # one of each in every round, so they pair up
    walking = [p for i, p in enumerate(parts) if walks(i)]
    if not all(still) or not all(walking):
        raise Stop("too few beacons to tell")
    won = sum(sum(w) / len(w) > sum(s) / len(s) for s, w in zip(still, walking))
    pairs = [(w > s) + (w == s) / 2 for part in walking for w in part for other in still for s in other]
    clear = sum(pairs) / len(pairs)
    return won, clear, won >= NEEDED and clear >= CLEAR


def join(name=None):
    """Join the Wi-Fi box in path.box, and no other. What listen.py needs to know about it."""
    import machine
    import network

    from ledbox import settings

    dog = machine.WDT(timeout=8000)  # radio_probe carries this on. A freeze counts as a start.
    with open("path.box") as f:
        mac = bytes(int(p, 16) for p in f.read().strip().split(":"))
    network.hostname(name or settings.HOSTNAME)  # so that ledbox.local still finds it
    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    for _ in range(5):
        dog.feed()
        channels = [seen[2] for seen in wlan.scan() if bytes(seen[1]) == mac]
        if channels:
            break
        dog.feed()
        time.sleep(1)
    else:
        raise Stop("can't find the Wi-Fi box in path.box")
    for _ in range(4):  # the first try sometimes fails
        dog.feed()
        wlan.disconnect()
        time.sleep(1)
        wlan.connect(settings.WIFI_NAME, settings.WIFI_PASSWORD, bssid=mac)
        if wait(wlan, dog):
            return "Box %02x%02x on channel %d" % (mac[4], mac[5], channels[0]), mac, ""
    raise Stop("can't join the Wi-Fi box in path.box: status %d" % wlan.status())


def wait(wlan, dog):
    for _ in range(60):
        dog.feed()
        if wlan.isconnected():
            return True
        if wlan.status() < 0:
            return False  # it has given up
        time.sleep_ms(500)
    return False


def join_any():
    """Only to say what went wrong: the test isn't run this way."""
    import machine
    import network

    from ledbox import settings

    dog = machine.WDT(timeout=8000)
    wlan = network.WLAN(network.STA_IF)
    if not wlan.isconnected():
        wlan.connect(settings.WIFI_NAME, settings.WIFI_PASSWORD)
    if not wait(wlan, dog):
        raise Stop("can't join Wi-Fi at all")


def work(probe, out, box):
    import network

    import listen

    wlan = network.WLAN(network.STA_IF)
    probe.log("joined %s by its address. Signal strength: %s" % (box[0], probe.strength()))
    listener = listen.Listener(probe.radio, wlan, [box])
    parts = []
    listener.on(1)
    try:
        for number in range(-1, 2 * ROUNDS):
            walking = number >= 0 and walks(number)
            probe.show("SET" if number < 0 else "Walk" if walking else "SIT")
            seconds = READY if number < 0 else SECONDS
            moved, beacons, level, others = Movement(seconds), 0, 0, 0
            gc.collect()
            free = gc.mem_free()
            start = time.ticks_ms()
            first = None
            length = 1000 * seconds
            while time.ticks_diff(time.ticks_ms(), start) < length:
                probe.feed()
                new, _ = listener.notes()
                for _, strength, _, kind, at in new:
                    if first is None:
                        first = at
                    at = (at - first & 0xFFFFFFFF) // 1000
                    if number >= 0:
                        out.write(b"%d,%d,%d,%d\n" % (number, at, strength, kind))
                    if kind == BEACON:
                        moved.add(at, strength)
                        beacons += 1
                        level += strength
                    else:
                        others += 1
                time.sleep_ms(20)
            if beacons < 5 * seconds:
                raise Stop("only %d beacons in %d seconds" % (beacons, seconds))
            if number >= 0:
                spreads = moved.spreads()
                parts.append(spreads)
                probe.log("round %d %s: %d beacons, %.1f dBm, moving about by %.2f; %d other packets; %d bytes free" % (
                    number // 2 + 1, "walking" if walking else "still", beacons, level / beacons,
                    sum(spreads) / max(1, len(spreads)), others, free))
    finally:
        listener.on(0)
        listener.senders(0)
    probe.log("still on Wi-Fi: %s. Signal strength: %s" % (wlan.isconnected(), probe.strength()))
    won, clear, noticed = verdict(parts)
    probe.log("walking moved the signal more in %d of %d rounds (needs %d); a walking window beat a still one %.0f%% of the time (needs %.0f%%)" % (
        won, ROUNDS, NEEDED, 100 * clear, 100 * CLEAR))
    probe.log("RESULT: " + ("it noticed someone walking" if noticed else "it didn't notice someone walking"))
    return noticed


def share(probe):
    """Let the results be read over Wi-Fi."""
    import socket

    gc.collect()
    part = bytearray(1024)
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("0.0.0.0", 80))
    server.listen(1)
    server.settimeout(1)
    wanted = {"path.log", "path.csv"}
    start = time.ticks_ms()
    while wanted and time.ticks_diff(time.ticks_ms(), start) < 1000 * SHARE:
        probe.feed()
        try:
            client = server.accept()[0]
        except OSError:
            continue  # nobody yet
        try:
            client.settimeout(3)
            name = client.recv(300).split(b" ")[1].decode().lstrip("/")
            if name not in ("path.log", "path.csv"):
                client.write(b"HTTP/1.0 404 Not Found\r\n\r\n")
                continue
            client.write(b"HTTP/1.0 200 OK\r\nContent-Type: text/plain\r\n\r\n")
            with open(name, "rb") as f:
                while True:
                    n = f.readinto(part)
                    if not n:
                        break
                    client.write(memoryview(part)[:n])
                    probe.feed()
            wanted.discard(name)
        except (OSError, IndexError, UnicodeError):
            pass  # they can ask again
        finally:
            client.close()


def say(word):
    """Show a word before radio_probe takes the display over. Without this, a few LEDs just stay lit."""
    from ledbox.display import Display
    from ledbox.font import render
    from ledbox.hw import Hardware

    hw = Hardware()
    hw.brightness(0.3)
    Display(hw, 12).centre(render(word))
    return hw


def finished():
    """Go back to normal from the next start on."""
    for name in ("boot.py", "path.starts"):
        try:
            os.remove(name)
        except OSError:
            pass


def run(control=False):
    try:
        hw = say("JOIN")
        try:
            box = join()
        except Exception as e:
            box = e  # said once the display and the log are ready
            join_any()
        hw._timer.deinit()  # or two would drive the display at once

        def job(probe, out):
            word = "BAD"
            if control:
                probe.log("CONTROL: someone sits still all the way through, so this should end in NO")
            try:
                if isinstance(box, Exception):
                    raise box
                word = "YES" if work(probe, out, box) else "NO"
            except Exception as e:
                probe.log("STOPPED: " + (str(e) if isinstance(e, Stop) else repr(e)))
            finished()
            out.flush()
            probe.show(word)
            share(probe)

        radio_probe._run("path.log", "path.csv", job)
    except Exception as e:
        with open("path.log", "w") as f:
            f.write("STOPPED: %r\n" % e)
        finished()
        import machine

        machine.reset()
