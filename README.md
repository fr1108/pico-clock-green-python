# LED box

Turns the Waveshare [Pico-Clock-Green](https://www.waveshare.com/wiki/Pico-Clock-Green)
into a small scrolling display: news headlines, the weather, messages from your
phone, a timer, and still a clock. Written in MicroPython for the **Pico 2 W**; a Pico W
should work too, and boards without Wi-Fi can be fed over USB.

> Not yet run on a real box. It has been tested in MicroPython on a computer and in
> the simulator below.

## Set up

1. Download MicroPython for your board: [Pico 2 W](https://micropython.org/download/RPI_PICO2_W/),
   [Pico 2](https://micropython.org/download/RPI_PICO2/), [Pico W](https://micropython.org/download/RPI_PICO_W/)
   or [Pico](https://micropython.org/download/RPI_PICO/). Hold BOOTSEL while plugging the board in, then
   copy the `.uf2` file onto the drive that appears. Tested with version 1.29.
2. Copy `config_example.py` to `config.py` and fill in your Wi-Fi and town.
3. Copy everything to the box:

   ```
   pip install mpremote
   mpremote cp -r ledbox main.py config.py :
   mpremote reset
   ```

The box joins your Wi-Fi and scrolls its address. Open that on your phone
(usually <http://ledbox.local>) to send messages, start timers and choose what it shows.

## Buttons

| Button | Press | Hold |
| --- | --- | --- |
| Top | Next mode | Back to rotating |
| Middle | Skip a headline; start or pause the timer | Reset the timer |
| Bottom | Brightness; timer length before it starts | A surprise |

## Send it things

Anything on your network can post to the box, such as a phone shortcut or a script:

```
curl http://ledbox.local/api -H 'Content-Type: application/json' -d '{"say": "Dinner!", "beep": true}'
```

| Command | Effect |
| --- | --- |
| `"say": "text"` | Interrupts and scrolls it. Add `"times": 3` or `"beep": true` |
| `"message": "text"` | Keeps it in the rotation |
| `"mode": "news"` | Stays on `clock`, `news`, `weather`, `message` or `timer`; `auto` rotates |
| `"timer": 10` | Starts a timer, in minutes |
| `"brightness": 2` | 0 to 3, or `auto` |

There is no password: anyone on your Wi-Fi can use it. The box doesn't check the
identity of the sites it reads, so treat what it shows as a convenience.

There are also some easter eggs. Certain one-word messages do more than scroll, and some
dates and times are special. Spoilers are in `ledbox/eggs.py`.

## Without Wi-Fi

Leave the box plugged into a computer and run the companion, which sends news, weather
and the time over USB:

```
pip install pyserial
python tools/companion.py
```

## Simulator

Runs the same code in a browser:

```
python tools/simulator/build.py out
python -m http.server -d out
```

## Adding a mode

Write a class in `ledbox/modes.py` with a `name` and a `show`, and add it to `MODES`:

```python
class Hello(Mode):
    name = "hello"

    async def show(self, box):
        await box.display.scroll(render("Hello!"))
```

| File | Job |
| --- | --- |
| `ledbox/hw.py` | Pins, LED refresh, clock chip. The only file that touches hardware |
| `ledbox/display.py`, `font.py` | Drawing and text |
| `ledbox/modes.py` | What it can show |
| `ledbox/box.py` | Rotation, buttons, commands |
| `ledbox/net.py`, `feeds.py`, `web.py`, `usb.py` | Fetching data and taking commands |
| `ledbox/settings.py` | Every setting; override them in `config.py` |

## Tests

```
micropython tests/test_box.py
python3 tests/test_driver.py
```

Weather by [Open-Meteo](https://open-meteo.com/) (free for non-commercial use). News from
the BBC's RSS feed by default.
