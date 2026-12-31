#!/usr/bin/env python3
"""Feeds the LED box over USB, for a Pico without Wi-Fi.

    pip install pyserial
    python tools/companion.py                    keep news, weather and time fresh
    python tools/companion.py --say "Tea's up"   show a message once and exit

Uses the same config.py as the box for LOCATION and NEWS_FEEDS.
"""
import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ledbox import settings  # noqa: E402
from ledbox.feeds import WEATHER_FIELDS, Headlines, parse_weather  # noqa: E402

GEOCODE = "https://geocoding-api.open-meteo.com/v1/search?count=1&name="
FORECAST = "https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s"


def get(url):
    with urlopen(Request(url, headers={"User-Agent": "ledbox"}), timeout=30) as r:
        return r.read()


def fetch_news():
    news = []
    for source, url in settings.NEWS_FEEDS:
        headlines = Headlines(settings.HEADLINES_PER_FEED)
        headlines.feed(get(url))
        news += [(source, title) for title in headlines.titles]
    return {"news": news}


def fetch_weather():
    found = json.loads(get(GEOCODE + quote(settings.LOCATION))).get("results")
    if not found:
        raise ValueError(f"can't find {settings.LOCATION}")
    place = found[0]
    data = json.loads(get(FORECAST % (place["latitude"], place["longitude"]) + WEATHER_FIELDS))
    return {"weather": parse_weather(data, place["name"])}


def fetch_time():
    return {"time": list(datetime.now().timetuple()[:6])}


def find_port():
    from serial.tools import list_ports

    for port in list_ports.comports():
        if port.vid == 0x2E8A:  # Raspberry Pi
            return port.device
    sys.exit("No Pico found. Is it plugged in? You can also pass --port.")


def send(port, command):
    """Send one command and wait for the box to accept it."""
    port.reset_input_buffer()
    port.write(json.dumps(command).encode() + b"\n")
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        reply = port.readline().decode(errors="replace").strip()
        if reply == "OK":
            return
        if reply.startswith("ERROR"):
            raise ValueError(reply)
    raise TimeoutError("the box didn't answer")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--port", help="serial port, if it isn't found automatically")
    parser.add_argument("--say", help="show this once and exit")
    args = parser.parse_args()

    import serial

    while True:
        try:
            with serial.Serial(args.port or find_port(), 115200, timeout=1, write_timeout=10) as port:
                if args.say:
                    send(port, {"say": args.say})
                    return
                while True:
                    wait = settings.REFRESH_MINUTES * 60
                    for fetch in (fetch_time, fetch_weather, fetch_news):
                        try:
                            send(port, fetch())
                            print(f"{datetime.now():%H:%M} sent {fetch.__name__[6:]}")
                        except serial.SerialException:
                            raise
                        except (OSError, ValueError, KeyError) as e:
                            print(f"{fetch.__name__}: {e}")
                            wait = 60
                    time.sleep(wait)
        except serial.SerialException as e:
            if args.say:
                sys.exit(str(e))
            print(f"Lost the box ({e}); trying again in 10 seconds")
            time.sleep(10)


if __name__ == "__main__":
    main()
