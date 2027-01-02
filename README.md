# LED box

Turns the Waveshare [Pico-Clock-Green](https://www.waveshare.com/wiki/Pico-Clock-Green)
into a small scrolling display: news headlines, the weather, messages from your
phone, a timer, moving pictures, an artwork you play with your hand, and still a clock. Written in MicroPython for the **Pico 2 W**; a Pico W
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
   mpremote cp -r ledbox main.py launcher.py config.py :
   mpremote reset
   ```

The box joins your Wi-Fi and scrolls its address. Open that on your phone
(usually <http://ledbox.local>) to send messages, start timers and choose what it shows.

## The clock

The time is the main thing it shows. Light is always moving through the digits, in one of six ways
that changes each minute. The weather outside happens to them too: rain runs down them, snow piles
up on top, mist drifts across, and wind blows specks past. In the last 5 seconds of a minute, the
digits that are about to change tremble, throb or draw in specks, or a fuse burns along the bottom.

**Just the clock:** press the top button until it says `clock`, or choose "just the clock" on the
control page. Then it's only the time and its animations: no temperature, news, pictures or notices
about Wi-Fi and updates. Messages you send still show, and so does the timer. It stays that way after
a restart. Hold the top button to go back.

**Clock and visits:** otherwise, the clock has about two and a half minutes at a time, and something
else from `ROTATION` has a short turn in between. Visits start soon after the minute changes, so most
are over before it changes again. `CLOCK_SECONDS` in `config.py` makes the clock's turns longer or shorter.

Every time the minute changes, the old time turns into the new one in a different way: eaten by a
snake, sucked into a black hole, towed off by a steam train. There are 29, in a shuffled order, and
each waits for at least 25 others before it comes round again. If the minute changed while something
else was showing, it plays when the clock is next on. The middle button plays one now.

To make your own, see `ledbox/changes.py`, or `ledbox/alive.py` for the rest of the minute.

### Mega, and the other faces

Everything above is the `living` clock. `mega`, which it starts on, goes round that and 21 more: a
different one each minute, in a shuffled order, each turning into the next in one of those 29 ways.
Hold the middle button while the time is showing to go between `mega` and `living`. To stay on one
face, choose it on the control page. The box remembers your choice after a restart.

| Face | What it does | Middle button |
| --- | --- | --- |
| `mega` | All of these, one a minute | Goes on to another |
| `living` | All of the above. The only one with weather | Plays a change |
| `melt` | The digits melt into a puddle, then grow back out of it | Melts them |
| `blast` | They blow up, the bits rain down, and then fly back together | Blows them up |
| `tetris` | One digit at a time clears, and is stacked up again from falling pieces | Does them all |
| `snake` | The old phone game, played round the outside of the time | Makes it longer |
| `bricks` | A ball knocks bricks out of the digits, and they grow back | Adds a ball, up to 4 |
| `dance` | The digits nod along to a beat | Doubles the beat |
| `pong` | A game with the time as the score. Every minute, someone misses | Adds a second ball |
| `drums` | Numbers on drums that creep, then roll into place | Spins them |
| `studio` | A line of light goes round the edge once a minute, a step each second | Sends a light round |
| `alarm` | An 80s clock radio, with the unlit segments just showing | Tests the segments |
| `radar` | A hand sweeps round, lighting up the time and bringing in each new one | Adds blips |
| `lighthouse` | A wide beam swings across in the dark | |
| `scanner` | A light goes from side to side, leaving a trail | |
| `sonar` | A ping spreads out from the middle, and the time echoes | |
| `cycles` | Two light cycles go round the time until one crashes | Crashes one |
| `pinball` | A ball pings about, and each digit flashes when it's hit | Adds a ball, up to 4 |
| `scope` | The time flattens into a wave, which bends into the time again | Does it now |
| `etch` | One line draws the time, then it's shaken until it's gone | Does it now |
| `printer` | A print head goes to and fro, printing the time a row at a time | Does it now |
| `laser` | A laser cuts the time out of a metal plate | Does it now |
| `magnet` | Iron filings crawl about, then snap into the time | Does it now |

To make your own, see `ledbox/faces.py`.

## Pictures

Ten slow, glowing pictures that melt out of the time and then form it again: `sand`,
`fireworks`, `sea`, `helix`, `fire`, `planet`, `aurora`, `rain`, `lava` and `warp`. Two of
them turn up in each rotation. To stay on them, choose `art` with the top button; the middle
button goes to the next one. `{"art": "sea"}` stays on one picture and `{"art": ""}` plays
them all.

If your `config.py` sets `ROTATION`, add `"art"` to it. To make your own picture, see
`ledbox/scenes.py`.

## Put Out the Light

An artwork, and a clock that won't tell you the time. Soft glows drift about, and only the dark
makes them into a time. Choose `dark` with the top button or the control page. It also takes a turn
in the rotation, unless your `config.py` sets `ROTATION` without it.

The light sensor looks out of the right-hand end of the case, above the USB socket, and that is all
you play it with:

| You | The lights |
| --- | --- |
| Bring a hand near that end | Lean over to meet it, and brighten |
| Wave | Stir, and swirl faster |
| Cover it | Rush together as the time, and light up the day |
| Let go | Fly off. The longer you held them, the harder they go |
| Shine a torch at it | Shrink away from it |
| Turn off every light in the room | Tell you the time until there is light again |
| Leave them alone | Drift over to the sensor now and then, to ask |

It measures the room for itself and follows it through the day. Anything that shades it for more
than a minute and a half counts as the room, not a hand. The middle button puts out the light
for six seconds, if you'd rather press something.

If a hand does too much or too little in your room, change `HAND`, `COVER` and `UNCOVER` in
`ledbox/dark.py`. `"darkness"` in `http://ledbox.local/api` is what the sensor says now, from 0 to 65535.

## The ghost layer

Eyes see a calm glow. A phone's camera sees ghosts, words and the time hidden inside it. Choose
`ghost` with the top button or the control page, which is also where you give it words to hide.
Short ones are easiest to read. It isn't in the rotation until you add `"ghost"` to `ROTATION`.

The display swaps between two pictures about 120 times a second. One lights only the hidden shape, and
the other only what's around it, so together they are a plain glow. To catch them apart:

- **Film in slow motion** (240 a second), then pause the clip. This should work on most phones.
  Played back without pausing, the clip may flicker quickly.
- **Or use ordinary video** with a shutter of 1/200 or faster. The shapes drift in and out every
  two seconds. Many phones only let you set the shutter in a "Pro" mode or another camera app.
- **Stand back a little.** Up close, the words break into stripes, because a phone reads its
  picture from top to bottom.

- **Tune the flicker to your phone** on the control page. Near 120 Hz (125 if it films at 25 or 50
  pictures a second), nudge it until the shape stands still or drifts slowly. If it stops where
  there's nothing to see, nudge it away and back.

You may catch a glimpse without a camera if your eyes dart across it. If you are sensitive to
flickering light, leave this mode and its clips alone.

**Not tried on a real box or phone yet.** The driver was timed on an emulated Pico, and the phone
is a model: see `ghost.html` in the simulator.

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
copied with `mpremote`. An older `main.py`, `launcher.py` or `ledbox` folder left on the board can get in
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
| Middle | Play with the clock; next picture; put out the light; next hidden thing; watch the story being thought up; skip a headline; start or pause the timer | Mega or living clock; new story; reset the timer |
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
| `"mode": "news"` | Stays on `clock`, `art`, `dark`, `ghost`, `news`, `weather`, `message`, `story` or `timer`; `auto` rotates |
| `"face": "snake"` | Changes the clock to `mega`, or stays on one of its faces |
| `"timer": 10` | Starts a timer, in minutes |
| `"art": "sea"` | Stays on a picture; `""` plays them all |
| `"ghost": "boo"` | Hides words for a camera to find; `""` goes back to its own |
| `"ghost_hz": 120` | How many times a second the ghost layer flickers, 100 to 250. It starts at 120.5 |
| `"brain": true` | Watches the storyteller think; `false` goes back to the story |
| `"story": "words"` | Starts a story with those words, or `""` for any |
| `"brightness": 2` | 0 to 3, or `auto` |

There is no password: anyone on your Wi-Fi can use it. The box doesn't check the
identity of the sites it reads, so treat what it shows as a convenience.

There are also some easter eggs. Certain one-word messages do more than scroll, and some
dates and times are special. Spoilers are in `ledbox/eggs.py`.

## Updates over Wi-Fi

Every 5 minutes or less the box looks at the `ledbox` folder on this repository's `main` branch. When it
changes, the box downloads it, checks every file, and restarts into it. So merging to `main`
is all it takes to update the box. The control page shows how that's going and has a
**Check now** button.

A new version is on trial at first. If it crashes, has trouble with the display, or can't reach
GitHub within 15 minutes, the box goes back to the version before and waits for the next one.

- After new firmware goes on over USB, the box waits for the next change on `main`, in case
  the firmware is ahead of it. **Check now** installs what is there straight away.
- Changes to the story model, `launcher.py`, `main.py` or MicroPython still need new firmware
  over USB.
- Code from an update has to be loaded into memory, unlike the built-in code. To save room, the
  box uses the built-in copy of any file an update didn't change.
- `UPDATE_REPO` and `UPDATE_BRANCH` in `config.py` choose where updates come from. Set
  `UPDATE_REPO = ""` to turn them off. Anyone who can change that branch can run code on
  the box.
- If you copied the files with `mpremote` instead of using the firmware, run
  `mpremote rm updates.json` after copying newer ones, or the box keeps using its last update.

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

`gallery.html` there is Put Out the Light in a gallery, with a hand to play it with. `ghost.html` is
the ghost layer, with a phone to film it with. `changes.html` plays every way the minute changes, and `clock.html` is the
clock in all weathers. `faces.html` is the clock's faces.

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
| `ledbox/hw.py` | Pins, LED refresh, clock chip. Only this and `stream.py` touch hardware |
| `ledbox/stream.py` | Sending rows of LEDs with PIO and DMA, for the ghost layer |
| `ledbox/display.py`, `font.py` | Drawing, with 8 brightness levels a dot, and text |
| `ledbox/modes.py` | What it can show |
| `ledbox/alive.py` | Light, weather and build-ups in the digits between changes |
| `ledbox/faces.py`, `faces2.py` to `faces4.py`, `mega.py` | The clock's other faces |
| `ledbox/changes.py`, `changes2.py` | How the clock changes each minute |
| `ledbox/scenes.py` | The moving pictures |
| `ledbox/dark.py` | Put Out the Light: reading a hand from the light sensor, and moving the lights |
| `ledbox/ghost.py` | The ghost layer: what's hidden, and hiding it |
| `ledbox/box.py` | Rotation, buttons, commands |
| `launcher.py`, `ledbox/update.py` | Choosing which version to run, and fetching new ones |
| `ledbox/net.py`, `feeds.py`, `web.py`, `usb.py` | Fetching data and taking commands |
| `ledbox/settings.py` | Every setting; override them in `config.py` |

## Tests

```
micropython tests/test_box.py
micropython tests/test_update.py
python3 tests/test_driver.py
micropython tests/test_story.py   # needs a build with the story model; the file says how
```

Weather by [Open-Meteo](https://open-meteo.com/) (free for non-commercial use). News from
the BBC's RSS feed by default.
