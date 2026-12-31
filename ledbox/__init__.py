"""The box's code.

Built-in code runs from flash, but code from an update has to be loaded into memory, which
is about 100 KB for the lot. So an update uses the built-in copy of each file it didn't
change. update.py works out which those are and lists them, in an order that has every file
after the ones it imports.
"""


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
