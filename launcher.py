"""Chooses which copy of the box's code to run: the one built in, or a newer one that
ledbox/update.py fetched over Wi-Fi.

A new version starts on trial. If it crashes, hangs, or hasn't proved itself in TRIAL_MS,
the box goes back to the version before. This file and main.py are the safety net, so
updates never replace them.
"""
import json
import os
import sys

import machine

FOLDER = "/updates"
STATE = "/updates.json"
TRIAL_MS = 15 * 60_000
TRIES = 2  # starts a version gets, in case the power goes off during its trial

try:
    from ledbox_build import FIRMWARE, TREE
except ImportError:
    FIRMWARE = TREE = ""

_timer = None

# The state has these keys, all optional:
#   firmware  the firmware it belongs to; installing another one starts afresh
#   current   [slot, version] in use, or missing for the built-in code
#   trial     [slot, version, starts so far]
#   bad       a version that failed its trial
#   seen      the version GitHub had when this firmware first looked


def load():
    try:
        with open(STATE) as f:
            state = json.load(f)
        if state["firmware"] == FIRMWARE:
            return state
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return {"firmware": FIRMWARE}


def save(state):
    # Renaming is all or nothing, so losing power here can't leave half a file.
    with open(STATE + ".new", "w") as f:
        json.dump(state, f)
    os.rename(STATE + ".new", STATE)


def reject(state):
    """Give up on the version on trial."""
    state["bad"] = state.pop("trial")[1]
    save(state)


def accept(state):
    """Keep the version on trial."""
    state["current"] = state.pop("trial")[:2]
    save(state)
    if _timer:
        _timer.deinit()


def _reset(timer):
    machine.reset()


def choose():
    """(slot to run or None for the built-in code, whether it is on trial)"""
    global _timer
    state = load()
    trial = state.get("trial")
    if trial and trial[2] >= TRIES:
        reject(state)
        trial = None
    if trial:
        trial[2] += 1
        save(state)
        # A hard timer goes off even if the new version is stuck in a loop.
        _timer = machine.Timer(period=TRIAL_MS, mode=machine.Timer.ONE_SHOT, callback=_reset, hard=True)
        return trial[0], True
    current = state.get("current")
    return (current[0] if current else None), False


def run():
    slot, trial = None, False
    try:
        slot, trial = choose()
    except Exception as e:  # damaged state: the built-in code still works
        sys.print_exception(e)
    if slot:
        sys.path.insert(0, FOLDER + "/" + slot)
    try:
        from ledbox import start

        start.run()
    except Exception as e:
        if not trial:
            raise
        sys.print_exception(e)
        reject(load())
        machine.reset()
