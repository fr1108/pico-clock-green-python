"""Updates over Wi-Fi: when the ledbox folder on GitHub changes, fetch it and restart.

GitHub names a folder's contents by their hash (its "tree"), so that is the version, and
every file is checked against its own hash, which also saves fetching it twice. Files go in
whichever of two slots is not in use, and launcher.py goes back to the old one if the new
version fails.

Only this folder is updated. The story model and MicroPython itself need new firmware.
"""
import asyncio
import binascii
import errno
import hashlib
import json
import os
import sys
import time

import launcher

from . import net

TREE = "https://api.github.com/repos/%s/git/trees/%s:ledbox"
COMMIT = "https://api.github.com/repos/%s/commits/%s"
BUILT_IN = "https://api.github.com/repos/%s/git/trees/%s"
SHA_ONLY = "Accept: application/vnd.github.sha\r\n"
# Unlike the API, this can carry on from part-way through a file, and has no hourly limit.
FILE = "https://raw.githubusercontent.com/%s/%s/ledbox/%s"
# GitHub allows 60 requests an hour without an account. This makes at most 20, plus
# one for each attempt to install.
CHECK_MS = 5 * 60_000
EARLY_MS = 2 * 60_000  # how much sooner it may check, if the clock is showing
TRIAL_RETRY_MS = 60_000
SOAK_MS = 5 * 60_000  # long enough to show every mode in the rotation
MAX_FILE = 100_000
FETCH_TRIES = 4  # in a row with nothing arriving
LIST = "built_in.json"  # see __init__.py
PAUSE_MS = 2000  # between tries
NEEDED = ("__init__.py", "start.py", "update.py")  # without these it could never update again


def _secure(number):
    """A TLS context that only trusts one of GitHub's certificate authorities. This is code we
    are about to run, so unlike the news it matters who sent it. Each one takes 3 KB."""
    import ssl

    from . import certs

    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.verify_mode = ssl.CERT_REQUIRED
    context.load_verify_locations(cadata=certs.ROOTS[number])
    last = number == len(certs.ROOTS) - 1
    # It's copied into the context, so free the list. The package keeps a reference too.
    sys.modules.pop(certs.__name__, None)
    del sys.modules["ledbox"].certs
    return context, last


def _no_memory(e):
    return isinstance(e, MemoryError) or isinstance(e, OSError) and e.errno == errno.ENOMEM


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


def _imports(path):
    """The box's own modules that a file imports as it loads."""
    found = []
    with open(path) as file:
        for line in file:
            if line.startswith("from . import "):
                found += [name.strip() for name in line[14:].split("#")[0].split(",")]
            elif line.startswith("from ."):
                found.append(line[6:].split()[0])
    return found


def _order(folder, same):
    """[name, whether it's built in] for each module in `same`, after everything it imports."""
    done, order = [], []

    def visit(name):
        if name not in done:
            done.append(name)
            for other in _imports(folder + "/ledbox/" + name + ".py"):
                visit(other)
            order.append([name, name in same])

    for name in sorted(same):
        visit(name)
    return order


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
    try:
        os.remove(folder + "/" + LIST)
    except OSError:
        pass


