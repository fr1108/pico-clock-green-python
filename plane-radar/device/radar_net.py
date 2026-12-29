"""Everything the radar asks the internet, and the message it sends the LED box."""

import radar_core as core

PLANES_URL = "https://opendata.adsb.fi/api/v3/lat/%.4f/lon/%.4f/dist/%d"
ROUTE_URL = "https://api.adsbdb.com/v0/callsign/%s"
HEADERS = {"User-Agent": "plane-radar"}
CHUNK = 1024


class BackOff(Exception):
    """The server is refusing us, so ask less often."""


class RadarNet:
    def __init__(self, session, lat, lon, ledbox="", planes_url=PLANES_URL,
                 route_url=ROUTE_URL):
        self.session = session
        self.lat = lat
        self.lon = lon
        self.ledbox = ledbox
        self.planes_url = planes_url
        self.route_url = route_url
        self._routes = {}
        self._recent = []

    def planes(self, range_nm, limit):
        """Download in small bites so the beam keeps turning in between.

        A generator: yields None while busy, then the finished list once.
        """
        url = self.planes_url % (self.lat, self.lon, range_nm)
        response = self.session.get(url, headers=HEADERS, timeout=8)
        try:
            if 400 <= response.status_code < 500:
                raise BackOff(response.status_code)
            if response.status_code != 200:
                raise RuntimeError("adsb.fi said %d" % response.status_code)
            stream = core.AircraftStream()
            planes = []
            for chunk in response.iter_content(CHUNK):
                for item in stream.feed(chunk):
                    plane = core.make_plane(item, self.lat, self.lon)
                    if plane and plane["dist"] <= range_nm:
                        core.keep_nearest(planes, plane, limit)
                yield None
        finally:
            response.close()
        if not stream.complete:
            raise RuntimeError("adsb.fi reply was cut short")
        yield planes

    def route(self, plane):
        """Where a flight is going, or None if nobody knows. Remembers answers."""
        call = plane["call"]
        if not core.is_callsign(call) or call == plane["reg"].replace("-", ""):
            return None
        if call not in self._routes:
            response = self.session.get(self.route_url % call, headers=HEADERS, timeout=5)
            try:
                if response.status_code == 200:
                    found = core.parse_route(response.json(), plane, self.lat, self.lon)
                elif response.status_code in (400, 404):
                    found = None
                else:
                    raise RuntimeError("adsbdb said %d" % response.status_code)
            finally:
                response.close()
            self._routes[call] = found
            self._recent.append(call)
            if len(self._recent) > 40:
                del self._routes[self._recent.pop(0)]
        return self._routes[call]

    def tell_ledbox(self, text):
        """Scroll one line on the LED box. Does nothing if none is set up."""
        if not self.ledbox:
            return
        response = self.session.post("http://%s/api" % self.ledbox,
                                     json={"say": text}, timeout=2)
        try:
            if response.status_code != 200:
                raise RuntimeError("LED box said %d" % response.status_code)
        finally:
            response.close()
