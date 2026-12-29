"""Everything that touches the Pico-Clock-Green's pins. Nothing else imports `machine`.

The LEDs are a multiplexed 8-row matrix: two SM16106 shift registers hold one row
of 32 columns and an SM5166P picks which row is lit. A hard timer interrupt sends
the next row every millisecond, so the picture stays steady while Python is busy
fetching data. Brightness is PWM on the drivers' output-enable pin.
"""
import sys
import time
from array import array

import machine
import micropython
from machine import ADC, PWM, Pin, SoftI2C, Timer

SDI, CLK, LE, OE = 11, 10, 12, 13
A0, A1, A2 = 16, 18, 22
BUTTONS = (2, 17, 15)  # top, middle, bottom
BUZZER = 14
LIGHT_SENSOR = 26
SDA, SCL = 6, 7
DS3231 = 0x68

micropython.alloc_emergency_exception_buf(100)


@micropython.viper
def _next_row(state: ptr32, rows: ptr32):
    set_ = ptr32(state[0])
    clr = ptr32(state[1])
    row = (state[2] + 1) & 7
    state[2] = row
    bits = rows[row]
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
        for pin in (SDI, CLK, LE, A0, A1, A2):
            Pin(pin, Pin.OUT, value=0)
        self._oe = PWM(Pin(OE), freq=10_000, duty_u16=65535)  # active low: dark
        self._buzzer = Pin(BUZZER, Pin.OUT, value=0)
        self._buttons = [Pin(p, Pin.IN, Pin.PULL_UP) for p in BUTTONS]
        self._light = ADC(LIGHT_SENSOR)
        self._i2c = SoftI2C(scl=Pin(SCL), sda=Pin(SDA), freq=100_000)

        # One word per row; bit N is column N.
        self.rows = array("I", [0] * 8)
        rp2350 = "RP2350" in sys.implementation._machine
        self._state = array(
            "I",
            (0xD0000018, 0xD0000020, 0) if rp2350 else (0xD0000014, 0xD0000018, 0),
        )
        self._timer = Timer(period=1, mode=Timer.PERIODIC, callback=self._tick, hard=True)

    def _tick(self, _):
        _next_row(self._state, self.rows)

    def brightness(self, level):
        """0 (off) to 1 (full)."""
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
