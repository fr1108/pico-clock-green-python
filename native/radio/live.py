"""Ripples across the display a few seconds after someone crosses the line between the box and a Wi-Fi box, and
lets a page on the home network see the readings as they come. It needs what path.py needs, and path.py itself.

    mpremote cp live.py : + exec "import live; live.run()"

It shows the time in between. It stops after `minutes`, or when any button is pressed, and the box goes back to
normal. http://<the box's address>/readings has the last few seconds of beacons, for where-am-i.html:

    {"lines": [{"id": "main", "readings": [[ms, dBm], ...]}, ...], "chance": 0.83, "crossings": 4}

/stream first says which lines it's for, as #main,spk. Then it sends every reading as it comes, as m1234,-57: which
kind it is, ms, dBm. b is a beacon, s the speaker, and m the Wi-Fi box's acknowledgement of a small packet that
this sends to nobody `rate` times a second, because ten beacons a second are too few to react quickly.

If devices.csv is there too (see listen.py), its first device makes a second line, "spk". A speaker sends no
beacons, so the box pings it a few times a second and measures its answers' acknowledgements. Only the first
line sets off the ripple. The page can also send /here?x=1.2&y=3.4 to note where someone says they are.

It can say that someone is moving near a line. It can't say who, or where along it. live.log has each
crossing it noticed, and live.csv the state every two seconds: s, then the spread, quiet spread, chance and
strength of each line.

    live.rates()

finds how many readings a second it can manage. It takes a minute and needs nobody. rates.log has the result.

    live.lights()

checks whether the display's own lights can set it off. It takes 20 minutes and needs nobody. It shows five
pictures in a random order, many times over, and compares how much the signal moved about. lights.log has the
result: CLEAR (any effect is less than half of what walking does), UNSURE or LIGHTS MATTER.
"""
import gc
import random
import time
from array import array

import listen
import path
import radio_probe
from radio_probe import Stop

WINDOW, NEED = 4000, 20  # ms, and the fewest beacons in that time
QUIET = 1.7  # the spread in a quiet room, until it has learnt better
SPEAKER_QUIET, SPEAKER_NEED = 2.3, 12
BLOCK_ACK, SPEED = 0x94, 48  # what a speaker answers each ping with, always at 24 Mbit/s
ASK = 100  # ms between pings
AGAIN = "live.again"  # there while a session is running
ASK_PORT = 8138
MARKS = 0x400D800C  # a watchdog scratch register, which keeps its value until the power goes
SEND = 20  # ms between parts of the stream
WATCHERS = 1
MIDDLE, SOFT = 1.3, 0.15  # how many times the quiet spread is an even chance, and how sharply that changes
ON, OFF = 0.9, 0.4  # a crossing starts above one chance and is over below the other
KEEP = 64  # readings
RIPPLE = 2200  # ms
BLOCKS, HOLD, SKIP = 24, 10000, 2000
ENOUGH = 0.4  # dB: about half of what walking did


