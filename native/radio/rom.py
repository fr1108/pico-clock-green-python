"""Copies out the Wi-Fi chip's built-in code (ROM), to find out how it uses the radio.

    mpremote run native/radio/rom.py > rom.txt

It only reads the chip's memory, and doesn't touch the radio. Everything is read twice, and it
stops if the two differ or the chip stops answering. It restarts the box when it ends. Don't
publish what comes out: it's the chip maker's code.

Each line of rom.txt is `@offset crc32 base64`, for 1 KB. The last line says RESULT or STOPPED.
"""
import binascii
import struct
import time

ROM = 0x1E000000  # where the rest of the chip sees what its processor has at 0x800000
SIZE = 0xA0000
CHUNK = 1024
CHIP = 0x18000000
D11 = 0x18001000


def words(read, at, count):
    return struct.pack("<%dI" % count, *[read(at + 4 * i, 4) for i in range(count)])


def dump(read, feed, say, size=SIZE):
    chip = read(CHIP, 4)
    if chip & 0xFFFF != 0xA9AF:
        say("STOPPED: the chip isn't answering: %08x" % chip)
        return False
    say("chip %08x" % chip)
    # Which version each part of the chip is, from the list it keeps of itself
    say("parts " + binascii.hexlify(words(read, read(CHIP + 0xFC, 4), 128)).decode())
    say("sample capture pointers " + " ".join("%04x" % read(D11 + r, 2) for r in (0x552, 0x554, 0x556)))
    blank = 0
    for at in range(0, size, CHUNK):
        for _ in range(3):
            feed()
            data = words(read, ROM + at, CHUNK // 4)
            if data == words(read, ROM + at, CHUNK // 4):
                break
        else:
            say("STOPPED: %05x reads differently each time" % at)
            return False
        if read(CHIP, 4) != chip:
            say("STOPPED: the chip stopped answering at %05x" % at)
            return False
        blank = blank + 1 if len(set(data)) == 1 else 0
        if at == 7 * CHUNK and blank == 8:
            say("STOPPED: nothing there but %02x" % data[0])
            return False
        say("@%05x %08x %s" % (at, binascii.crc32(data), binascii.b2a_base64(data).decode().strip()))
    say("RESULT: all %d KB read" % (size // 1024))
    return True


def main():
    import machine
    import network
    import radio

    try:
        network.WLAN(network.STA_IF).active(True)
        time.sleep(1)
        dog = machine.WDT(timeout=8000)  # restarts the box if this gets stuck
        dump(radio.read, dog.feed, print)
    except Exception as e:
        print("STOPPED: %r" % e)
    time.sleep(1)
    machine.reset()


if __name__ == "__main__":
    main()
