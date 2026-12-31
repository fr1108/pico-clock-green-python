"""Updates over Wi-Fi: when the ledbox folder on GitHub changes, fetch it and restart.

GitHub names a folder's contents by their hash (its "tree"), so that is the version, and
every file is checked against its own hash, which also saves fetching it twice. Files go in
whichever of two slots is not in use, and launcher.py goes back to the old one if the new
version fails.

Only this folder is updated. The story model and MicroPython itself need new firmware.
"""
import asyncio
import binascii
import hashlib
import json
import os
import sys
import time

import launcher

from . import net

TREE = "https://api.github.com/repos/%s/git/trees/%s:ledbox"
BLOB = "https://api.github.com/repos/%s/git/blobs/%s"
RAW = "Accept: application/vnd.github.raw\r\n"
# GitHub allows 60 requests an hour without an account. This makes at most 20, and
# installing a version takes about another 20.
CHECK_MS = 5 * 60_000
EARLY_MS = 2 * 60_000  # how much sooner it may check, if the clock is showing
TRIAL_RETRY_MS = 60_000
SOAK_MS = 5 * 60_000  # long enough to show every mode in the rotation
MAX_FILE = 100_000
FETCH_TRIES = 4
PAUSE_MS = 2000  # between tries
NEEDED = ("__init__.py", "start.py", "update.py")  # without these it could never update again


def _secure():
    """A TLS context that only trusts GitHub's certificate authorities. This is code we are
    about to run, so unlike the news it matters who sent it."""
    import ssl

    from . import certs

    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.verify_mode = ssl.CERT_REQUIRED
    for root in certs.ROOTS:
        context.load_verify_locations(cadata=root)
    # They're copied into the context, so free them. The package keeps a reference too.
    sys.modules.pop(certs.__name__, None)
    del sys.modules["ledbox"].certs
    return context


def _hash(size):
    return hashlib.sha1(b"blob %d\0" % size)  # as git does it


def _matches(check, sha):
    return binascii.hexlify(check.digest()).decode() == sha


def _have(f, path):
    """Whether the file is already here and whole."""
    check = _hash(f["size"])
    buffer = memoryview(bytearray(1024))
    try:
        with open(path, "rb") as file:
            while True:
                n = file.readinto(buffer)
                if not n:
                    return _matches(check, f["sha"])
                check.update(buffer[:n])
    except OSError:
        return False


def _prepare(folder, names):
    """Make the folder if need be, and clear out any files that aren't in `names`."""
    for path in (launcher.FOLDER, folder, folder + "/ledbox"):
        try:
            os.mkdir(path)
        except OSError:  # already there
            pass
    for name in os.listdir(folder + "/ledbox"):
        if name not in names:
            os.remove(folder + "/ledbox/" + name)


class Updater:
    def __init__(self, box):
        self.box = box
        self.started = time.ticks_ms()
        self.due = self.started
        state = launcher.load()
        self.trial = "trial" in state
        self._say(
            "Trying out a new version" if self.trial
            else "The last update failed, so this is the version before it" if state.get("bad")
            else "Not checked yet"
        )

    def _say(self, text):
        self.box.update_text = text
        print("Update:", text)

    async def poll(self):
        """Call often, while connected."""
        now = time.ticks_ms()
        if self.trial and self.box.problem:
            self._say("New version failed: " + self.box.problem)
            launcher.reject(launcher.load())
            self._restart()
            return
        asked = self.box.update_asked
        # Connecting securely can hold up whatever is moving, and the clock hardly moves.
        early = EARLY_MS if self.box.current == "clock" and not self.trial else 0
        if not asked and time.ticks_diff(now, self.due) < -early:
            return
        if self.trial and time.ticks_diff(now, self.started) < SOAK_MS:
            return
        self.box.update_asked = False
        try:
            await self._check(asked)
            wait = CHECK_MS
        except Exception as e:
            self._say("Couldn't check for updates: " + (str(e).strip() or repr(e)))
            wait = TRIAL_RETRY_MS if self.trial else CHECK_MS
        self.due = time.ticks_add(time.ticks_ms(), wait)

    async def _check(self, asked):
        settings = self.box.settings
        context = _secure()
        try:
            found = await net.get_json(TREE % (settings.UPDATE_REPO, settings.UPDATE_BRANCH), context)
        except net.NotFound:
            found = {"sha": "", "tree": []}
        version = found["sha"]
        state = launcher.load()

        if self.trial:
            # Reaching GitHub shows that this version can be updated in its turn.
            launcher.accept(state)
            self.trial = False
            self.box.alert("Updated")

        if "seen" not in state:
            state["seen"] = version
            launcher.save(state)
        current = state["current"][1] if "current" in state else launcher.TREE
        if not version:
            self._say("Nothing to install on GitHub yet")
        elif version == current:
            self._say("Up to date")
        elif version == state.get("bad") and not asked:
            self._say("The newest version didn't work here, so waiting for the next one")
        elif version == state["seen"] and "current" not in state and not asked:
            # New firmware can be ahead of GitHub, so what was already there isn't news.
            self._say("Waiting for the next change on GitHub")
        else:
            await self._install(state, found, context)

    async def _install(self, state, found, context):
        files = found["tree"]
        names = [f["path"] for f in files]
        if [n for n in NEEDED if n not in names] or [f for f in files if f["type"] != "blob"]:
            self._say("GitHub's version can't be installed over Wi-Fi")
            return
        if found["sha"] == launcher.TREE:  # what the firmware came with
            state.pop("current", None)
            state.pop("bad", None)
            launcher.save(state)
            self._restart()
            return
        self._say("Installing a new version")
        self.box.alert("Updating")
        slot = "b" if "current" in state and state["current"][0] == "a" else "a"
        folder = launcher.FOLDER + "/" + slot
        _prepare(folder, names)
        for f in files:
            await self._fetch(f, folder + "/ledbox/" + f["path"], context)
            await asyncio.sleep_ms(0)
        while self.box.timer.running:  # restarting would lose it
            await asyncio.sleep(1)
        state["trial"] = [slot, found["sha"], 0]
        state.pop("bad", None)
        launcher.save(state)
        self._restart()

    async def _fetch(self, f, path, context):
        """Download one file, unless an earlier attempt or version left the same one here."""
        if f["size"] > MAX_FILE:
            raise ValueError(f["path"] + " is too big")
        if _have(f, path):
            return
        for tries_left in range(FETCH_TRIES - 1, -1, -1):
            try:
                await self._download(f, path, context)
                return
            except net.BadStatus:  # such as too many requests, which asking again makes worse
                raise
            except (OSError, ValueError, asyncio.TimeoutError) as e:
                if not tries_left:
                    raise
                print("Update: trying again:", f["path"], repr(e))
            await asyncio.sleep_ms(PAUSE_MS)

    async def _download(self, f, path, context):
        check = _hash(f["size"])
        with open(path, "wb") as out:

            def add(chunk):
                check.update(chunk)
                out.write(chunk)

            await net.get(BLOB % (self.box.settings.UPDATE_REPO, f["sha"]), add, context, RAW)
        if not _matches(check, f["sha"]):
            raise ValueError(f["path"] + " arrived damaged")

    def _restart(self):
        import machine

        machine.reset()
