"""Radar logic with no hardware in it, so it also runs (and is tested) on a computer."""

import json
import math

NM_PER_DEG = 60.0
EMERGENCY_SQUAWKS = ("7500", "7600", "7700")
COMPASS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")


class AircraftStream:
    """Pulls aircraft out of the adsb.fi reply as it downloads.

    The whole reply can be bigger than the memory we want to spend, so each
    aircraft is decoded on its own and only the fields we draw are kept.
    """

    MAX_OBJECT = 8192

    def __init__(self):
        self._buf = b""
        self._in_list = False
        self.complete = False

    def feed(self, chunk):
        """Add downloaded bytes and return the aircraft they completed."""
        found = []
        self._buf += chunk
        if not self._in_list:
            key = self._buf.find(b'"ac"')
            start = self._buf.find(b"[", key) if key >= 0 else -1
            if start < 0:
                self._buf = self._buf[-self.MAX_OBJECT:]
                return found
            self._buf = self._buf[start + 1:]
            self._in_list = True
        while not self.complete:
            start = self._buf.find(b"{")
            close = self._buf.find(b"]")
            if close >= 0 and (start < 0 or close < start):
                self.complete = True
                self._buf = b""
                break
            if start < 0:
                break
            end = self._buf.find(b"}", start)
            item = None
            while end >= 0:
                record = self._buf[start:end + 1]
                if is_whole(record):
                    item = json.loads(record)
                    break
                end = self._buf.find(b"}", end + 1)
            if item is None:
                if len(self._buf) - start > self.MAX_OBJECT:
                    raise ValueError("aircraft record too large")
                self._buf = self._buf[start:]
                break
            self._buf = self._buf[end + 1:]
            found.append(item)
        return found


def is_whole(record):
    """Is this a finished JSON object, rather than one cut at an inner brace?

    The Pico's json.loads can't tell us: it accepts objects that stop early.
    """
    quotes = record.count(b'"') - record.count(b'\\"')
    return quotes % 2 == 0 and record.count(b"{") == record.count(b"}")


def make_plane(item, lat, lon):
    """Turn one adsb.fi record into a small dict, or None if we can't draw it."""
    alt = item.get("alt_baro")
    if alt is None:
        alt = item.get("alt_geom")
    if alt == "ground" or item.get("lat") is None or item.get("lon") is None:
        return None
    if (item.get("seen_pos") or 0) > 30:
        return None
    north = (item["lat"] - lat) * NM_PER_DEG
    dlon = (item["lon"] - lon + 180) % 360 - 180
    east = dlon * NM_PER_DEG * math.cos(math.radians(lat))
    squawk = item.get("squawk") or ""
    return {
        "hex": item.get("hex") or "",
        "call": (item.get("flight") or "").strip(),
        "reg": item.get("r") or "",
        "type": item.get("t") or "",
        "desc": item.get("desc") or "",
        "alt": alt,
        "speed": item.get("gs"),
        "climb": item.get("baro_rate") or item.get("geom_rate") or 0,
        "track": item.get("track") or item.get("true_heading") or 0,
        "east": east,
        "north": north,
        "dist": math.sqrt(east * east + north * north),
        "bearing": math.degrees(math.atan2(east, north)) % 360,
        "emergency": squawk in EMERGENCY_SQUAWKS,
        "military": bool((item.get("dbFlags") or 0) & 1),
    }


def keep_nearest(planes, plane, limit):
    """Insert plane into a distance-sorted list, holding at most limit."""
    at = len(planes)
    while at and planes[at - 1]["dist"] > plane["dist"]:
        at -= 1
    planes.insert(at, plane)
    # An emergency is never the one that gets dropped.
    while len(planes) > limit:
        drop = len(planes) - 1
        while drop > 0 and planes[drop]["emergency"]:
            drop -= 1
        planes.pop(drop)


def pick_featured(planes):
    """The plane the side panel describes: an emergency first, else the nearest."""
    for plane in planes:
        if plane["emergency"]:
            return plane
    for plane in planes:
        if plane["call"]:
            return plane
    return planes[0] if planes else None


def name_of(plane, route=None):
    if route and route.get("flight"):
        return route["flight"]
    return plane["call"] or plane["reg"] or plane["hex"].upper()


def is_callsign(text):
    """Letters and digits only, so it is safe to put in a web address."""
    return bool(text) and all(["A" <= c <= "Z" or "0" <= c <= "9" for c in text])


