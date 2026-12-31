"""Run with the Unix build of MicroPython, from the top folder:

    micropython tests/test_update.py

A pretend GitHub serves files, and the "resets" start the launcher again as the Pico would.
"""
import sys

sys.path[:0] = [".", "tests"]
import asyncio
import binascii
import hashlib
import json
import os
import time

ROOT = "/tmp/ledbox-test-updates"


class Reset(BaseException):
    pass


class Machine:
    class Timer:
        ONE_SHOT = 0
        live = 0

        def __init__(self, **kw):
            assert kw["hard"] and kw["period"] == launcher.TRIAL_MS
            Machine.Timer.live += 1

        def deinit(self):
            Machine.Timer.live -= 1

    @staticmethod
    def reset():
        raise Reset


sys.modules["machine"] = Machine
import launcher
from fake import FakeHardware
from ledbox import box as box_module
from ledbox import net, settings, update

box_module.STATE_FILE = ROOT + "/state.json"
launcher.FOLDER = ROOT + "/updates"
launcher.STATE = ROOT + "/updates.json"
launcher.FIRMWARE = "one"
real_get = net.get
launcher.TREE = "built-in"
real_secure = update._secure
update._secure = lambda number: ("context", number == 1)
update.PAUSE_MS = 1


def sha(data):
    return binascii.hexlify(hashlib.sha1(b"blob %d\0" % len(data) + data).digest()).decode()


class GitHub:
    def __init__(self):
        self.folder = None
        self.fail_after = 999
        self.damage = False
        self.cuts = []  # for each download to come, how many bytes arrive, or None for all
        self.fetched = 0
        self.built_in = {}
        self.trouble = []  # errors for the next checks

    def publish(self, version, **files):
        self.folder = {n + ".py": t.encode() for n, t in files.items()}
        for name in update.NEEDED:
            self.folder.setdefault(name, b"")
        self.version = version

    async def get(self, url, on_chunk, context=None, headers=""):
        if "/commits/" in url:
            assert context == "context" and "vnd.github.sha" in headers
            on_chunk(b"c" * 40)
            return
        if url.endswith("/trees/built-in"):
            if not self.built_in:
                raise net.NotFound("api.github.com")
            on_chunk(json.dumps({"tree": [{"path": n, "sha": sha(d)} for n, d in self.built_in.items()]}).encode())
            return
        if self.trouble:
            raise self.trouble.pop(0)
        if "/trees/" in url:
            assert context == "context" and url.startswith("https://api.github.com/")
            if self.folder is None:
                raise net.NotFound()
            tree = [{"path": n, "type": "blob", "size": len(d), "sha": sha(d)}
                    for n, d in sorted(self.folder.items())]
            on_chunk(json.dumps({"sha": self.version, "tree": tree}).encode())
            return
        assert url.startswith("https://raw.githubusercontent.com/") and "/" + "c" * 40 + "/ledbox/" in url
        self.fetched += 1
        self.fail_after -= 1
        if self.fail_after < 0:
            raise OSError("connection lost")
        data = self.folder[url.split("/")[-1]]
        assert data, "an empty file needs no download"
        if headers:
            data = data[int(headers.split("=")[1].split("-")[0]):]
        cut = self.cuts.pop(0) if self.cuts else None
        if cut is not None:
            if cut:
                on_chunk(data[:cut])
            raise OSError("stopped early")
        for i in range(0, len(data), 7):
            on_chunk(data[i:i + 7] if not self.damage else b"?" * len(data[i:i + 7]))


def setup():
    for folder in ("/updates/a/ledbox", "/updates/b/ledbox", "/updates/a", "/updates/b", "/updates", ""):
        try:
            for f in os.listdir(ROOT + folder):
                try:
                    os.remove(ROOT + folder + "/" + f)
                except OSError:
                    pass
            os.rmdir(ROOT + folder)
        except OSError:
            pass
    os.mkdir(ROOT)
    launcher.FIRMWARE = "one"
    launcher.TREE = "built-in"
    launcher._timer = None
    Machine.Timer.live = 0
    hub = GitHub()
    net.get = hub.get
    return hub


def boot():
    """Start up: (what the launcher picked, a box, its updater)"""
    Machine.Timer.live = 0  # a reset stops timers
    launcher._timer = None
    picked = launcher.choose()
    box = box_module.Box(FakeHardware(), settings)
    return picked, box, update.Updater(box)


