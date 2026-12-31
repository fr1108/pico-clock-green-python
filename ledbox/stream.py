"""The fast way to drive the LEDs, for pictures that change hundreds of times a second.

The interrupt in hw.py sends 5,000 rows a second and leaves the timing to a PWM. Here one of
the chip's PIO state machines sends about 20,000 rows a second and times each to 67
nanoseconds, and DMA feeds it the same list of rows round and round. Neither needs the
processor, so the flicker stays exact whatever Python is doing.

A row is two words: its 32 columns, then what `row` below packs up.
"""
from array import array

import rp2
import uctypes
from machine import Pin
from rp2 import DMA, PIO, StateMachine

HZ = 15_000_000  # ticks a second
MACHINE = 0  # on PIO 0; the Wi-Fi chip has its own on another
_LOW, _HIGH, _IN = PIO.OUT_LOW, PIO.OUT_HIGH, PIO.IN_HIGH


# Data out is on pins 16 to 22. Only 16, 18 and 22 pick the row, so the rest are left as inputs.
# `set` works data, latch and output enable (which is on when low), and `side` the clock.
@rp2.asm_pio(
    out_init=(_LOW, _IN, _LOW, _IN, _IN, _IN, _LOW), set_init=(_LOW, _LOW, _HIGH), sideset_init=_LOW,
    out_shiftdir=PIO.SHIFT_RIGHT, autopull=True, pull_thresh=32, fifo_join=PIO.JOIN_TX,
)
def _program():
    wrap_target()
    set(y, 31).side(0)
    label("bit")  # 5 ticks each, whether it's a 0 or a 1
    out(x, 1).side(0)
    jmp(not_x, "zero").side(0)
    set(pins, 0b101).side(0)
    jmp("clock").side(0)
    label("zero")
    set(pins, 0b100).side(0)[1]
    label("clock")
    jmp(y_dec, "bit").side(1)
    out(pins, 7).side(0)  # change row in the dark
    set(pins, 0b110).side(0)[1]
    set(pins, 0b100).side(0)
    out(y, 12).side(0)
    set(pins, 0b000).side(0)  # light
    label("lit")
    jmp(y_dec, "lit").side(0)
    set(pins, 0b100).side(0)  # dark
    out(y, 13).side(0)
    label("dark")
    jmp(y_dec, "dark").side(0)
    wrap()


class Stream:
    def __init__(self, clk, sdi, a0, words):
        """Start showing `words`, over and over."""
        self._at = array("I", [uctypes.addressof(words)])
        self._words = [words]
        self._machine = StateMachine(
            MACHINE, _program, freq=HZ, out_base=Pin(a0), set_base=Pin(sdi), sideset_base=Pin(clk)
        )
        # `_data` sends the list, then sets off `_again`, which points it back at the start.
        self._data, self._again = DMA(), DMA()
        self._again.config(
            read=self._at, write=self._data.registers[15:16], count=1,
            ctrl=self._again.pack_ctrl(inc_read=False, inc_write=False),
        )
        self._data.config(
            read=words, write=self._machine, count=len(words),
            ctrl=self._data.pack_ctrl(
                inc_write=False, treq_sel=MACHINE, chain_to=self._again.channel  # request 0: PIO 0 has room
            ),
            trigger=True,
        )
        self._machine.active(1)

    def swap(self, words):
        """Show other `words`, the same length, from the next time round."""
        self._words = [self._words[-1], words]  # so that neither is thrown away while it's in use
        self._at[0] = uctypes.addressof(words)

    def stop(self):
        self._machine.active(0)  # with nothing asking for data, both channels come to rest
        self._data.close()
        self._again.close()
