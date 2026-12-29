"""Runs the real radar drawing code on a computer and saves what it shows.

    python tools/preview.py recording_dir out.png [--gif out.gif]

recording_dir holds adsb.fi replies saved as <unix time>.json.
Needs: pip install adafruit-blinka-displayio adafruit-circuitpython-display-text pillow
"""

import argparse
import json
import os
import pathlib
import sys

os.environ.setdefault("BLINKA_OS_AGNOSTIC", "1")
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "device"))

import displayio
from PIL import Image

import radar_core as core
import radar_ui


group_scale = displayio.Group.scale.fget  # Label hides this behind its own


def compose(group, image, ox=0, oy=0, scale=1):
    if group.hidden:
        return
    ox += group.x * scale
    oy += group.y * scale
    scale *= group_scale(group)
    for item in group:
        if isinstance(item, displayio.Group):
            compose(item, image, ox, oy, scale)
        elif not item.hidden:
            draw_tile(item, image, ox, oy, scale)


def draw_tile(tile, image, ox, oy, scale):
    bitmap, palette = tile.bitmap, tile.pixel_shader
    columns = bitmap.width // tile.tile_width
    pixels = image.load()
    for ty in range(tile.height):
        for tx in range(tile.width):
            index = tile[tx, ty]
            sx = index % columns * tile.tile_width
            sy = index // columns * tile.tile_height
            for y in range(tile.tile_height):
                for x in range(tile.tile_width):
                    value = bitmap[sx + x, sy + y]
                    if palette.is_transparent(value):
                        continue
                    colour = palette[value]
                    if not isinstance(colour, int):
                        colour = int.from_bytes(bytes(colour), "big")
                    # RGB565, as sent to the TV
                    rgb = (colour >> 16 & 0xF8, colour >> 8 & 0xFC, colour & 0xF8)
                    left = ox + (tile.x + tx * tile.tile_width + x) * scale
                    top = oy + (tile.y + ty * tile.tile_height + y) * scale
                    for py in range(top, top + scale):
                        for px in range(left, left + scale):
                            if 0 <= px < image.width and 0 <= py < image.height:
                                pixels[px, py] = rgb


def snapshot(ui):
    image = Image.new("RGB", (radar_ui.WIDTH, radar_ui.HEIGHT))
    compose(ui.root, image)
    return image


def load(path, lat, lon):
    stream = core.AircraftStream()
    data = pathlib.Path(path).read_bytes()
    planes = []
    for start in range(0, len(data), 1024):
        for item in stream.feed(data[start:start + 1024]):
            plane = core.make_plane(item, lat, lon)
            if plane:
                core.keep_nearest(planes, plane, radar_ui.MAX_PLANES)
    assert stream.complete, path
    return planes


def main():
    args = argparse.ArgumentParser()
    args.add_argument("recording")
    args.add_argument("png")
    args.add_argument("--gif")
    args.add_argument("--lat", type=float, default=51.47)
    args.add_argument("--lon", type=float, default=-0.45)
    args.add_argument("--range", type=int, default=20)
    args.add_argument("--turns", type=int, default=5)
    args.add_argument("--routes", help="JSON of callsign to adsbdb reply")
    args = args.parse_args()
    routes = json.loads(pathlib.Path(args.routes).read_text()) if args.routes else {}
    files = [f for f in sorted(pathlib.Path(args.recording).glob("*.json"))
             if f.stat().st_size][:args.turns]
    ui = radar_ui.RadarUI(args.range)
    frames = []
    for number, path in enumerate(files):
        ui.update(load(path, args.lat, args.lon))
        call = ui.featured and ui.featured["call"]
        ui.set_route(core.parse_route(routes[call], ui.featured, args.lat, args.lon)
                     if call in routes else None)
        for _ in range(100 if number < len(files) - 1 else 85):
            ui.tick(0.1)
            if args.gif and number >= len(files) - 2 and _ % 2 == 0:
                frames.append(snapshot(ui).resize((640, 480), Image.NEAREST))
    snapshot(ui).resize((960, 720), Image.NEAREST).save(args.png)
    if args.gif:
        frames[0].save(args.gif, save_all=True, append_images=frames[1:], duration=200, loop=0)


if __name__ == "__main__":
    main()
