import asyncio

from ledbox import net, settings, usb
from ledbox.box import Box
from ledbox.hw import Hardware

hw = Hardware()
hw.load_clock()
box = Box(hw, settings)
asyncio.run(box.run(net.run(box), usb.listen(box)))