class Path:
    """The chance that someone's moving near a line, from its readings. where-am-i.html does the same sums."""

    def __init__(self, name="main", quiet=QUIET, need=NEED):
        self.name, self.usual, self.need = name, quiet, need
        self.times, self.levels = array("i", [0] * KEEP), array("b", [0] * KEEP)
        self.n = 0  # beacons so far
        self.fresh = 0  # beacons since the last gap
        self.now = None  # ms, at the last reading
        self.past = array("f", [0] * 180)
        self.seconds = 0
        self.next = 0
        self.quiet, self.chance, self.spread, self.mean = quiet, 0, None, 0

    def add(self, now, level):
        if self.now is not None and now - self.now > 3000:
            self.fresh = 0
        self.now = now
        self.times[self.n % KEEP], self.levels[self.n % KEEP] = self.now, level
        self.n += 1
        self.fresh += 1
        count = total = squares = 0
        first = self.now
        for i in range(self.n - 1, self.n - 1 - min(self.fresh, KEEP), -1):
            if self.times[i % KEEP] <= self.now - WINDOW:
                break
            first, v = self.times[i % KEEP], self.levels[i % KEEP]
            count += 1
            total += v
            squares += v * v
        if count < self.need or self.now - first < WINDOW * 85 // 100:
            self.spread = None
            return
        self.mean = total / count
        self.spread = max(0, squares * count - total * total) ** 0.5 / count
        if self.now >= self.next:
            self.next = self.now + 1000
            self.past[self.seconds % 180] = self.spread
            self.seconds += 1
            n = min(self.seconds, 180)
            self.quiet = min(1.4 * self.usual, max(0.7 * self.usual, (self.usual * 20 + sorted(self.past[:n])[n >> 2] * n) / (20 + n)))
        x = (self.spread / self.quiet - MIDDLE) / SOFT
        self.chance += ((1 if x > 20 else 0 if x < -20 else 1 / (1 + 2.71828 ** -x)) - self.chance) * 0.12

    def recent(self):
        found = range(max(0, self.n - 40), self.n)
        return '{"id":"%s","readings":[%s]}' % (self.name, ",".join("[%d,%d]" % (self.times[i % KEEP], self.levels[i % KEEP]) for i in found))


class Since:
    """Turns the chip's own microseconds, which start again from 0 every 71 minutes, into ms since the first."""

    def __init__(self):
        self.at, self.ms, self.left = None, 0, 0

    def __call__(self, at):
        if self.at is not None:
            step = (at - self.at & 0xFFFFFFFF) + self.left
            self.ms += step // 1000
            self.left = step % 1000
        self.at = at
        return self.ms


_FROM_MIDDLE = bytes(int(8 * ((x - 10.5) ** 2 + (2.2 * (y - 3)) ** 2) ** 0.5) for y in range(7) for x in range(22))


