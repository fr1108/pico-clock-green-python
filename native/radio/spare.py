"""Makes a bare Pico 2 W a second pair of ears: it listens from another corner, and hands its readings to
where-am-i.html. It has no display, so its own light says how it's doing: blinking slowly is well, and off for
long is not.

It needs the box's own firmware, with the listening code in its Wi-Fi chip, and beside this file: live.py,
path.py, listen.py, config.py (for the Wi-Fi), path.box and, for the speaker's line, devices.csv. Copy this
one as spare.py, and copy a file with these two lines as boot.py:

    import spare
    spare.run()

It runs for as long as it has power, and starts again by itself if anything goes wrong. It never pings
anything: it overhears the answers to the box's own pings, so the speaker's line only works while the box is
running live.py. http://<its address>/readings has the readings, as live.py describes.

For 5 seconds after each start it can be interrupted over USB. Holding its BOOTSEL button for a few seconds
later on stops it for good, by removing boot.py.
"""
import gc
import os
import time

import listen
import live
import path

QUIET_FOR = 20000  # ms without a beacon before it starts again


def run(turns=None):
    import machine
    import network
    import rp2

    time.sleep(5)
    try:
        network.hostname("spare-pico")
        _serve(machine, network, rp2, turns)
    except Exception as e:
        print("STOPPED: %r" % e)
        try:
            with open("spare.log", "w") as f:
                f.write("STOPPED: %r\n" % e)
        except OSError:
            pass
    time.sleep(3)
    machine.reset()


def _serve(machine, network, rp2, turns):
    import radio
    import socket

    light = machine.Pin("LED", machine.Pin.OUT)
    box = path.join()
    dog = machine.WDT(timeout=8000)
    wlan = network.WLAN(network.STA_IF)
    wlan.config(pm=network.WLAN.PM_NONE)  # keep the radio awake
    speaker = listen.read_devices()[:1]
    listener = listen.Listener(radio, wlan, [box] + speaker)
    lines = [live.Path("pico")] + [live.Path("spkpico", live.SPEAKER_QUIET, live.SPEAKER_NEED) for _ in speaker]
    since = live.Since()
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("0.0.0.0", 80))
    server.listen(2)
    server.settimeout(0)
    print("joined %s. Readings: http://%s/readings" % (box[0], wlan.ifconfig()[0]))
    heard = blinked = time.ticks_ms()
    lit = False
    held = 0
    listener.on(1)
    try:
        while turns is None or turns > 0:
            if turns:
                turns -= 1
            dog.feed()
            now = time.ticks_ms()
            for who, level, speed, kind, at in listener.notes()[0]:
                ms = since(at)
                if who == 0 and kind == path.BEACON:
                    lines[0].add(ms, level)
                    heard = now
                elif who == 1 and kind == live.BLOCK_ACK and speed == live.SPEED:
                    lines[1].add(ms, level)
            if time.ticks_diff(now, heard) > QUIET_FOR:
                raise path.Stop("nothing from the Wi-Fi box for %d seconds" % (QUIET_FOR // 1000))
            if time.ticks_diff(now, blinked) >= 1000:
                blinked = now
                lit = not lit
                light.value(lit)
                gc.collect()
                held = held + 1 if rp2.bootsel_button() else 0
                if held == 3:
                    os.remove("boot.py")
                    print("Stopped for good")
                    return
            live._answer(server, lines, 0)
            time.sleep_ms(20)
    finally:
        listener.on(0)
        listener.senders(0)
        server.close()
        light.value(0)
