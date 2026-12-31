"""Starts everything. launcher.py calls this once it has picked a version to run."""
import asyncio

from . import net, settings, usb
from .box import Box
from .hw import Hardware


def run():
    hw = Hardware()
    hw.load_clock()
    box = Box(hw, settings)
    asyncio.run(box.run(net.run(box), usb.listen(box)))