def ripple(under, t):
    """The frame `under` with two rings spreading over it, `t` ms in."""
    out = bytearray(under)
    for start in (0, 500):
        edge = (t - start) * 8 * 18 // (RIPPLE - 700)
        if edge < 0:
            continue
        for i, d in enumerate(_FROM_MIDDLE):
            behind = edge - d
            if 0 <= behind < 32:
                out[i] = max(out[i], 7 - behind // 5)
    return out


def _go(log, data, job):
    """Join the Wi-Fi box in path.box, then run job(probe, out, box). Restarts the box at the end."""
    try:
        hw = path.say("JOIN")
        box = path.join()
        hw._timer.deinit()  # or two would drive the display at once
    except Exception as e:
        import machine

        with open(log, "w") as f:
            f.write("STOPPED: %r\n" % e)
        machine.reset()
        return
    radio_probe._run(log, data, lambda probe, out: job(probe, out, box))


def _listen(probe, *devices):
    import network

    return listen.Listener(probe.radio, network.WLAN(network.STA_IF), devices)


class Relay:
    """Sends the readings to whoever asked in the last few seconds, as UDP packets, and never waits.

    A packet is number|lines|the last packet's readings|new readings, so losing one now and then loses nothing.
    """

    def __init__(self, lines):
        import socket

        self.names = ",".join(line.name for line in lines)
        self.sock = sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind(socket.getaddrinfo("0.0.0.0", ASK_PORT)[0][-1])
        sock.settimeout(0)
        self.to = {}  # address: when it last asked
        self.number, self.before = 0, ""
        self.failed = 0

    def send(self, new, now):
        try:
            asked, who = self.sock.recvfrom(32)
            if asked == b"ledbox?" and (who in self.to or len(self.to) < 3):
                self.to[who] = now
        except OSError:
            pass  # nobody's asking
        self.number += 1
        data = "%d|%s|%s|%s" % (self.number, self.names, self.before, new)
        self.before = new
        for who in list(self.to):
            if time.ticks_diff(now, self.to[who]) > 5000:
                del self.to[who]
                continue
            try:
                self.sock.sendto(data, who)
            except OSError:
                self.failed += 1

    def close(self):
        self.sock.close()


class Marks:
    """Notes what it's doing where a restart by the watchdog doesn't wipe it, to find out what it was stuck in."""

    STEPS = ("starting", "listening", "sending", "drawing", "answering", "writing", "pinging", "finished")

    def __init__(self):
        import machine

        try:
            self.mem = machine.mem32
            self.mem[MARKS]
        except (AttributeError, KeyError, IndexError):
            self.mem = {}  # not on the clock
        self.last = self.mem.get(MARKS, 0) if isinstance(self.mem, dict) else self.mem[MARKS]
        self.why = machine.reset_cause() if hasattr(machine, "reset_cause") else 0

    def __call__(self, step, elapsed):
        self.mem[MARKS] = 0x5A000000 | step << 20 | (elapsed // 1000 & 0xFFFFF)

    def before(self):
        if self.last >> 24 & 0xFF != 0x5A:
            return "Reset cause %d. No notes from before." % self.why
        return "Reset cause %d. Before that it was %s, %d s in." % (self.why, self.STEPS[self.last >> 20 & 7], self.last & 0xFFFFF)


def again():
    """For boot.py: carry on with a session that a freeze cut short, up to 3 times."""
    import machine
    import os

    try:
        with open(AGAIN) as f:
            left, lights, rate, tries = (int(v) for v in f.read().split())
    except (OSError, ValueError):
        return
    os.remove(AGAIN)
    if machine.reset_cause() != machine.WDT_RESET or tries >= 3 or left < 1:
        return
    run(left, bool(lights), rate, tries + 1)


def _keep(left, lights, rate, tries):
    with open(AGAIN, "w") as f:
        f.write("%d %d %d %d" % (left, lights, rate, tries))


class Page:
    """Answers where-am-i.html, and keeps a stream of readings going to it, on up to WATCHERS screens at once."""

    def __init__(self, lines):
        import socket

        self.names = "#%s\n" % ",".join(line.name for line in lines)
        self.server = server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("0.0.0.0", 80))
        server.listen(2)
        server.settimeout(0)
        self.watching = []
        self.asking = []  # [socket, what it has asked so far, since when]
        self.parts, self.sent = [], time.ticks_ms()
        self.relay = Relay(lines)

    def send(self):
        """Pass on what's new, every SEND ms. If the page has stopped reading, let it go: it'll ask again."""
        now = time.ticks_ms()
        if not self.parts or time.ticks_diff(now, self.sent) < SEND:
            return
        self.sent = now
        data = "".join(self.parts).encode()
        self.parts.clear()
        self.relay.send(data.decode(), now)
        for client in self.watching[:]:
            try:
                if client.write(data) == len(data):
                    continue
            except OSError:
                pass
            self.watching.remove(client)
            client.close()

    def answer(self, lines, crossings):
        """Answer whoever has finished asking. Returns where the page says someone is, if it does.

        It never waits: over Wi-Fi the rest of a request can take a good part of a second. It reads all of it,
        because closing with any left unread would reset the connection, and lose the answer.
        """
        now = time.ticks_ms()
        try:
            client = self.server.accept()[0]
            client.settimeout(0)
            self.asking.append([client, b"", now])
        except OSError:
            pass  # nobody new
        for one in self.asking[:]:
            client, asked, since = one
            try:
                got = client.recv(500)
                one[1] = asked = asked + got
                if got and b"\r\n\r\n" not in asked and len(asked) < 4000:
                    continue
            except OSError:
                if time.ticks_diff(now, since) < 5000:
                    continue
                asked = b""  # it never asked
            self.asking.remove(one)
            spot = self._reply(client, asked, lines, crossings)
            if spot:
                return spot

    def _reply(self, client, asked, lines, crossings):
        try:
            client.settimeout(0.25)
            asked = asked.split(b" ")[1]
            spot, text = None, ""
            if asked.startswith(b"/here?x="):
                spot = [float(v) for v in asked[8:].split(b"&y=")]
            elif asked == b"/readings":
                text = '{"lines":[%s],"chance":%.2f,"crossings":%d}' % (",".join(line.recent() for line in lines), lines[0].chance, crossings)
            elif asked != b"/stream":
                client.write(b"HTTP/1.0 404 Not Found\r\n\r\n")
                return
            client.write(b"HTTP/1.0 200 OK\r\nContent-Type: text/plain\r\nCache-Control: no-store\r\nAccess-Control-Allow-Origin: *\r\n\r\n")
            if asked == b"/stream":
                # TCP_NODELAY stays off. With it, a pause in the Wi-Fi leaves dozens of small parts waiting, and once
                # they fill the memory for them, write() waits up to 10 seconds, whatever the timeout.
                client.write(self.names.encode())
                client.settimeout(0)
                if len(self.watching) == WATCHERS:
                    self.watching.pop(0).close()
                self.watching.append(client)
                client = None
            else:
                client.write(text.encode())
            return spot
        except (OSError, IndexError, ValueError):
            pass  # they can ask again
        finally:
            if client:
                client.close()

    def close(self):
        for client in self.watching + [one[0] for one in self.asking]:
            client.close()
        self.server.close()
        self.relay.close()


class Nudge:
    """Small packets to nobody, for the Wi-Fi box to acknowledge."""

    def __init__(self, rate):
        import network
        import socket

        self.to = socket.getaddrinfo(network.WLAN(network.STA_IF).ifconfig()[2], 9)[0][-1]
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.gap = 1000 // rate
        self.next = self.sent = self.busy = 0

    def __call__(self, elapsed):
        if elapsed < self.next:
            return
        self.next = max(self.next + self.gap, elapsed)  # never a burst: they'd share one answer
        try:
            self.sock.sendto(b"ledbox", self.to)
            self.sent += 1
        except OSError:
            self.busy += 1


def run(minutes=60, lights=True, rate=100, tries=0):
    """With lights=False it notes crossings without showing them."""
    from ledbox import display
    from ledbox.font import render_time

    import os

    marks = Marks()
    for name in ("live.log", "live.csv"):  # keep the last session's
        try:
            os.rename(name, name.replace("live", "live-before"))
        except OSError:
            pass
    _keep(minutes, lights, rate, tries)

    def job(probe, out, box):
        import socket

        probe.log("%s Try %d." % (marks.before(), tries + 1))
        hw = radio_probe._hw
        hw.load_clock()
        screen = display.Display(hw, 12)
        speaker = listen.read_devices()[:1]
        listener = _listen(probe, box, *speaker)
        since = Since()
        line = Path()
        lines = [line] + [Path("spk", SPEAKER_QUIET, SPEAKER_NEED) for _ in speaker]
        raw = socket.socket(socket.AF_INET, 3, 1) if speaker else None
        asked = busy = lost = acks = 0
        page, nudge = Page(lines), Nudge(rate)
        slowest = 0
        probe.log("joined %s. Showing crossings: %s. Second line: %s" % (box[0], lights, speaker[0][0] if speaker else "none"))
        crossings, crossing, rippling = 0, False, None
        last = time.ticks_ms()
        elapsed = heard = wrote = kept = 0  # ms
        shown = under = None
        listener.on(1)
        try:
            while elapsed < minutes * 60000 and not any(hw.pressed(b) for b in range(3)):
                probe.feed()
                now = time.ticks_ms()
                took = time.ticks_diff(now, last)
                slowest = max(slowest, took)
                elapsed += took
                last = now
                marks(6, elapsed)
                nudge(elapsed)
                if speaker and elapsed >= asked * ASK:
                    asked = elapsed // ASK + 1
                    try:
                        raw.sendto(listen.echo(asked), (speaker[0][2], 0))
                    except OSError:
                        busy += 1  # or the speaker's away
                marks(1, elapsed)
                notes, missed = listener.notes()
                lost += missed
                for who, level, speed, kind, at in notes:
                    now = since(at)
                    if who == 0 and kind == path.BEACON:
                        line.add(now, level)
                        heard = elapsed
                        page.parts.append("b%d,%d\n" % (now, level))
                    elif kind == BLOCK_ACK and speed == SPEED:
                        if who == 1:
                            lines[1].add(now, level)
                        else:
                            acks += 1
                        page.parts.append("%s%d,%d\n" % ("s" if who else "m", now, level))
                marks(2, elapsed)
                page.send()
                marks(3, elapsed)
                if elapsed - heard > 15000:
                    raise Stop("nothing from the Wi-Fi box for 15 seconds")
                clock = time.localtime()[3:5]
                if clock != shown:
                    shown = clock
                    under = display.text(render_time(*clock), 7)
                    screen.paint(under)
                if crossing and line.chance < OFF:
                    crossing = False
                    probe.log("%d s: quiet again" % (elapsed // 1000))
                elif not crossing and line.chance > ON:
                    crossing = True
                    crossings += 1
                    rippling = elapsed
                    probe.log("%d s, %02d:%02d: someone crossed (%.1f dB, quiet is %.1f)" % (elapsed // 1000, clock[0], clock[1], line.spread or 0, line.quiet))
                if rippling is not None and lights:
                    t = elapsed - rippling
                    screen.paint(ripple(under, t) if t < RIPPLE else under)
                    if t >= RIPPLE:
                        rippling = None
                if elapsed - wrote >= 2000:
                    wrote = elapsed
                    out.write("%d%s\n" % (elapsed // 1000, "".join(",%.2f,%.2f,%.2f,%.1f" % (l.spread or 0, l.quiet, l.chance, l.mean) for l in lines)))
                    gc.collect()
                if elapsed - kept >= 60000:
                    kept = elapsed
                    marks(5, elapsed)
                    out.flush()  # so a freeze loses a minute at most
                    _keep(max(1, minutes - elapsed // 60000), lights, rate, tries)
                    probe.log("%d s: %d bytes free, slowest turn %d ms, %d sends failed" % (elapsed // 1000, gc.mem_free(), slowest, page.relay.failed))
                    slowest = 0
                marks(4, elapsed)
                spot = page.answer(lines, crossings)
                if spot:
                    probe.log("%d s: here %.2f,%.2f" % (elapsed // 1000, spot[0], spot[1]))
                time.sleep_ms(2)
            os.remove(AGAIN)  # finished, so there's nothing to carry on with
        except KeyboardInterrupt:
            os.remove(AGAIN)
            raise
        finally:
            marks(7, elapsed)
            listener.on(0)
            listener.senders(0)
            page.close()
        probe.log("%d of %d packets acknowledged, %d not sent. Slowest turn: %d ms" % (acks, nudge.sent, nudge.busy, slowest))
        probe.log("%d notes missed, %d pings not sent. Readings: %s" % (lost, busy, ", ".join("%s %d" % (l.name, l.n) for l in lines)))
        probe.log("RESULT: %d crossings in %d minutes" % (crossings, elapsed // 60000))

    _go("live.log", "live.csv", job)


def rates(steps=(20, 50, 100, 150, 200), seconds=10):
    def job(probe, out, box):
        listener = _listen(probe, box)
        listener.on(1)
        best = 0
        try:
            for rate in steps:
                nudge, since = Nudge(rate), Since()
                got = lost = slowest = gap = 0
                total = squares = 0
                previous = None
                listener.notes()
                gc.collect()
                start = last = time.ticks_ms()
                while True:
                    probe.feed()
                    now = time.ticks_ms()
                    slowest = max(slowest, time.ticks_diff(now, last))
                    last = now
                    if time.ticks_diff(now, start) >= 1000 * seconds:
                        break
                    nudge(time.ticks_diff(now, start))
                    notes, missed = listener.notes()
                    lost += missed
                    for _, level, speed, kind, at in notes:
                        at = since(at)
                        if kind == BLOCK_ACK and speed == SPEED:
                            got += 1
                            if previous is not None:
                                gap = max(gap, at - previous[0])
                                total += 1
                                squares += (level - previous[1]) ** 2
                            previous = at, level
                            out.write("%d,%d,%d\n" % (rate, at, level))
                    time.sleep_ms(2)
                good = got >= 0.8 * rate * seconds and not lost and nudge.busy < nudge.sent // 50
                if good:
                    best = rate
                probe.log("%d a second: sent %d, %d busy; %d readings, %d notes missed; longest gap %d ms, slowest turn %d ms; one reading differs from the next by %.1f dB: %s" % (
                    rate, nudge.sent, nudge.busy, got, lost, gap, slowest, (squares / max(1, total)) ** 0.5, "good" if good else "not enough"))
        finally:
            listener.on(0)
            listener.senders(0)
        probe.log("RESULT: %d a second" % best)

    _go("rates.log", "rates.csv", job)


def compare(a, b):
    """How much more a's readings are than b's on average, and twice the standard error of that."""
    (ma, sa), (mb, sb) = radio_probe.spread(a), radio_probe.spread(b)
    return ma - mb, 2 * (sa * sa / len(a) + sb * sb / len(b)) ** 0.5


def lights():
    from ledbox import display
    from ledbox.font import render

    def job(probe, out, box):
        screen = display.Display(radio_probe._hw, 12)
        blank = display.blank()
        middle = lambda word: display.text(render(word), 7, -((22 - len(render(word))) // 2))
        pictures = (("dark", blank), ("bright", bytearray(b"\x07" * 154)), ("SIT", middle("SIT")), ("Walk", middle("Walk")), ("ripple", None))
        spreads = [array("f") for _ in pictures]
        listener = _listen(probe, box)
        probe.log("joined %s. Nobody needs to be here" % box[0])
        listener.on(1)
        try:
            for block in range(BLOCKS):
                order = list(range(len(pictures)))
                for i in range(len(order) - 1, 0, -1):
                    j = random.randint(0, i)
                    order[i], order[j] = order[j], order[i]
                gc.collect()
                for which in order:
                    if pictures[which][1]:
                        screen.paint(pictures[which][1])
                    listener.notes()  # what came before doesn't count
                    windows = [[0, 0, 0] for _ in range((HOLD - SKIP) // WINDOW)]
                    start = time.ticks_ms()
                    while True:
                        t = time.ticks_diff(time.ticks_ms(), start)
                        if t >= HOLD:
                            break
                        probe.feed()
                        if pictures[which][1] is None:
                            screen.paint(ripple(blank, t % RIPPLE))
                        for _, level, _, kind, _ in listener.notes()[0]:
                            if kind == path.BEACON and t >= SKIP:
                                w = windows[min(len(windows) - 1, (t - SKIP) // WINDOW)]
                                w[0] += 1
                                w[1] += level
                                w[2] += level * level
                        time.sleep_ms(20)
                    for n, total, squares in windows:
                        if n < NEED:
                            raise Stop("only %d beacons in %d seconds" % (n, WINDOW // 1000))
                        spread = max(0, squares * n - total * total) ** 0.5 / n
                        spreads[which].append(spread)
                        out.write("%d,%s,%.2f,%.1f\n" % (block, pictures[which][0], spread, total / n))
        finally:
            listener.on(0)
            listener.senders(0)
        for (name, _), s in zip(pictures, spreads):
            probe.log("%s: moving about by %.2f" % (name, sum(s) / len(s)))
        worst = "CLEAR"
        for a, b in ((3, 2), (1, 0), (4, 0)):
            more, doubt = compare(spreads[a], spreads[b])
            says = "CLEAR" if more + doubt < ENOUGH else "LIGHTS MATTER" if more - doubt > 0 else "UNSURE"
            if says == "LIGHTS MATTER" or worst == "CLEAR":
                worst = says
            probe.log("%s against %s: %+.2f dB, give or take %.2f: %s" % (pictures[a][0], pictures[b][0], more, doubt, says))
        probe.log("RESULT: " + worst)

    _go("lights.log", "lights.csv", job)
