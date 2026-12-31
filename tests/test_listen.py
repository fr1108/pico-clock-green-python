"""The listening test, against a make-believe chip. Run like test_radio.py, which it borrows from."""
import os
import struct
import sys

here = os.getcwd()
sys.path[:0] = [here + "/tests", here + "/native/radio"]
import test_radio as t  # which also runs its own tests

import listen
import radio_probe

t.Chip.table = t.real
MACS = (b"\xa4\xb1\xc2\x03\x04\x05", b"\x00\x1b\x02\x03\x04\x05", b"\x00\x1b\x02\x03\x04\x06")
pings = []


class Chip(t.Chip):
    has_code = True

    def __init__(self):
        super().__init__()
        self.memory = bytearray(0x1280)
        if self.has_code:
            struct.pack_into("<I", self.memory, 0x1000, listen.MAGIC)
        self.listening = False
        self.clock = 0xFFFFF000  # so that it wraps

    def write(self, at, data):
        assert not at & 3 and not len(data) & 3
        self.memory[at:at + len(data)] = data

    def copy(self, at, out):
        if at == 0x1000 and self.listening:
            for i in range(3):
                self.hear(MACS[i % 2], -50 - i)
        assert at + len(out) <= 0x1280
        out[:] = self.memory[at:at + len(out)]

    def hear(self, mac, signal):
        _, heard, noted, n = struct.unpack_from("<4I", self.memory, 0x1000)
        self.clock = self.clock + 700 & 0xFFFFFFFF
        for i in range(n):
            if self.memory[0x1010 + 8 * i:0x1016 + 8 * i] == mac:
                struct.pack_into("<BbBBI", self.memory, 0x1070 + 8 * (noted % 64), i, signal, 12, 0x88, self.clock)
                noted += 1
        struct.pack_into("<2I", self.memory, 0x1004, heard + 1, noted)


import network
import socket
from ledbox import settings

network.WLAN.ioctl = lambda self, cmd, buf: (cmd == 217 or 1 / 0) and setattr(t.chip, "listening", buf[0] == 1)


network.WLAN.scan = lambda self: [
    (b"next door", MACS[2], 6, -30, 0, 0), (settings.WIFI_NAME.encode(), MACS[0], 6, -50, 0, 0),
]


class Raw:
    def __init__(self, *a):
        pass

    def sendto(self, data, to):
        if data[:1] == b"\x08":
            total = sum(struct.unpack(">8H", data))
            assert (total & 0xFFFF) + (total >> 16) == 0xFFFF, data
            pings.append(to[0])


real_socket = socket.socket
socket.socket = lambda *a: Raw() if len(a) == 3 else real_socket(*a)


def run():
    t.chip = sys.modules["radio"] = Chip()
    return t.run(lambda: radio_probe._run("listen.log", "listen.csv", listen.work), "listen.log")


listen.SECONDS = 2
os.chdir(t.FOLDER)
with open("devices.csv", "w") as f:
    f.write("name,mac,ip\nMain router,A4-B1-C2-03-04-05,192.168.1.1\nTV,00:1b:02:03:04:05,192.168.1.9\nPlug,00:1b:02:03:04:06,\nUnknown,,192.168.1.3\n")
log = run()
print(log)
assert "RESULT: 2 of 3 devices heard" in log and "Plug: not heard" in log and "0 missed" in log, log
assert "still on Wi-Fi while listening: True. Stopped listening: True" in log
assert set(pings) == {"192.168.1.1", "192.168.1.9"}
assert os.stat("listen.csv")[6] > 1000
os.remove("devices.csv")
log = run()
assert "listening for: Router 0405 on channel 6\n" in log and "RESULT: 1 of 1" in log, log
Chip.has_code = False
assert "has no listening code" in run()
print("ok")