async def poll(updater, soaked=False, asked=False):
    """Check now. Returns whether the box restarted."""
    updater.due = time.ticks_ms()
    if soaked:
        updater.started = time.ticks_add(time.ticks_ms(), -update.SOAK_MS)
    if asked:
        updater.box.command({"update": True})
    try:
        await updater.poll()
    except Reset:
        return True
    return False


async def installed(hub, version, **files):
    """A box that has been through one successful update."""
    _, box, up = boot()
    assert not await poll(up)
    hub.publish(version, **files)
    assert await poll(up)
    picked, box, up = boot()
    assert picked[1] and Machine.Timer.live == 1
    assert not await poll(up, soaked=True)
    assert Machine.Timer.live == 0 and box.update_text == "Up to date", box.update_text


async def test_whole_update():
    hub = setup()
    await installed(hub, "v1", box="print('new')" * 50)
    with open(ROOT + "/updates/a/ledbox/box.py", "rb") as f:
        assert f.read() == hub.folder["box.py"]
    assert launcher.load()["current"] == ["a", "v1"]
    picked, box, up = boot()
    assert picked == ("a", False)
    assert not await poll(up) and box.update_text == "Up to date"
    hub.publish("v2")
    assert await poll(up)
    assert boot()[0] == ("b", True)
    assert os.listdir(ROOT + "/updates/b/ledbox") and launcher.load()["current"] == ["a", "v1"]


async def test_old_code_on_github_is_not_installed():
    hub = setup()
    hub.publish("older")
    _, box, up = boot()
    for _ in range(2):
        assert not await poll(up) and box.update_text.startswith("Waiting for the next change")
    assert await poll(up, asked=True)  # unless someone asks


async def test_checks_every_five_minutes_or_sooner_on_the_clock():
    setup()
    _, box, up = boot()
    assert not await poll(up)
    checks = []

    async def check(asked):
        checks.append(1)

    up._check = check
    for mode, left, expected in (("news", 1000, 0), ("news", 0, 1), ("clock", 1000, 1),
                                 ("clock", update.EARLY_MS + 5000, 0)):
        del checks[:]
        box.current = mode
        up.due = time.ticks_add(time.ticks_ms(), left)
        await up.poll()
        assert len(checks) == expected, (mode, left)
        if expected:
            assert 0 <= update.CHECK_MS - time.ticks_diff(up.due, time.ticks_ms()) < 1000


async def test_never_connecting_goes_back():
    hub = setup()
    await installed(hub, "v1")
    _, _, up = boot()
    hub.publish("v2")
    assert await poll(up)
    for _ in range(launcher.TRIES):
        assert boot()[0] == ("b", True)
    picked, box, up = boot()
    assert picked == ("a", False)
    assert not await poll(up) and "didn't work here" in box.update_text
    hub.publish("v3")
    assert await poll(up)
    assert boot()[0] == ("b", True)


async def test_display_error_goes_back():
    hub = setup()
    _, _, up = boot()
    await poll(up)
    hub.publish("v1")
    assert await poll(up)
    _, box, up = boot()
    assert not await poll(up)  # too soon to say
    assert launcher.load().get("trial")
    box.problem = "NameError()"
    assert await poll(up)
    assert boot()[0] == (None, False)


async def test_failed_downloads_change_nothing_and_are_retried():
    hub = setup()
    _, box, up = boot()
    await poll(up)
    hub.publish("v1", box="x" * 40)
    hub.fail_after = 0  # so box.py is the first to be lost
    assert not await poll(up) and "connection lost" in box.update_text
    hub.fail_after = 999
    hub.damage = True
    assert not await poll(up) and "damaged" in box.update_text, box.update_text
    assert boot()[0] == (None, False)
    hub.damage = False
    assert await poll(up)


async def test_files_cut_short_are_fetched_again():
    hub = setup()
    _, box, up = boot()
    await poll(up)
    hub.publish("v1", box="b" * 40, net="n" * 40)
    hub.cuts = [0, 30, 5]  # the last picks up at 30, so 35 have arrived
    assert await poll(up)
    assert hub.fetched == 2 + 3
    for name in ("box.py", "net.py"):
        with open(ROOT + "/updates/a/ledbox/" + name, "rb") as f:
            assert f.read() == hub.folder[name]


