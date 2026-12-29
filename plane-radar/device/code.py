"""Plane radar for a Pico 2 W with an Adafruit PiCowBell HSTX DVI Output.

Your Wi-Fi details and location go in settings.toml. See README.md.
"""

import os
import time

import board
import digitalio
import displayio
import framebufferio
import picodvi

# The screen needs one big piece of memory, so claim it before anything else.
displayio.release_displays()


def open_screen():
    for depth in (16, 8):
        try:
            return picodvi.Framebuffer(
                320, 240, color_depth=depth,
                clk_dp=board.GP14, clk_dn=board.GP15,
                red_dp=board.GP12, red_dn=board.GP13,
                green_dp=board.GP18, green_dn=board.GP19,
                blue_dp=board.GP16, blue_dn=board.GP17)
        except MemoryError:
            if depth == 8:
                raise


display = framebufferio.FramebufferDisplay(open_screen(), auto_refresh=False)

import gc

import microcontroller
import terminalio
import wifi
import adafruit_connection_manager
import adafruit_requests
from adafruit_display_text import bitmap_label

import radar_core as core
import radar_net
import radar_ui

RESTART_AFTER = 15 * 60  # seconds with no data before trying a clean restart
OFFLINE_AFTER = 45


def number(name, default=None):
    value = os.getenv(name)
    if value is None or value == "":
        return default
    return float(value)


def message(text):
    group = displayio.Group()
    group.append(bitmap_label.Label(terminalio.FONT, text=text, color=radar_ui.GREEN,
                                    x=16, y=60, line_spacing=1.2))
    display.root_group = group
    display.refresh()


def seconds():
    # time.monotonic() gets coarse after a few days, whole nanoseconds don't
    return time.monotonic_ns() // 1_000_000_000


def connect():
    if not wifi.radio.connected:
        wifi.radio.connect(os.getenv("CIRCUITPY_WIFI_SSID"),
                           os.getenv("CIRCUITPY_WIFI_PASSWORD"), timeout=15)


def main():
    lat, lon = number("RADAR_LATITUDE"), number("RADAR_LONGITUDE")
    if lat is None or lon is None or not os.getenv("CIRCUITPY_WIFI_SSID"):
        message("PLANE RADAR\n\nPut your Wi-Fi name, password\nand location in settings.toml,\nthen press reset.")
        while True:
            time.sleep(1)

    ranges = (int(number("RADAR_RANGE_NM", 25)), int(number("RADAR_CLOSE_RANGE_NM", 8)))
    switch = digitalio.DigitalInOut(board.GP3)
    switch.switch_to_input(pull=digitalio.Pull.UP)

    message("PLANE RADAR\n\nWarming up...")
    ui = radar_ui.RadarUI(ranges[0 if switch.value else 1],
                          number("RADAR_SWEEP_SECONDS", 10),
                          lambda part: message("PLANE RADAR\n\nWarming up... %d%%" % (part * 100)))
    message("PLANE RADAR\n\nJoining Wi-Fi...")
    wifi.radio.hostname = "planeradar"

    pool = adafruit_connection_manager.get_radio_socketpool(wifi.radio)
    tls = adafruit_connection_manager.get_radio_ssl_context(wifi.radio)
    net = radar_net.RadarNet(adafruit_requests.Session(pool, tls), lat, lon,
                             os.getenv("LEDBOX_HOST") or "")
    overhead = core.Overhead(number("OVERHEAD_NM", 3), number("OVERHEAD_FT", 15000))
    display.root_group = ui.root
    gc.collect()
    print("Free memory:", gc.mem_free())

    download = None
    due = seconds()
    good = seconds()
    wait = 10
    ledbox_after = 0
    frames = 0
    frames_since = seconds()
    before = time.monotonic_ns()

    while True:
        now_ns = time.monotonic_ns()
        ui.tick((now_ns - before) / 1e9)
        before = now_ns
        display.refresh()
        now = seconds()

        frames += 1
        if now - frames_since >= 60:
            print("%.1f frames a second, %d bytes free" % (
                frames / (now - frames_since), gc.mem_free()))
            frames, frames_since = 0, now

        wanted = ranges[0 if switch.value else 1]
        if wanted != ui.range_nm:
            ui.set_range(wanted)
            if download:
                download.close()
                download = None
            due = max(now, due - 8)

        try:
            if download is None and now >= due:
                due = now + wait
                connect()
                download = net.planes(ui.range_nm, radar_ui.MAX_PLANES)
            if download:
                planes = next(download)
                if planes is not None:
                    download.close()
                    download = None
                    wait = 10
                    good = now
                    ui.update(planes)
                    plane = ui.featured
                    route = None
                    if plane:
                        try:
                            route = net.route(plane)
                        except Exception as error:  # nice to have, so carry on
                            print("Route:", repr(error))
                    ui.set_route(route)
                    if overhead.check(plane, now):
                        ui.overhead()
                        if now >= ledbox_after:
                            try:
                                net.tell_ledbox(core.flyover_text(plane, route))
                            except Exception as error:
                                print("LED box:", repr(error))
                                ledbox_after = now + 600  # probably off
                    gc.collect()
        except Exception as error:
            print("Planes:", repr(error))
            download = None
            if isinstance(error, radar_net.BackOff):
                wait = min(wait * 2, 300)
            due = now + wait
            gc.collect()

        ui.set_offline(now - good > OFFLINE_AFTER)
        if now - good > RESTART_AFTER:
            microcontroller.reset()


main()
