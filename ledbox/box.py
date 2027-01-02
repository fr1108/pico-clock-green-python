"""The box itself: decides what is on screen, and handles buttons and commands."""
import asyncio
import gc
import json
import time

from . import eggs, ghost, mega, scenes
from .display import WIDTH, Display
from .font import render
from .modes import MODES

BRIGHTNESS = (0.01, 0.08, 0.3, 1.0)
AUTO = "auto"
STATE_FILE = "state.json"
HOLD_MS = 600


class Box:
    def __init__(self, hw, settings):
        self.hw = hw
        self.settings = settings
        self.display = Display(hw, settings.SCROLL_SPEED)
        self.modes = {m.name: m() for m in MODES}
        self.timer = self.modes["timer"]
        self.news = []  # (source, headline)
        self.weather = None
        self.pinned = None  # a mode name, or None to rotate
        self.brightness = AUTO
        self.power = 1.0  # the brightness in use, 0 to 1
        self.current = None
        self._rotation = 0
        self._home = False  # whether the clock has just had its turn
        self._empty = 0  # how many in a row had nothing to show
        self._alerts = []
        self._alerting = False
        self._title = None  # the name of a mode just chosen with the button
        self._task = None
        self.paused = False
        self.problem = None  # the last thing that went wrong on screen
        self.update_text = "Updates come over Wi-Fi"
        self.update_asked = False
        self._load()
        self._saved = self.pinned

    # Saved state

    def _load(self):
        state = {}
        try:
            with open(STATE_FILE) as f:
                state = json.load(f)
        except (OSError, ValueError):
            pass
        self.message = state.get("message", "")
        self.secret = state.get("secret", "")  # words to hide in the ghost mode
        self.ghost_hz = state.get("ghost_hz", ghost.USUAL)  # the flicker that hides them
        self.utc_offset = state.get("utc_offset")
        mode = state.get("mode")
        self.pinned = mode if mode in self.modes else None
        face = state.get("face")
        self.face = face if face in mega.NAMES else mega.USUAL  # how the clock looks

    def _save(self):
        with open(STATE_FILE, "w") as f:
            json.dump({
                "message": self.message, "secret": self.secret, "ghost_hz": self.ghost_hz,
                "utc_offset": self.utc_offset, "mode": self._saved,
                "face": self.face,
            }, f)

    def _remember(self):
        """Save the mode that's been picked, for after a restart. Not the timer, which won't be running."""
        if self.pinned != self._saved and self.pinned != "timer":
            self._saved = self.pinned
            self._save()

    def set_utc_offset(self, seconds):
        if seconds != self.utc_offset:
            self.utc_offset = seconds
            self._save()

    # Choosing what to show

    def restart(self):
        """Drop whatever is on screen and choose again."""
        if self._task:
            self._task.cancel()

    def pick(self, name):
        """Stay on one mode, or rotate if `name` is None."""
        self.pinned = name
        self.restart()

    def wear(self, face):
        """Choose how the clock looks, and show it."""
        if face != self.face:
            self.face = face
            self._save()
        if self.pinned not in (None, "clock") or "clock" not in self.settings.ROTATION:
            self.pick("clock")
        elif self.current != "clock":
            self._home = False  # the clock is next
            self.restart()

    def alert(self, text, times=1, beep=False):
        """Interrupt with `text`, then carry on. Alerts queue behind each other."""
        if len(self._alerts) < 10:
            self._alerts.append((text, times, beep))
        if not self._alerting:
            self.restart()

    def notice(self, text):
        """An alert about the box itself, which can be missed if only the clock is wanted."""
        if self.pinned != "clock":
            self.alert(text)

    async def pause(self, text):
        """Show `text` without moving, and leave the processor free, until resume()."""
        if not self.paused:
            self.paused = True
            self.restart()
            await asyncio.sleep_ms(50)  # for what was on screen to stop
        self.display.centre(render(text, narrow=True))

    def resume(self):
        self.paused = False

    def next_mode(self):
        names = [None] + [m.name for m in MODES]
        name = names[(names.index(self.pinned) + 1) % len(names)]
        self._title = name or "auto"
        self.pick(name)

    async def _alert(self, text, times, beep):
        if beep:
            try:
                for _ in range(3):
                    self.hw.buzzer(True)
                    await asyncio.sleep_ms(150)
                    self.hw.buzzer(False)
                    await asyncio.sleep_ms(100)
            finally:
                self.hw.buzzer(False)
        egg = eggs.find(text)
        if egg:
            await egg(self)
            return
        columns = render(text)
        for _ in range(times):
            await self.display.scroll(columns)

    async def _show_title(self, text):
        columns = render(text)
        if len(columns) > WIDTH:
            columns = render(text, narrow=True)
        await self.display.title(columns)

    def _next(self):
        """The clock, then something else, then the clock again, if the clock is in the rotation."""
        rotation = self.settings.ROTATION
        others = [n for n in rotation if n != "clock"]
        if not others or not self._home and "clock" in rotation:
            self._home = True
            return "clock"
        self._home = False
        name = others[self._rotation % len(others)]
        self._rotation = (self._rotation + 1) % len(others)
        return name

    async def _turn(self):
        if self._title:
            title, self._title = self._title, None
            self._alerting = True  # so that alerts wait for it
            try:
                await self._show_title(title)
            finally:
                self._alerting = False
            return
        if self._alerts:
            self._alerting = True
            try:
                await self._alert(*self._alerts.pop(0))
            finally:
                self._alerting = False
            return
        name = self.pinned
        if name is None:
            name = self._next()
        self.current = name
        mode = self.modes[name]
        shown = await mode.show(self)
        self._empty = self._empty + 1 if shown is False else 0
        if shown is False and not self.pinned and self._empty < len(self.settings.ROTATION):
            self._home = True  # go straight on to another
        elif shown is False and mode.empty and self.pinned:
            await self.display.scroll(render(mode.empty))

    async def _show_forever(self):
        while True:
            while self.paused:
                await asyncio.sleep_ms(100)
            for light in ("C", "AM", "PM"):
                self.display.light(light, False)
            self._task = asyncio.create_task(self._turn())
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            except Exception as e:
                self.problem = repr(e)
                print("Display error:", self.problem)
                await asyncio.sleep(1)
            await asyncio.sleep_ms(20)

    # Commands, shared by the web page and USB

    def command(self, c):
        """Carry out a dict such as {"say": "Tea's ready"}. Raises ValueError if it's wrong."""
        if not isinstance(c, dict):
            raise ValueError("expected an object")
        for key in c:
            if key not in ("say", "times", "beep", "message", "mode", "brightness",
                           "timer", "news", "weather", "time", "story", "brain", "art",
                           "ghost", "ghost_hz", "update", "face"):
                raise ValueError("unknown command: %s" % key)
        if "mode" in c and c["mode"] != AUTO and c["mode"] not in self.modes:
            raise ValueError("unknown mode")
        if "brightness" in c and c["brightness"] not in (AUTO, 0, 1, 2, 3):
            raise ValueError("brightness is 0 to 3, or auto")
        if "timer" in c and not (isinstance(c["timer"], int) and 1 <= c["timer"] <= 99):
            raise ValueError("timer is 1 to 99 minutes")
        if "story" in c and not isinstance(c["story"], str):
            raise ValueError("story is the opening words")
        if "brain" in c and not isinstance(c["brain"], bool):
            raise ValueError("brain is true or false")
        if "art" in c and c["art"] not in scenes.NAMES + [""]:
            raise ValueError("no such picture")
        if "face" in c and c["face"] not in mega.NAMES:
            raise ValueError("no such clock")
        if "ghost" in c and not isinstance(c["ghost"], str):
            raise ValueError("ghost is the words to hide")
        hz = c.get("ghost_hz", ghost.USUAL)
        if isinstance(hz, bool) or not isinstance(hz, (int, float)) or not ghost.SLOWEST <= hz <= ghost.FASTEST:
            raise ValueError("ghost_hz is %d to %d" % (ghost.SLOWEST, ghost.FASTEST))

        if c.get("update"):  # look for a new version now
            self.update_asked = True
        if "news" in c:
            self.news = [(str(s), str(t)) for s, t in c["news"]][:50]
        if "weather" in c:
            self.weather = c["weather"]
        if "time" in c:  # local time, as [year, month, day, hour, minute, second]
            y, mo, d, h, m, s = c["time"]
            self.hw.set_clock(time.mktime((y, mo, d, h, m, s, 0, 0)))
        if "message" in c:
            self.message = str(c["message"])[:500]
            self._save()
        if "brightness" in c:
            self.brightness = c["brightness"]
        if "timer" in c:
            self.timer.set(c["timer"])
            self.timer.start()
            self.pick("timer")
        if "story" in c:  # opening words, or "" for the box to choose
            self.modes["story"].tell(c["story"][:200] or None)
            self.pick("story")
        if "brain" in c:  # watch the storyteller think, or go back to reading
            self.modes["story"].look(c["brain"])
            if self.pinned != "story":
                self.pick("story")
        if "art" in c:  # stay on one picture, or "" to go round them all
            self.modes["art"].choose(c["art"])
            self.pick("art")
        if "ghost_hz" in c:  # takes effect without starting the mode again
            self.ghost_hz = hz
            self._save()
            if self.pinned != "ghost":
                self.pick("ghost")
        if "ghost" in c:  # words to hide, or "" for the box's own
            self.secret = c["ghost"].strip()[:60]
            self._save()
            self.pick("ghost")
        if "mode" in c:
            self.pick(None if c["mode"] == AUTO else c["mode"])
        if "face" in c:
            self.wear(c["face"])
        if c.get("say"):
            times = c.get("times", 1)
            if not isinstance(times, int):
                raise ValueError("times is a number")
            self.alert(str(c["say"])[:500], min(max(times, 1), 10), bool(c.get("beep")))

    def status(self):
        gc.collect()
        return {
            "memory": gc.mem_free(),
            "mode": self.pinned or AUTO,
            "showing": self.current,
            "face": self.face,
            "faces": mega.NAMES,
            "message": self.message,
            "ghost": self.secret,
            "ghost_hz": self.ghost_hz,
            "brightness": self.brightness,
            "brain": self.modes["story"].looking,
            "picture": self.modes["art"].current if self.current == "art" else None,
            "pictures": scenes.NAMES,
            "darkness": self.hw.darkness(),
            "headlines": len(self.news),
            "weather": self.weather is not None,
            "update": self.update_text,
            "modes": [AUTO] + [m.name for m in MODES],
        }

    # Background jobs

    def _press(self, button, held):
        mode = self.modes[self.current] if self.current else None
        if button == 0:
            self.pick(None) if held else self.next_mode()
        elif button == 1 and mode:
            mode.hold_middle(self) if held else mode.middle(self)
        elif button == 2 and held:
            self.alert(eggs.surprise())
        elif button == 2 and not (mode and mode.bottom(self)):
            levels = (AUTO, 0, 1, 2, 3)
            self.brightness = levels[(levels.index(self.brightness) + 1) % 5]

    async def _buttons(self):
        down = [None] * 3  # when each was pressed; -1 once a hold has been acted on
        while True:
            for b in range(3):
                now = time.ticks_ms()
                if self.hw.pressed(b):
                    if down[b] is None:
                        down[b] = now
                    elif down[b] != -1 and time.ticks_diff(now, down[b]) >= HOLD_MS:
                        down[b] = -1
                        self._press(b, True)
                elif down[b] is not None:
                    if down[b] != -1:
                        self._press(b, False)
                    down[b] = None
            await asyncio.sleep_ms(20)

    async def _housekeeping(self):
        smooth = self.hw.darkness()
        last = None
        picked, since = self.pinned, 0
        while True:
            now = time.localtime()
            art = self.current in ("art", "dark")  # keep the status lights out of the picture
            dark = self.modes["dark"]
            secret = self.current == "dark" and not dark.dark  # it won't tell you the day either
            self.display.weekday(None if secret else now[6], dim=art)
            special = eggs.occasion(now)
            if self.pinned == "clock" and special != eggs.COUNTDOWN:
                special = None
            if special and special != last and not self.timer.running:
                self.alert(special)
            last = special
            self.display.light("countdown", self.timer.running)
            self.display.light("auto", self.brightness == AUTO and not art)
            smooth += (dark.reading(self) - smooth) // 4  # a hand mustn't dim the display
            if self.brightness == AUTO:
                level = 0 if smooth > 60000 else 1 if smooth > 58000 else 2 if smooth > 40000 else 3
            else:
                level = self.brightness
            self.power = BRIGHTNESS[level]
            self.hw.brightness(self.power)
            since = since + 1 if picked == self.pinned else 0  # wait for the last press of several
            picked = self.pinned
            if since == 12:
                self._remember()
            if self.timer.finished():
                self.alert("Time's up!", 2, True)
            await asyncio.sleep_ms(250)

    async def run(self, *jobs):
        """Run the box, along with any extra coroutines."""
        await asyncio.gather(self._show_forever(), self._buttons(), self._housekeeping(), *jobs)