def compass(bearing):
    return COMPASS[int((bearing + 22.5) // 45) % 8]


def altitude_text(plane):
    alt = plane["alt"]
    if alt is None:
        return "alt ?"
    trend = " up" if plane["climb"] > 300 else " down" if plane["climb"] < -300 else ""
    return thousands(alt) + "ft" + trend


def thousands(number):
    number = int(number)
    sign = "-" if number < 0 else ""
    number = abs(number)
    if number < 1000:
        return sign + str(number)
    return "%s%d,%03d" % (sign, number // 1000, number % 1000)


def wrap(text, width, lines):
    """Word-wrap to at most `lines` lines of `width` characters."""
    out = [""]
    for word in text.split():
        joined = (out[-1] + " " + word).strip()
        if len(joined) <= width:
            out[-1] = joined
        else:
            if out[-1]:
                out.append("")
            out[-1] = word[:width]
    return out[:lines]


MAKERS = ("BOEING", "AIRBUS", "EMBRAER", "BOMBARDIER", "CESSNA", "PIPER",
          "GULFSTREAM", "DASSAULT", "LOCKHEED", "BEECH", "ROBINSON",
          "EUROCOPTER", "SIKORSKY", "LEONARDO", "PILATUS", "CIRRUS")


def aircraft_text(plane):
    """'BOEING 777-300ER' -> 'Boeing 777-300ER', falling back to the type code."""
    words = (plane["desc"] or plane["type"]).split()
    if words and words[0] in MAKERS:
        words[0] = words[0][0] + words[0][1:].lower()
    return " ".join(words)


def distance_nm(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = [math.radians(v) for v in (lat1, lon1, lat2, lon2)]
    h = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2)
    return 2 * 3440 * math.asin(math.sqrt(min(1, h)))


def on_the_way(origin, destination, lat, lon):
    """Could a flight between these airports sensibly be passing here?

    Callsigns get reused, so the route database is sometimes out of date. This
    catches the obvious mistakes, such as Moscow to Antalya over London.
    """
    try:
        ends = (origin["latitude"], origin["longitude"],
                destination["latitude"], destination["longitude"])
    except KeyError:
        return True
    direct = distance_nm(*ends)
    via = distance_nm(ends[0], ends[1], lat, lon) + distance_nm(lat, lon, ends[2], ends[3])
    return via <= direct * 1.15 + 80


def shorten(text, width=13):
    """Drop whole words from the end: 'Frankfurt am Main' -> 'Frankfurt'."""
    if len(text) <= width:
        return text
    words = wrap(text, width, 1)[0].split()
    while len(words) > 1 and words[-1].islower():
        words.pop()
    return " ".join(words)


def place(airport):
    """The city if a sensible amount fits the side panel, else the airport code."""
    city = shorten(plain(airport.get("municipality") or ""))
    code = airport.get("iata_code") or ""
    return code if code and (not city or city.endswith(".")) else city


def parse_route(reply, plane, lat, lon):
    """Pick what we show out of an adsbdb.com callsign reply.

    lat and lon are the radar's own position.
    """
    route = reply.get("response")
    route = route.get("flightroute") if isinstance(route, dict) else None
    if not route:
        return None
    origin = route.get("origin") or {}
    destination = route.get("destination") or {}
    airline = route.get("airline") or {}
    lat += plane["north"] / NM_PER_DEG
    lon += plane["east"] / NM_PER_DEG / math.cos(math.radians(lat))
    good = on_the_way(origin, destination, lat, lon)
    return {
        "flight": route.get("callsign_iata") or "",
        "airline": shorten(plain(airline.get("name") or "")),
        "from": place(origin) if good else "",
        "to": place(destination) if good else "",
    }


ACCENTS = {}
for _plain, _group in (("a", "àáâãäå"), ("c", "çćč"), ("e", "èéêëę"), ("i", "ìíîïı"),
                       ("n", "ñńň"), ("o", "òóôõöø"), ("s", "śšş"), ("u", "ùúûüů"),
                       ("y", "ýÿ"), ("z", "źżž"), ("l", "ł"), ("g", "ğ"),
                       ("A", "ÀÁÂÃÄÅ"), ("C", "ÇČ"), ("E", "ÈÉÊË"), ("I", "ÍÎİ"),
                       ("O", "ÓÔÖØ"), ("S", "ŚŠŞ"), ("U", "ÚÛÜ"), ("Z", "ŻŽ"), ("L", "Ł")):
    for _letter in _group:
        ACCENTS[_letter] = _plain


def plain(text):
    """The built-in font and the LED box only have unaccented letters."""
    return "".join([ACCENTS.get(c, c if ord(c) < 128 else "?") for c in text])


def flyover_text(plane, route):
    """One line for the LED box."""
    parts = [name_of(plane, route)]
    if route and route["from"] and route["to"]:
        parts[0] += " " + route["from"] + " to " + route["to"]
    if aircraft_text(plane):
        parts.append(aircraft_text(plane))
    if plane["alt"] is not None:
        parts.append(thousands(plane["alt"]) + " ft")
    return ", ".join(parts)


def swept(before, after, bearing):
    """Did the beam, moving clockwise from before to after, cross bearing?"""
    return 0 < (bearing - before) % 360 <= (after - before) % 360


class Overhead:
    """Decides when a plane is worth announcing, once per visit."""

    def __init__(self, distance_nm, height_ft, gap_seconds=60, forget_seconds=1800):
        self.distance_nm = distance_nm
        self.height_ft = height_ft
        self.gap = gap_seconds
        self.forget = forget_seconds
        self._seen = {}
        self._last = None

    def check(self, plane, now):
        """now is in whole seconds. True if this plane should be announced."""
        if plane is None or plane["dist"] > self.distance_nm:
            return False
        if plane["alt"] is None or plane["alt"] > self.height_ft:
            return False
        for key in [k for k, when in self._seen.items() if now - when > self.forget]:
            del self._seen[key]
        if plane["hex"] in self._seen:
            self._seen[plane["hex"]] = now
            return False
        if self._last is not None and now - self._last < self.gap:
            return False
        self._seen[plane["hex"]] = now
        self._last = now
        return True
