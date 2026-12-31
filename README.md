# LED box

Turns the Waveshare [Pico-Clock-Green](https://www.waveshare.com/wiki/Pico-Clock-Green)
into a small scrolling display: news headlines, the weather, messages from your
phone, a timer, moving pictures, and still a clock. Written in MicroPython for the **Pico 2 W**; a Pico W
should work too, and boards without Wi-Fi can be fed over USB.

> Not yet run on a real box. It has been tested in MicroPython on a computer, in the
> simulator below, and (the Pico 2 story firmware) in an emulator of the Pico 2.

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

## Pictures

Ten slow, glowing pictures that melt out of the time and then form it again: `sand`,
`fireworks`, `sea`, `helix`, `fire`, `planet`, `aurora`, `rain`, `lava` and `warp`. Two of
them turn up in each rotation. To stay on them, choose `art` with the top button; the middle
button goes to the next one. `{"art": "sea"}` stays on one picture and `{"art": ""}` plays
them all.

If your `config.py` sets `ROTATION`, add `"art"` to it. To make your own picture, see
`ledbox/scenes.py`.

## Stories

The box can hold a small language model that makes up endless children's stories, a few
letters at a time, as they scroll past. It runs on the Pico itself, with no Wi-Fi or cloud.
The stories are simple and often nonsense.

It is compiled code, so it needs its own firmware in place of steps 1 and 3 above. That
firmware contains everything, including the box's code:

```
native/build.sh path/to/micropython RPI_PICO2      # or RPI_PICO2_W
```

Copy the resulting `out/ledbox-RPI_PICO2.uf2` onto the BOOTSEL drive. `config.py` is still
copied with `mpremote`. An older `main.py` or `ledbox` folder left on the board can get in
the way, so remove those first.

- The warmer the room, the wilder the writing. In the dark, stories begin at night.
- `{"story": "One day, a robot named Finlay"}` starts one with your words.
- The Move light flickers with each new piece of a word.

Press the middle button during a story to look inside the model, slowed down enough to
follow. Press again to go back to reading.

1. **A scan** of the model as it picks its next word. Each of its five layers washes over
   the one before. A dot is one neuron blended with its neighbours, and neurons that tend to
   fire together sit together. 154 of the 172 in each layer are shown.
2. **The words it nearly picked** roll past dimly: those with at least a 10% chance.
3. **The word it did pick** lights up.

| | |
| --- | --- |
| Model | [stories260K](https://huggingface.co/karpathy/tinyllamas) by Andrej Karpathy (MIT), 264,128 weights, trained on [TinyStories](https://huggingface.co/datasets/roneneldan/TinyStories) |
| Size | 280 KB of flash at 8 bits a weight, and about 195 KB of RAM |
| Work | 1.6 to 2.2 million instructions per word piece, averaged over two stories in an emulator |
| Speed | **Not measured on a real Pico.** Estimated at 25 to 50 word pieces a second; the display needs about 1 |

`native/llm/engine.c` does the thinking, `ledbox/story.py` shows it, and
`tools/llm/convert.py` makes the model file. `tools/llm/layout.py` decides which dot is
which neuron.

## Buttons

| Button | Press | Hold |
| --- | --- | --- |
| Top | Next mode | Back to rotating |
| Middle | Next picture; watch the story being thought up; skip a headline; start or pause the timer | New story; reset the timer |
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
| `"mode": "news"` | Stays on `clock`, `art`, `news`, `weather`, `message`, `story` or `timer`; `auto` rotates |
| `"timer": 10` | Starts a timer, in minutes |
| `"art": "sea"` | Stays on a picture; `""` plays them all |
| `"brain": true` | Watches the storyteller think; `false` goes back to the story |
| `"story": "words"` | Starts a story with those words, or `""` for any |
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
pip install ziglang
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
| `ledbox/display.py`, `font.py` | Drawing, with 8 brightness levels a dot, and text |
| `ledbox/modes.py` | What it can show |
| `ledbox/scenes.py` | The moving pictures |
| `ledbox/box.py` | Rotation, buttons, commands |
| `ledbox/net.py`, `feeds.py`, `web.py`, `usb.py` | Fetching data and taking commands |
| `ledbox/settings.py` | Every setting; override them in `config.py` |

## Tests

```
micropython tests/test_box.py
python3 tests/test_driver.py
micropython tests/test_story.py   # needs a build with the story model; the file says how
```

Weather by [Open-Meteo](https://open-meteo.com/) (free for non-commercial use). News from
the BBC's RSS feed by default.
