"""Wi-Fi: joins the network and keeps the news, weather and time up to date."""
import asyncio
import gc
import json
import time

from .feeds import WEATHER_FIELDS, Headlines, parse_weather

GEOCODE = "http://geocoding-api.open-meteo.com/v1/search?count=1&name="
FORECAST = "http://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s"
MAX_JSON = 16_000
# A secure connection needs one 17 KB piece of memory, and after a few hours the free memory
# can be in smaller pieces than that. So this much is set aside between connections.
SPARE = 18_000
_spare = None


def quote(s):
    return "".join(
        chr(b) if 48 <= b <= 57 or 65 <= b <= 90 or 97 <= b <= 122 else "%%%02X" % b
        for b in s.encode()
    )


class BadStatus(OSError):
    """The site answered, but not with what was asked for."""


class NotFound(BadStatus):
    pass


async def _get(url, on_chunk, context, headers):
    """GET `url`, passing the body to on_chunk until it returns True. Without an SSL `context`
    the site's identity isn't checked."""
    for _ in range(4):
        scheme, rest = url.split("://", 1)
        host, _, path = rest.partition("/")
        name, _, port = host.partition(":")
        tls = scheme == "https"
        reader, writer = await asyncio.open_connection(
            name, int(port) if port else (443 if tls else 80), ssl=(context or True) if tls else None
        )
        try:
            # HTTP/1.0 so that the reply is never chunked.
            writer.write(
                "GET /%s HTTP/1.0\r\nHost: %s\r\nUser-Agent: ledbox\r\n%sConnection: close\r\n\r\n"
                % (path, host, headers)
            )
            await writer.drain()
            status = int((await reader.readline()).split()[1])
            location = left = None
            while True:
                line = await reader.readline()
                if line in (b"\r\n", b"\n", b""):
                    break
                if line.lower().startswith(b"location:"):
                    location = line[9:].decode().strip()
                elif line.lower().startswith(b"content-length:"):
                    left = int(line[15:])
            if status in (301, 302, 303, 307, 308) and location:
                url = location if "://" in location else "%s://%s%s" % (scheme, host, location)
                if context and not url.startswith("https://"):
                    raise OSError("insecure redirect from " + host)
                continue
            if status == 404:
                raise NotFound(host)
            if status != (206 if "Range:" in headers else 200):
                raise BadStatus("HTTP %d from %s" % (status, host))
            while left != 0:
                chunk = await reader.read(1024)
                if not chunk:
                    if left:  # seen now and then on the Pico 2 W, with nothing wrong at the far end
                        raise OSError("%s stopped %d bytes early" % (host, left))
                    return
                if left is not None:
                    left -= len(chunk)
                if on_chunk(chunk):
                    return
            return
        finally:
            writer.close()
            await writer.wait_closed()
    raise OSError("too many redirects")


async def get(url, on_chunk, context=None, headers=""):
    global _spare
    keep = _spare is not None
    _spare = None
    gc.collect()
    try:
        await asyncio.wait_for(_get(url, on_chunk, context, headers), 30)
    finally:
        if keep:
            set_aside()


def set_aside():
    global _spare
    gc.collect()
    try:
        _spare = bytearray(SPARE)
    except MemoryError:
        _spare = b""  # try again after the next connection


async def get_json(url, context=None):
    body = bytearray()

    def add(chunk):
        body.extend(chunk)
        if len(body) > MAX_JSON:
            raise ValueError("reply too big")

    await get(url, add, context)
    return json.loads(body)


async def fetch_news(box):
    news = []
    for source, url in box.settings.NEWS_FEEDS:
        headlines = Headlines(box.settings.HEADLINES_PER_FEED)
        try:
            await get(url, headlines.feed)
        except Exception as e:
            print("News error:", source, repr(e))
        news.extend((source, t) for t in headlines.titles)
    if not news:
        raise OSError("no headlines")
    box.news = news


_place = None


async def fetch_weather(box):
    global _place
    if _place is None:
        found = (await get_json(GEOCODE + quote(box.settings.LOCATION))).get("results")
        if not found:
            raise ValueError("can't find " + box.settings.LOCATION)
        _place = (found[0]["name"], found[0]["latitude"], found[0]["longitude"])
    name, lat, lon = _place
    data = await get_json(FORECAST % (lat, lon) + WEATHER_FIELDS)
    box.set_utc_offset(data["utc_offset_seconds"])
    box.weather = parse_weather(data, name)


async def fetch_time(box):
    import ntptime

    if box.utc_offset is None:  # comes with the first weather report
        raise ValueError("time zone not known yet")
    box.hw.set_clock(ntptime.time() + box.utc_offset)


async def _join(box, wlan):
    s = box.settings
    wlan.active(True)
    wlan.connect(s.WIFI_NAME, s.WIFI_PASSWORD)
    for _ in range(60):
        if wlan.isconnected():
            return True
        await asyncio.sleep_ms(500)
    wlan.disconnect()
    return False


def wifi():
    """The Wi-Fi interface, or None on a board that hasn't got one."""
    try:
        import network

        return network.WLAN(network.STA_IF)
    except (ImportError, AttributeError):
        return None


async def run(box):
    wlan = wifi()
    if not wlan or not box.settings.WIFI_NAME:
        print("No Wi-Fi; waiting for news and weather over USB")
        return
    import network

    set_aside()
    from . import web
    from .update import Updater

    network.hostname(box.settings.HOSTNAME)
    jobs = [fetch_weather, fetch_time, fetch_news]
    due = [time.ticks_ms()] * len(jobs)
    updater = Updater(box) if box.settings.UPDATE_REPO else None
    served = False
    while True:
        if not wlan.isconnected():
            if not await _join(box, wlan):
                box.alert("Can't join Wi-Fi: " + box.settings.WIFI_NAME)
                await asyncio.sleep(60)
                continue
            print("Connected:", wlan.ifconfig()[0])
        if not served:  # after a soft restart, the Wi-Fi is already connected
            await web.serve(box)
            served = True
            box.alert("Open http://%s.local or http://%s" % (box.settings.HOSTNAME, wlan.ifconfig()[0]))
        for i, job in enumerate(jobs):
            if time.ticks_diff(time.ticks_ms(), due[i]) >= 0:
                try:
                    await job(box)
                    wait = box.settings.REFRESH_MINUTES * 60
                except Exception as e:
                    print("Fetch error:", job.__name__, repr(e))
                    wait = 60
                due[i] = time.ticks_add(time.ticks_ms(), wait * 1000)
        if updater:
            await updater.poll()
        await asyncio.sleep(5)
