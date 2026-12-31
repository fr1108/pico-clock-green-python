"""Turns RSS and Open-Meteo responses into plain data.

No I/O, so that the box (MicroPython) and tools/companion.py (Python) share it.
"""

WEATHER_FIELDS = (
    "&current=temperature_2m,weather_code,wind_speed_10m"
    "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"
    "&forecast_days=2&timezone=auto"
)

_ENTITIES = {"amp": "&", "lt": "<", "gt": ">", "quot": '"', "apos": "'", "nbsp": " ", "pound": "£"}


def unescape(s):
    out = ""
    while True:
        a = s.find("&")
        b = s.find(";", a)
        if a < 0 or b < 0:
            return out + s
        name = s[a + 1:b]
        ch = _ENTITIES.get(name)
        if ch is None and name[:1] == "#":
            try:
                ch = chr(int(name[2:], 16) if name[1:2] in ("x", "X") else int(name[1:]))
            except ValueError:
                pass
        if ch is None:
            out += s[:a + 1]
            s = s[a + 1:]
        else:
            out += s[:a] + ch
            s = s[b + 1:]


class Headlines:
    """Picks titles out of RSS or Atom a chunk at a time, so that a big feed never
    has to fit in memory."""

    def __init__(self, limit):
        self.titles = []
        self._limit = limit
        self._buf = b""
        self._in_item = False

    def feed(self, chunk):
        """Returns True once there are enough headlines."""
        self._buf += chunk
        while len(self.titles) < self._limit:
            if not self._in_item:
                i = self._find_item()
                if i < 0:
                    self._buf = self._buf[-8:]
                    return False
                self._buf = self._buf[i + 5:]
                self._in_item = True
            a = self._buf.find(b"<title")
            if a < 0:
                self._buf = self._buf[-8:]
                return False
            start = self._buf.find(b">", a)
            end = self._buf.find(b"</title>", a)
            if start < 0 or end < 0:
                self._buf = self._buf[a:]
                if len(self._buf) > 4096:
                    raise ValueError("title too long")
                return False
            self._add(self._buf[start + 1:end])
            self._buf = self._buf[end:]
            self._in_item = False
        return True

    def _find_item(self):
        found = [i for i in (self._buf.find(b"<item"), self._buf.find(b"<entry")) if i >= 0]
        return min(found) if found else -1

    def _add(self, raw):
        try:
            title = raw.decode("utf-8").strip()
        except (UnicodeError, ValueError):
            return
        if title.startswith("<![CDATA["):
            title = title[9:-3]
        title = unescape(title).strip()
        if title and title not in self.titles:
            self.titles.append(title)


def describe(code):
    """(words, icon) for a WMO weather code."""
    for top, words, icon in (
        (0, "Clear", "sun"), (1, "Mostly clear", "sun"), (2, "Partly cloudy", "partly"),
        (3, "Cloudy", "cloud"), (48, "Fog", "fog"), (57, "Drizzle", "rain"),
        (61, "Light rain", "rain"), (63, "Rain", "rain"), (65, "Heavy rain", "rain"),
        (67, "Freezing rain", "rain"), (71, "Light snow", "snow"), (73, "Snow", "snow"),
        (77, "Heavy snow", "snow"), (81, "Showers", "rain"), (82, "Heavy showers", "rain"),
        (86, "Snow showers", "snow"), (99, "Thunderstorms", "storm"),
    ):
        if code <= top:
            return words, icon
    return "Unknown", "cloud"


def parse_weather(data, place):
    now, daily = data["current"], data["daily"]

    def day(i):
        return {
            "code": daily["weather_code"][i],
            "high": round(daily["temperature_2m_max"][i]),
            "low": round(daily["temperature_2m_min"][i]),
            "rain": daily["precipitation_probability_max"][i] or 0,
        }

    return {
        "place": place,
        "temp": round(now["temperature_2m"]),
        "code": now["weather_code"],
        "wind": round(now["wind_speed_10m"]),
        "today": day(0),
        "tomorrow": day(1),
    }
