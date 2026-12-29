"""Draws the radar with displayio on a 320x240 screen.

The glow behind the beam costs almost nothing: every pixel of the scope stores
which slice of the circle it is in, and turning the beam only recolours the
slices. No pixels are redrawn by Python while it spins.
"""

import math

import displayio
import terminalio
from adafruit_display_text import bitmap_label

import radar_core as core

WIDTH, HEIGHT = 320, 240
SIZE = 240
MID = SIZE // 2
RADIUS = 116
SLICES = 120
GRID, TRAIL, FIRST = 1, 2, 3
MAX_PLANES = 24
MAX_TAGS = 6
TRAIL_LENGTH = 4
SPRITE = 11
HEADINGS = 16

GREEN = 0x3CFF78
AMBER = 0xFFB62E
RED = 0xFF4530
DIM = 0x1E8C46


def shade(colour, level):
    return (int((colour >> 16) * level) << 16
            | int((colour >> 8 & 255) * level) << 8
            | int((colour & 255) * level))


def plane_sprites():
    """A sheet of one small aeroplane turned to 16 headings."""
    sheet = displayio.Bitmap(SPRITE * HEADINGS, SPRITE, 2)
    mid = SPRITE // 2
    # (along the fuselage, across it), nose first
    strokes = (((4, 0), (-4, 0)), ((1, 0), (-1, 4)), ((1, 0), (-1, -4)),
               ((-3, 0), (-4, 2)), ((-3, 0), (-4, -2)))
    for turn in range(HEADINGS):
        angle = 2 * math.pi * turn / HEADINGS
        sin, cos = math.sin(angle), math.cos(angle)
        for (a0, c0), (a1, c1) in strokes:
            for step in range(9):
                along = a0 + (a1 - a0) * step / 8
                across = c0 + (c1 - c0) * step / 8
                x = round(mid + along * sin + across * cos)
                y = round(mid - along * cos + across * sin)
                if 0 <= x < SPRITE and 0 <= y < SPRITE:
                    sheet[turn * SPRITE + x, y] = 1
    return sheet


class Blip:
    """One plane on the scope. It only moves when the beam passes over it."""

    def __init__(self, sheet):
        self.palette = displayio.Palette(2)
        self.palette.make_transparent(0)
        self.palette[1] = 0
        self.tile = displayio.TileGrid(sheet, pixel_shader=self.palette,
                                       tile_width=SPRITE, tile_height=SPRITE)
        self.clear()

    def clear(self):
        self.tile.hidden = True
        self.hex = None
        self.plane = None    # what is painted now
        self.pending = None  # what the next pass of the beam will paint
        self.missed = 0
        self.age = 0.0
        self.trail = []
        self.x = self.y = 0