class Updater:
    def __init__(self, box):
        self.box = box
        self.started = time.ticks_ms()
        self.due = self.started
        state = launcher.load()
        self.trial = "trial" in state
        self.root = 0  # which certificate authority worked last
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
            try:
                await self._check(asked)
            except Exception as e:
                if not _no_memory(e):
                    raise
                print("Update: short of memory, so trying with the display at rest")
                e = None
                await self.box.pause("...")
                try:
                    await self._check(asked)
                finally:
                    self.box.resume()
            wait = CHECK_MS
        except Exception as e:
            self._say("Couldn't check for updates: " + (str(e).strip() or repr(e)))
            wait = TRIAL_RETRY_MS if self.trial else CHECK_MS
        self.due = time.ticks_add(time.ticks_ms(), wait)

    async def _check(self, asked):
        settings = self.box.settings
        while True:
            context, last = _secure(self.root)
            try:
                found = await net.get_json(TREE % (settings.UPDATE_REPO, settings.UPDATE_BRANCH), context)
                break
            except net.NotFound:
                found = {"sha": "", "tree": []}
                break
            except ValueError as e:
                if "certificate" not in str(e):
                    raise
                self.root = 0 if last else self.root + 1
                if last:
                    raise
        version = found["sha"]
        state = launcher.load()

        if self.trial:
            # Reaching GitHub shows that this version can be updated in its turn.
            launcher.accept(state)
            self.trial = False
            self.box.notice("Updated")

        if "seen" not in state:
            state["seen"] = version
            launcher.save(state)
        current = state["current"][1] if "current" in state else launcher.TREE
        if not version:
            self._say("Nothing to install on GitHub yet")
        elif version == current:
            self._say("Up to date")
            if "current" in state:
                await self._share(launcher.FOLDER + "/" + state["current"][0], found["tree"], context)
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
        if self.box.timer.running:  # it needs the display, and restarting would lose it
            self._say("Waiting for the timer to finish")
            return
        self._say("Installing a new version")
        slot = "b" if "current" in state and state["current"][0] == "a" else "a"
        folder = launcher.FOLDER + "/" + slot
        _prepare(folder, names)
        commit = bytearray()
        await net.get(COMMIT % (self.box.settings.UPDATE_REPO, self.box.settings.UPDATE_BRANCH),
                      commit.extend, context, SHA_ONLY)
        commit = commit.decode()
        # On the real clock, big files kept arriving short while it was busy drawing.
        try:
            for i, f in enumerate(files):
                await self.box.pause(str(len(files) - i))  # how many are left
                await self._fetch(f, folder + "/ledbox/" + f["path"], commit)
        finally:
            self.box.resume()
        await self._share(folder, files, context)
        while self.box.timer.running:  # started while this was going on
            await asyncio.sleep(1)
        state["trial"] = [slot, found["sha"], 0]
        state.pop("bad", None)
        launcher.save(state)
        self._restart()

    async def _share(self, folder, files, context):
        """List the files that are the same as the built-in ones, to save memory from the next
        start on. It's only a saving, so it doesn't matter if this fails."""
        try:
            os.stat(folder + "/" + LIST)
            return
        except OSError:
            pass
        if not launcher.TREE:
            return
        try:
            try:
                built_in = await net.get_json(BUILT_IN % (self.box.settings.UPDATE_REPO, launcher.TREE), context)
                built_in = {f["path"]: f["sha"] for f in built_in["tree"]}
            except net.NotFound:  # never pushed, so nothing can be shared and there's no use asking again
                built_in = {}
            # certs is only loaded for a moment at a time.
            same = [f["path"][:-3] for f in files if built_in.get(f["path"]) == f["sha"]
                    and f["path"] not in ("__init__.py", "certs.py")]
            order = _order(folder, same)
            with open(folder + "/" + LIST + ".new", "w") as f:
                json.dump(order, f)
            os.rename(folder + "/" + LIST + ".new", folder + "/" + LIST)
        except Exception as e:
            print("Update: can't share the built-in code:", repr(e))

    async def _fetch(self, f, path, commit):
        """Download one file, unless an earlier attempt or version left the same one here."""
        size = f["size"]
        if size > MAX_FILE:
            raise ValueError(f["path"] + " is too big")
        if _have(f, path):
            return
        check = _hash(size)
        got = 0
        # This site's certificate isn't checked, because the hash came from one that was.
        url = FILE % (self.box.settings.UPDATE_REPO, commit, f["path"])
        with open(path, "wb") as out:

            def add(chunk):
                nonlocal got
                check.update(chunk)
                out.write(chunk)
                got += len(chunk)
                return got >= size

            tries_left = FETCH_TRIES
            while got < size:
                before = got
                try:
                    await net.get(url, add, None, "Range: bytes=%d-\r\n" % got if got else "")
                except net.BadStatus:
                    raise
                except (OSError, asyncio.TimeoutError) as e:
                    tries_left = FETCH_TRIES if got > before else tries_left - 1
                    if not tries_left:
                        raise
                    print("Update: %s stopped at %d of %d:" % (f["path"], got, size), repr(e))
                    await asyncio.sleep_ms(PAUSE_MS)
        if got != size or not _matches(check, f["sha"]):
            raise ValueError(f["path"] + " arrived damaged")

    def _restart(self):
        import machine

        machine.reset()