async def test_giving_up_only_when_nothing_arrives():
    hub = setup()
    _, box, up = boot()
    await poll(up)
    hub.publish("v1", box="b" * 100)
    hub.cuts = [0, 0, 0, 1] * 5  # always gets a little further before the fourth try
    assert await poll(up)
    hub = setup()
    _, box, up = boot()
    await poll(up)
    hub.publish("v1", box="b" * 100)
    hub.cuts = [50, 0, 0, 0, 0]
    assert not await poll(up) and "stopped early" in box.update_text and hub.fetched == 5


async def test_whole_files_are_not_fetched_again():
    hub = setup()
    _, box, up = boot()
    await poll(up)
    hub.publish("v1", box="b" * 40, net="n" * 40, usb="u" * 40)
    hub.folder["zzz.py"] = b"last"
    real = hub.get

    async def flaky(url, *a, **k):
        if "zzz.py" in url:
            raise OSError("no luck")
        await real(url, *a, **k)

    net.get = flaky
    assert not await poll(up) and "no luck" in box.update_text
    before = hub.fetched
    net.get = real
    assert await poll(up) and hub.fetched == before + 1


async def test_unwanted_files_are_removed():
    hub = setup()
    await installed(hub, "v1", old="x")
    for version in ("v2", "v3"):  # v3 goes where v1 was
        _, _, up = boot()
        hub.publish(version)
        assert await poll(up)
        _, _, up = boot()
        assert not await poll(up, soaked=True)
    assert sorted(os.listdir(ROOT + "/updates/a/ledbox")) == sorted(update.NEEDED)


async def test_the_timer_comes_first():
    hub = setup()
    _, box, up = boot()
    await poll(up)
    hub.publish("v1")
    box.command({"timer": 5})
    assert not await poll(up) and "timer" in box.update_text and not hub.fetched


async def test_display_rests_while_downloading():
    hub = setup()
    _, box, up = boot()
    await poll(up)
    hub.publish("v1", box="b", net="n", usb="u")
    real, seen = hub.get, []

    async def get(url, *a, **k):
        if "raw." in url:
            seen.append(box.paused)
            if len(seen) == 3:
                raise net.BadStatus("HTTP 403")
        await real(url, *a, **k)

    net.get = get
    assert not await poll(up)
    assert seen == [True] * 3 and not box.paused


async def test_refusals_are_not_repeated():
    hub = setup()
    _, box, up = boot()
    await poll(up)
    hub.publish("v1", box="b")
    real, asked = hub.get, []

    async def refuse(url, *a, **k):
        if "raw." in url:
            asked.append(url)
            raise net.BadStatus("HTTP 403")
        await real(url, *a, **k)

    net.get = refuse
    assert not await poll(up) and "403" in box.update_text and len(asked) == 1


async def test_version_that_could_never_update_again_is_refused():
    hub = setup()
    _, box, up = boot()
    assert not await poll(up) and box.update_text == "Nothing to install on GitHub yet"
    hub.publish("v1")
    del hub.folder["update.py"]
    assert not await poll(up) and "can't be installed" in box.update_text
    assert boot()[0] == (None, False)


async def test_new_firmware_starts_afresh():
    hub = setup()
    await installed(hub, "v1")
    launcher.FIRMWARE = "two"
    picked, box, up = boot()
    assert picked == (None, False)
    assert not await poll(up) and box.update_text.startswith("Waiting")


async def test_going_back_to_the_built_in_code():
    hub = setup()
    await installed(hub, "v1")
    _, _, up = boot()
    hub.publish("built-in")
    assert await poll(up)
    assert boot()[0] == (None, False)


def test_damaged_state():
    setup()
    for text in ("", "{", "[]", '{"firmware": "one", "trial": 5}'):
        with open(launcher.STATE, "w") as f:
            f.write(text)
        try:
            assert launcher.choose() == (None, False)
        except TypeError:
            pass  # run() carries on with the built-in code
    ran = []
    start = sys.modules["ledbox.start"] = type("start", (), {"run": lambda: ran.append(1)})
    sys.modules["ledbox"].start = start
    launcher.run()
    assert ran


def test_crash_on_trial_goes_back():
    setup()

    def crash():
        raise MemoryError

    start = sys.modules["ledbox.start"] = type("start", (), {"run": crash})
    sys.modules["ledbox"].start = start
    launcher.save({"firmware": "one", "trial": ["a", "v1", 0]})
    path = list(sys.path)
    try:
        launcher.run()
        assert False
    except Reset:
        pass
    assert sys.path[0] == launcher.FOLDER + "/a"
    sys.path[:] = path
    assert launcher.load()["bad"] == "v1" and launcher.choose() == (None, False)