class RadarUI:
    def __init__(self, range_nm, sweep_seconds=10, progress=None):
        self.range_nm = range_nm
        self.sweep_seconds = sweep_seconds
        self.angle = 0.0
        self.featured = None
        self.route = None
        self._marks = {}
        self._flash = 0.0
        self._alert = 0.0
        self._offline = False
        self._shown = None

        self.root = displayio.Group()
        self._scope = displayio.Bitmap(SIZE, SIZE, FIRST + SLICES)
        self._colours = displayio.Palette(FIRST + SLICES)
        self._colours[0] = 0
        self._colours[GRID] = 0x0E5A2C
        self._colours[TRAIL] = 0x2BAF58
        self._glow = [self._glow_colour(i / SLICES) for i in range(SLICES)]
        self._paint_scope(progress)
        self.root.append(displayio.TileGrid(self._scope, pixel_shader=self._colours))

        sheet = plane_sprites()
        self.blips = [Blip(sheet) for _ in range(MAX_PLANES)]
        for blip in self.blips:
            self.root.append(blip.tile)
        self._tags = []
        for _ in range(MAX_TAGS):
            tag = self._label("", GREEN, 0, 0)
            tag.hidden = True
            self.root.append(tag)
            self._tags.append(tag)

        # Side panel, 13 characters wide
        self._big = self._label("RADAR", AMBER, 242, 12, 2)
        self._small = self._label("", AMBER, 242, 12)
        self._airline = self._label("", DIM, 242, 30)
        self._route = self._label("", GREEN, 242, 46, spacing=1.0)
        self._craft = self._label("", GREEN, 242, 90, spacing=1.0)
        self._facts = self._label("Waiting for\nfirst sweep", GREEN, 242, 130, spacing=1.05)
        self._status = self._label("", RED, 242, 186)
        self._foot = self._label("", DIM, 242, 206, spacing=1.0)
        for item in (self._big, self._small, self._airline, self._route,
                     self._craft, self._facts, self._status, self._foot):
            self.root.append(item)
        self._count = 0
        self._set_foot()
        self._recolour()

    @staticmethod
    def _label(text, colour, x, y, scale=1, spacing=1.0):
        return bitmap_label.Label(terminalio.FONT, text=text, color=colour,
                                  x=x, y=y, scale=scale, line_spacing=spacing)

    @staticmethod
    def _glow_colour(age):
        """Beam colour for a slice that was swept `age` of a turn ago."""
        if age < 1 / SLICES:
            return 0x9CFFB8
        level = max(0.0, 1 - age * 1.7) ** 2
        return (int(6 * level) << 16) | (int(10 + 120 * level) << 8) | int(4 + 44 * level)

    def _paint_scope(self, progress):
        scope = self._scope
        rings = [RADIUS * n / 4 for n in (1, 2, 3, 4)]
        per_radian = SLICES / (2 * math.pi)
        for y in range(SIZE):
            dy = MID - y
            for x in range(SIZE):
                dx = x - MID
                r = math.sqrt(dx * dx + dy * dy)
                if r > RADIUS + 0.5:
                    continue
                if dx == 0 or dy == 0 or min([abs(r - ring) for ring in rings]) < 0.5:
                    scope[x, y] = GRID
                else:
                    scope[x, y] = FIRST + int(math.atan2(dx, dy) * per_radian) % SLICES
            if progress and y % 24 == 0:
                progress(y / SIZE)

    def _recolour(self):
        head = int(self.angle * SLICES / 360) % SLICES
        colours, glow = self._colours, self._glow
        for i in range(SLICES):
            colours[FIRST + i] = glow[(head - i) % SLICES]

    # --- data in -----------------------------------------------------------

    def set_range(self, range_nm):
        self.range_nm = range_nm
        for blip in self.blips:
            self._erase_trail(blip)
            blip.clear()
        self.featured = None
        self._shown = None
        self._count = 0
        self._set_foot()

    def update(self, planes):
        """Hand over a fresh list of planes, nearest first."""
        planes = [p for p in planes if p["dist"] <= self.range_nm][:MAX_PLANES]
        waiting = {}
        for plane in planes:
            waiting[plane["hex"]] = plane
        for blip in self.blips:
            if blip.hex is None:
                continue
            plane = waiting.pop(blip.hex, None)
            if plane:
                blip.pending = plane
                blip.missed = 0
            else:
                blip.pending = None
                blip.missed += 1
        free = [b for b in self.blips if b.hex is None]
        # When full, planes that have gone make room for ones that are here.
        gone = [b for b in self.blips if b.hex is not None and b.missed]
        for plane in waiting.values():
            if free:
                blip = free.pop()
            else:
                blip = gone.pop()
                self._erase_trail(blip)
                blip.clear()
            blip.hex = plane["hex"]
            blip.pending = plane
        self._count = len(planes)
        self._set_foot()
        self.featured = core.pick_featured(planes)
        self._show_panel()

    def set_route(self, route):
        self.route = route
        self._shown = None
        self._show_panel()

    def set_offline(self, offline):
        self._offline = offline

    def overhead(self):
        """Flash the panel for a few seconds."""
        self._alert = 6.0

    # --- animation ---------------------------------------------------------

    def tick(self, seconds):
        """Advance the picture. Returns True each time the beam passes north."""
        seconds = min(seconds, 0.25)  # after a stall, carry on rather than jump
        before = self.angle
        after = before + 360 * seconds / self.sweep_seconds
        self.angle = after % 360
        self._recolour()
        for blip in self.blips:
            if blip.hex is None:
                continue
            blip.age += seconds
            if blip.pending and core.swept(before, after, blip.pending["bearing"]):
                self._paint(blip)
            elif blip.missed > 1 and (blip.plane is None or core.swept(
                    before, after, blip.plane["bearing"])):
                self._erase_trail(blip)
                blip.clear()
                continue
            if blip.plane:
                level = max(0.35, 1 - 0.7 * blip.age / self.sweep_seconds)
                blip.palette[1] = shade(self._colour_of(blip.plane), level)
        self._place_tags()
        self._flash = (self._flash + seconds) % 1.0
        self._alert = max(0.0, self._alert - seconds)
        self._show_status()
        return after >= 360

    def _colour_of(self, plane):
        if plane["emergency"]:
            return RED
        if self.featured and plane["hex"] == self.featured["hex"]:
            return AMBER
        return GREEN

    def _paint(self, blip):
        plane = blip.pending
        blip.pending = None
        if blip.plane:
            self._mark(blip.x, blip.y)
            blip.trail.append((blip.x, blip.y))
            if len(blip.trail) > TRAIL_LENGTH:
                self._unmark(*blip.trail.pop(0))
        blip.plane = plane
        blip.age = 0.0
        blip.x = round(MID + plane["east"] / self.range_nm * RADIUS)
        blip.y = round(MID - plane["north"] / self.range_nm * RADIUS)
        blip.tile.x = blip.x - SPRITE // 2
        blip.tile.y = blip.y - SPRITE // 2
        blip.tile[0] = int(plane["track"] * HEADINGS / 360 + 0.5) % HEADINGS
        blip.tile.hidden = False

    def _mark(self, x, y):
        """Leave a trail dot, remembering what was underneath."""
        under, count = self._marks.get((x, y), (None, 0))
        if not count:
            under = self._scope[x, y]
            self._scope[x, y] = TRAIL
        self._marks[(x, y)] = (under, count + 1)

    def _unmark(self, x, y):
        under, count = self._marks[(x, y)]
        if count > 1:
            self._marks[(x, y)] = (under, count - 1)
        else:
            self._scope[x, y] = under
            del self._marks[(x, y)]

    def _erase_trail(self, blip):
        for x, y in blip.trail:
            self._unmark(x, y)
        blip.trail = []

    def _place_tags(self):
        """Name the featured plane and the nearest others that fit."""
        shown = [b for b in self.blips if b.plane]
        shown.sort(key=lambda b: (self._colour_of(b.plane) == GREEN, b.plane["dist"]))
        boxes = []
        used = 0
        for blip in shown:
            if used == MAX_TAGS:
                break
            text = core.name_of(blip.plane)[:7]
            wide = len(text) * 6
            x = blip.x + 8
            if x + wide > SIZE:
                x = blip.x - 8 - wide
            y = max(6, min(HEIGHT - 7, blip.y))
            if any([x < bx + bw + 2 and bx < x + wide + 2 and abs(y - by) < 11
                    for bx, by, bw in boxes]):
                continue
            boxes.append((x, y, wide))
            tag = self._tags[used]
            used += 1
            if tag.text != text:
                tag.text = text
            colour = self._colour_of(blip.plane)
            if tag.color != colour:
                tag.color = colour
            if tag.x != x:
                tag.x = x
            if tag.y != y:
                tag.y = y
            tag.hidden = False
        for tag in self._tags[used:]:
            tag.hidden = True

    # --- side panel --------------------------------------------------------

    def _show_panel(self):
        plane = self.featured
        if plane is None:
            key = ("empty",)
        else:
            key = (plane["hex"], plane["alt"], plane["speed"], plane["bearing"], plane["call"])
        if key == self._shown:
            return
        self._shown = key
        if plane is None:
            self._set_name("RADAR", GREEN)
            self._airline.text = ""
            self._route.text = ""
            self._craft.text = ""
            self._facts.text = "Clear skies"
            return
        route = self.route
        self._set_name(core.name_of(plane, route), RED if plane["emergency"] else AMBER)
        self._airline.text = (route["airline"] if route else plane["call"] and plane["reg"])[:13]
        if route and route["from"] and route["to"]:
            self._route.text = route["from"][:13] + "\n to\n" + route["to"][:13]
        else:
            self._route.text = ""
        self._craft.text = "\n".join(core.wrap(core.aircraft_text(plane), 13, 2))
        speed = "" if plane["speed"] is None else "%dkt\n" % plane["speed"]
        self._facts.text = "%s\n%s%.1fnm %s" % (
            core.altitude_text(plane)[:13], speed, plane["dist"], core.compass(plane["bearing"]))

    def _set_name(self, name, colour):
        big = len(name) <= 6
        self._big.text = name if big else ""
        self._small.text = "" if big else name[:13]
        self._big.color = self._small.color = colour

    def _show_status(self):
        plane = self.featured
        if self._offline:
            text = "NO SIGNAL"
        elif plane and plane["emergency"]:
            text = "EMERGENCY"
        elif self._alert:
            text = "OVERHEAD"
        elif plane and plane["military"]:
            text = "MILITARY"
        else:
            text = ""
        if text and text != "MILITARY" and self._flash > 0.6:
            text = ""
        if self._status.text != text:
            self._status.text = text

    def _set_foot(self):
        kind = "nearest" if self._count == MAX_PLANES else "in range"
        self._foot.text = "%d %s\n%dnm radius\nadsb.fi" % (self._count, kind, self.range_nm)
