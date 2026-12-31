"""The box's code.

Built-in code runs from flash, but code from an update has to be loaded into memory, which
is about 100 KB for the lot. So an update uses the built-in copy of each file it didn't
change. update.py works out which those are and lists them, in an order that has every file
after the ones it imports.

Loading code also scatters small, long-lived objects through memory. That can leave 160 KB
free with no piece over 11 KB, when a secure connection needs one of 17 KB and one of 4 KB. So
room for those is set aside first, and net.py uses it. Collecting garbage often keeps the
rest of memory from being scattered too.
"""
import gc

SPARE = 22_000


def set_aside():
    global spare
    gc.collect()
    try:
        spare = bytearray(SPARE)
    except MemoryError:
        spare = None  # try again after the next connection


set_aside()
gc.threshold(32_000)


def _share():
    global __path__
    here = __path__
    try:
        import json

        with open(here[:-len("ledbox")] + "built_in.json") as f:
            names = json.load(f)
    except (OSError, ValueError):  # this is the built-in code, or everything has changed
        return
    for name, built_in in names:
        __path__ = ".frozen/ledbox" if built_in else here
        try:
            __import__("ledbox." + name)
        finally:
            __path__ = here


_share()