def listed(slot):
    with open(ROOT + "/updates/" + slot + "/built_in.json") as f:
        return json.load(f)


async def test_unchanged_files_come_from_the_firmware():
    hub = setup()
    hub.built_in = {"font.py": b"font", "display.py": b"from .font import a\n", "box.py": b"old",
                    "modes.py": b"from . import box, font  # both\nfrom .display import (\n",
                    "web.py": b"def f():\n    from . import gone\n", "certs.py": b"c"}
    files = {n[:-3]: d.decode() for n, d in hub.built_in.items()}
    files["box"] = "new"
    await installed(hub, "v1", **files)
    order = dict((n, i) for i, (n, _) in enumerate(listed("a")))
    assert dict(listed("a")) == {"font": True, "display": True, "box": False, "modes": True, "web": True}
    assert order["font"] < order["display"] < order["modes"] > order["box"]
    # A version installed by an older updater has no list, so it makes its own.
    os.remove(ROOT + "/updates/a/built_in.json")
    _, box, up = boot()
    assert not await poll(up) and box.update_text == "Up to date" and len(listed("a")) == 5


def test_order_on_the_real_code():
    from ledbox import certs  # only so that it isn't mistaken for missing

    names = [n[:-3] for n in os.listdir("ledbox") if n.endswith(".py") and n[:2] != "__"]
    for changed in [None] + names:
        same = [n for n in names if n not in (changed, "certs")]
        seen = []
        for name, built_in in update._order(".", same):
            assert built_in == (name != changed)
            for other in update._imports("ledbox/" + name + ".py"):
                assert other in seen, (name, other)
            seen.append(name)
        assert not [n for n in same if n not in seen]


async def test_firmware_that_github_has_never_seen():
    hub = setup()
    await installed(hub, "v1")
    assert listed("a") == []


async def test_room_is_set_aside_between_connections():
    import ledbox

    during = []

    async def fake_get(*args):
        during.append(ledbox.spare)
        raise OSError(12)

    real, net._get = net._get, fake_get
    try:
        await real_get("https://x/", None)
        assert False
    except OSError:
        pass
    finally:
        net._get = real
    assert during == [None] and len(ledbox.spare) == ledbox.SPARE


async def test_running_out_of_memory():
    hub = setup()
    _, box, up = boot()
    await poll(up)
    hub.publish("v1")
    assert await poll(up)
    for error in (OSError(12), MemoryError()):
        _, box, up = boot()
        up.started = time.ticks_add(time.ticks_ms(), -update.SOAK_MS)
        state = launcher.load()
        state["trial"][2] = 1
        launcher.save(state)
        rested = []
        pause = box.pause

        async def note(text):
            rested.append(text)
            await pause(text)

        box.pause = note
        hub.trouble = [error, error]
        assert not await poll(up) and "check for updates" in box.update_text
        assert len(rested) == 1 and not box.paused and "trial" in launcher.load()
        assert 0 < time.ticks_diff(up.due, time.ticks_ms()) <= update.TRIAL_RETRY_MS
    hub.trouble = [error]
    assert not await poll(up) and box.update_text == "Up to date"
    assert launcher.load()["current"][1] == "v1" and not box.paused


async def test_moving_to_another_certificate_authority():
    hub = setup()
    _, box, up = boot()
    wrong = ValueError("\nThe certificate is not correctly signed by the trusted CA\n")
    hub.trouble = [wrong]
    assert not await poll(up) and up.root == 1 and box.update_text.startswith("Nothing")
    hub.trouble = [wrong, wrong]
    up.root = 0
    assert not await poll(up) and up.root == 0 and "certificate" in box.update_text


def test_secure_every_time_and_frees_the_certificates():
    for number in (0, 0, 4):
        context, last = real_secure(number)
        assert context and last == (number == 4)
        assert "ledbox.certs" not in sys.modules
        assert not hasattr(sys.modules["ledbox"], "certs")


def test_certificates_load():
    from ledbox import certs
    import ssl

    assert len(certs.ROOTS) == 5
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    for root in certs.ROOTS:
        context.load_verify_locations(cadata=root)


failed = 0
for name, test in sorted(globals().items()):
    if name.startswith("test_"):
        try:
            result = test()
            if hasattr(result, "send"):
                asyncio.run(result)
            print("ok  ", name)
        except Exception as e:
            failed += 1
            print("FAIL", name)
            sys.print_exception(e)
        asyncio.new_event_loop()
sys.exit(1 if failed else 0)
