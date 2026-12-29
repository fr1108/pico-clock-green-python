# Plane radar

A sweeping green radar of the real aircraft over your home, for a mini HDMI TV.
The nearest plane is shown in amber with its route, type, height and speed. When
one passes close overhead the panel flashes, and the LED box can scroll it too.

![What it draws](preview.png)

**Status: not yet run on a real Pico.** It has been tested on a computer with
pretend hardware and real recorded aircraft. See "First run" below.

## Parts

- Raspberry Pi **Pico 2 W** (the Wi-Fi one, with the 2)
- Adafruit PiCowBell **HSTX** DVI Output (product 6363), with headers soldered on
- Mini HDMI cable to fit the TV
- USB power for the Pico and for the TV

## Setting up

1. Hold BOOTSEL while plugging in the Pico, then copy on the CircuitPython file
   from <https://circuitpython.org/board/raspberry_pi_pico2_w/>. A CIRCUITPY
   drive appears.
2. Install the two libraries: `pip install circup`, then
   `circup install adafruit_requests adafruit_display_text`.
3. Copy the `.py` files from `device/` to the drive.
4. Copy `device/settings.toml.example` to the drive as `settings.toml` and fill in
   your Wi-Fi and location.

The slide switch on the adapter swaps between the far and close ranges.

To announce planes on the LED box, set `LEDBOX_HOST` to its IP address. This uses
the box's `/api` endpoint, so the box needs its new software.

## First run

Things only the real hardware can answer:

- **Smoothness.** The Pico prints its frame rate over USB once a minute.
- **Pauses.** The beam will hesitate briefly when it opens a secure connection.
- **Round or oval.** The Pico sends a 4:3 picture and the TV looks wider than
  that, so it may stretch the circle.
- **Picture at all.** The TV has to accept 640x480 over HDMI. Most do.

## Data

- Aircraft: [adsb.fi](https://adsb.fi), free for personal, non-commercial use, at
  most one request a second. This asks once every ten seconds, and backs off if
  refused. Your rounded location is sent to them.
- Routes: [adsbdb.com](https://www.adsbdb.com), looked up by callsign. They are
  sometimes wrong. Ones that make no sense for where the plane is are hidden.

This is for fun, not for navigation.

## Tests

    python tests/test_core.py      # also runs under micropython
    python tests/test_device.py    # runs code.py against pretend hardware
