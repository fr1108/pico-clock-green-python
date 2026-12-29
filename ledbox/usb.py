"""Commands over the USB cable, one JSON object a line. See tools/companion.py."""
import asyncio
import json
import select
import sys

MAX_LINE = 16_000


async def listen(box):
    poll = select.poll()
    poll.register(sys.stdin, select.POLLIN)
    line = bytearray()
    while True:
        while poll.poll(0):
            ch = sys.stdin.buffer.read(1)
            if not ch:
                return
            if ch not in b"\r\n":
                if len(line) < MAX_LINE:
                    line.extend(ch)
            elif line:
                try:
                    box.command(json.loads(line))
                    print("OK")
                except Exception as e:
                    print("ERROR", e)
                line = bytearray()
        await asyncio.sleep_ms(20)
