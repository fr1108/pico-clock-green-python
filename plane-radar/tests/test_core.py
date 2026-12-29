"""Plain asserts so this runs under MicroPython too: micropython tests/test_core.py"""

import sys

sys.path.insert(0, "device")
import json
import radar_core as core

HOME = (51.47, -0.45)


def item(**changes):
    base = {"hex": "4065de", "flight": "BAW117  ", "r": "G-STBF", "t": "B77W",
            "desc": "BOEING 777-300ER", "alt_baro": 4725, "gs": 224.4, "track": 255.0,
            "baro_rate": 2624, "squawk": "4231", "lat": 51.57, "lon": -0.45,
            "seen_pos": 0.4, "mlat": []}
    base.update(changes)
    return base


def plane(**changes):
    return core.make_plane(item(**changes), *HOME)


def airport(city, code, lat, lon):
    return {"municipality": city, "iata_code": code, "latitude": lat, "longitude": lon}


def reply(origin, destination):
    return {"response": {"flightroute": {
        "callsign_iata": "BA117", "airline": {"name": "British Airways"},
        "origin": origin, "destination": destination}}}


LONDON = airport("London", "LHR", 51.47, -0.46)
NEW_YORK = airport("New York", "JFK", 40.64, -73.78)


def test_stream_any_chunk_size():
    items = [item(hex="a%d" % n, desc="ODD } ] { \" NAME", extra={"deep": [1, {"x": 2}]})
             for n in range(5)]
    body = json.dumps({"now": 1, "ac": items, "msg": "No error", "tail": [{}]}).encode()
    for size in (1, 7, 64, 1000, 100000):
        stream = core.AircraftStream()
        got = []
        for start in range(0, len(body), size):
            got += stream.feed(body[start:start + size])
        assert stream.complete
        assert [g["hex"] for g in got] == ["a0", "a1", "a2", "a3", "a4"], (size, got)


def test_stream_empty_and_cut_short():
    stream = core.AircraftStream()
    assert stream.feed(b'{"ac": [], "msg": ""}') == [] and stream.complete
    stream = core.AircraftStream()
    assert stream.feed(b'{"ac": [{"hex": "a"}, {"he') == [{"hex": "a"}]
    assert not stream.complete


def test_position():
    p = plane()
    assert abs(p["dist"] - 6) < 0.01 and p["bearing"] in (0, 360)
    assert p["call"] == "BAW117"
    assert abs(plane(lat=51.47, lon=-0.35)["bearing"] - 90) < 0.01
    west_of_dateline = core.make_plane(item(lat=0, lon=-179.9), 0, 179.9)
    assert abs(west_of_dateline["east"] - 12) < 0.01


def test_skips_what_it_cannot_draw():
    assert plane(alt_baro="ground") is None
    assert plane(lat=None) is None
    assert plane(seen_pos=90) is None


def test_nearest_and_emergencies_kept():
    planes = []
    for n in range(10):
        core.keep_nearest(planes, plane(hex=str(n), lat=51.5 + n / 100,
                                        squawk="7700" if n == 9 else "1000"), 4)
    assert [p["hex"] for p in planes] == ["0", "1", "2", "9"]
    assert core.pick_featured(planes)["hex"] == "9"
    assert core.pick_featured([]) is None


def test_route():
    route = core.parse_route(reply(LONDON, NEW_YORK), plane(), *HOME)
    assert (route["from"], route["to"]) == ("London", "New York")
    assert core.flyover_text(plane(), route) == \
        "BA117 London to New York, Boeing 777-300ER, 4,725 ft"
    assert core.flyover_text(plane(), None) == "BAW117, Boeing 777-300ER, 4,725 ft"
    assert core.parse_route({"response": "unknown callsign"}, plane(), *HOME) is None


def test_route_that_cannot_be_right_is_hidden():
    moscow = airport("St. Petersburg", "LED", 59.8, 30.26)
    antalya = airport("Antalya", "AYT", 36.9, 30.8)
    route = core.parse_route(reply(moscow, antalya), plane(), *HOME)
    assert route["from"] == "" and route["airline"] == "British"


def test_place_names():
    assert core.place(airport("Málaga", "AGP", 0, 0)) == "Malaga"
    assert core.place(airport("St. Petersburg", "LED", 0, 0)) == "LED"
    assert core.place(airport("Frankfurt am Main", "FRA", 0, 0)) == "Frankfurt"
    assert core.shorten("Turkish Airlines") == "Turkish"


def test_text():
    assert core.thousands(38000) == "38,000" and core.thousands(-75) == "-75"
    assert core.compass(359) == "N" and core.compass(200) == "S"
    assert core.wrap("Boeing 737 MAX 8", 13, 2) == ["Boeing 737", "MAX 8"]
    assert core.is_callsign("BAW37J") and not core.is_callsign("A/../B")


def test_beam():
    assert core.swept(350, 361, 0) and core.swept(10, 20, 20)
    assert not core.swept(10, 20, 10) and not core.swept(10, 20, 200)


def test_overhead_once_per_visit():
    watch = core.Overhead(3, 15000)
    near = plane(lat=51.48)
    assert not watch.check(plane(), 0)
    assert watch.check(near, 10)
    assert not watch.check(near, 100)
    assert not watch.check(plane(lat=51.48, hex="b", alt_baro=38000), 200)
    assert watch.check(plane(lat=51.48, hex="c"), 200)
    assert not watch.check(plane(lat=51.48, hex="d"), 230)
    assert watch.check(near, 5000)


for name, test in sorted(list(globals().items())):
    if name.startswith("test_"):
        test()
        print("ok", name)
