"""Everything that touches the Pico-Clock-Green's pins, along with stream.py.

The LEDs are a multiplexed 8-row matrix: two SM16106 shift registers hold one row
of 32 columns and an SM5166P picks which row is lit. A hard timer interrupt sends
the next row every 200 microseconds, so the picture stays steady while Python is busy
fetching data. Brightness is PWM on the drivers' output-enable pin.

Each LED has 8 levels. The picture is sent as three planes, one per bit of the level, and
in every 7 passes the planes are lit 1, 2 and 4 times. All 7 take 11.2 ms, too fast to see.

`stream` takes over from all of that, for the ghost mode. See stream.py.
"""
import sys
import time
from array import array

import machine
import micropython
from machine import ADC, PWM, Pin, SoftI2C, Timer

ROW_US = 200
PWM_HZ = 20_000  # a whole number of pulses per row, or some rows would be brighter

SDI, CLK, LE, OE = 11, 10, 12, 13
A0, A1, A2 = 16, 18, 22
BUTTONS = (2, 17, 15)  # top, middle, bottom
BUZZER = 14
LIGHT_SENSOR = 26
SDA, SCL = 6, 7
DS3231 = 0x68

micropython.alloc_emergency_exception_buf(100)


# Three planes of 8 rows, dimmest first; bit N of a row is column N.
_rows = array("I", [0] * 24)
# The registers that set and clear pins, then the routine's own counter.
_state = array(
    "I",
    (0xD0000018, 0xD0000020, 0) if "RP2350" in sys.implementation._machine
    else (0xD0000014, 0xD0000018, 0),
)


@micropython.viper
def _next_row(timer):
    # Called straight from the interrupt, thousands of times a second: going through a
    # method instead takes several times as long.
    state = ptr32(_state)
    rows = ptr32(_rows)
    set_ = ptr32(state[0])
    clr = ptr32(state[1])
    step = state[2] + 1  # 7 passes of 8 rows
    if step >= 56:
        step = 0
    state[2] = step
    row = step & 7
    if step & 8 == 0:  # passes 0, 2, 4 and 6
        bits = rows[row + 16]
    elif step >> 3 == 3:
        bits = rows[row]
    else:
        bits = rows[row + 8]
    sdi = 1 << 11
    clk = 1 << 10
    for _ in range(32):
        clr[0] = clk
        if bits & 1:
            set_[0] = sdi
        else:
            clr[0] = sdi
        bits >>= 1
        set_[0] = clk
    addr = ((row & 1) << 16) | ((row & 2) << 17) | ((row & 4) << 20)
    clr[0] = (1 << 16) | (1 << 18) | (1 << 22)
    set_[0] = addr
    set_[0] = 1 << 12  # latch; written twice to stretch the pulse
    set_[0] = 1 << 12
    clr[0] = 1 << 12


class Hardware:
    def __init__(self):
        self._level = 0
        self._stream = None
        self._buzzer = Pin(BUZZER, Pin.OUT, value=0)
        self._buttons = [Pin(p, Pin.IN, Pin.PULL_UP) for p in BUTTONS]
        self._light = ADC(LIGHT_SENSOR)
        self._i2c = SoftI2C(scl=Pin(SCL), sda=Pin(SDA), freq=100_000)

        self.rows = _rows
        self._start_rows()

    def _start_rows(self):
        self._oe = PWM(Pin(OE), freq=PWM_HZ, duty_u16=65535)  # active low: dark
        for pin in (SDI, CLK, LE, A0, A1, A2):
            Pin(pin, Pin.OUT, value=0)
        self._timer = Timer(
            period=ROW_US, tick_hz=1_000_000, mode=Timer.PERIODIC, callback=_next_row, hard=True
        )
        self.brightness(self._level)

    def stream(self, words):
        """Show a list of rows from ghost.weave instead of `rows`, until steady() is called.

        The list before stays in use for up to 10 ms, so take turns with two of them.
        """
        if self._stream:
            self._stream.swap(words)
            return
        from .stream import Stream

        self._timer.deinit()
        self._oe.duty_u16(65535)
        try:
            self._stream = Stream(CLK, SDI, A0, words)
        except Exception:
            self._start_rows()
            raise
        finally:  # the row pins either side of it went to the PIO too
            for button in self._buttons:
                button.init(Pin.IN, Pin.PULL_UP)

    def steady(self):
        """Go back to showing `rows`."""
        if self._stream:
            Pin(OE, Pin.OUT, value=1)  # dark first, or it could stop on a lit row
            self._stream.stop()
            self._stream = None
            self._start_rows()

    def brightness(self, level):
        """0 (off) to 1 (full). A stream sets its own."""
        self._level = level
        if not self._stream:
            self._oe.duty_u16(65535 - int(65535 * level))

    def darkness(self):
        """Light sensor, 0 to 65535. Higher is darker."""
        return self._light.read_u16()

    def pressed(self, button):
        return self._buttons[button].value() == 0

    def buzzer(self, on):
        self._buzzer.value(1 if on else 0)

    # The DS3231 keeps local time through power cuts, in 24-hour BCD.

    def load_clock(self):
        """Set the Pico's clock from the battery-backed one."""
        try:
            s, m, h, _, d, mo, y = self._i2c.readfrom_mem(DS3231, 0, 7)
        except OSError:
            print("Battery clock not found")
            return
        bcd = lambda v: (v >> 4) * 10 + (v & 15)
        if h & 0x40:  # 12-hour mode
            hour = bcd(h & 0x1F) % 12 + (12 if h & 0x20 else 0)
        else:
            hour = bcd(h & 0x3F)
        self._set_pico((2000 + bcd(y), bcd(mo & 0x1F), bcd(d), hour, bcd(m), bcd(s & 0x7F)))

    def set_clock(self, seconds):
        """Set both clocks. `seconds` is local time in time.time() units."""
        t = time.localtime(seconds)
        self._set_pico(t)
        bcd = lambda v: (v // 10) << 4 | v % 10
        data = bytes((bcd(t[5]), bcd(t[4]), bcd(t[3]), t[6] + 1, bcd(t[2]), bcd(t[1]), bcd(t[0] % 100)))
        try:
            self._i2c.writeto_mem(DS3231, 0, data)
        except OSError:
            print("Battery clock not found")

    def _set_pico(self, t):
        try:
            machine.RTC().datetime((t[0], t[1], t[2], 0, t[3], t[4], t[5], 0))
        except (ValueError, OSError):
            print("Battery clock holds an invalid time")

    def temperature(self):
        """Room temperature in Celsius, or None."""
        try:
            hi, lo = self._i2c.readfrom_mem(DS3231, 0x11, 2)
        except OSError:
            return None
        return (hi - 256 if hi & 0x80 else hi) + (lo >> 6) * 0.25
