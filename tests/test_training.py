"""The room is recovered from a made-up recording. Run with a Unix build of MicroPython:

    micropython -X heapsize=4M tests/test_training.py
"""
import gc
import os
import random
import sys
from math import cos, pi, sin

sys.path.insert(0, os.getcwd() + "/native/radio")
from training import CARRIERS, N, SENT, difference, find, room


def turn(x):
    return complex(cos(x), sin(x))


def wave(sent, over):
    """One copy of a pattern: {carrier: value}"""
    return [sum(v * turn(2 * pi * k * i / (N * over)) for k, v in sent.items()) for i in range(N * over)]


def heard(k, extra):
    """What a room with an echo or two does to one carrier."""
    return 1 + 0.5 * turn(1 - k * 0.07) + extra * turn(2 - k * 0.2)


def recording(over, extra, noise=6.0):
    long = wave({k: s * heard(k, extra) for k, s in zip(CARRIERS, SENT)}, over)
    short = wave({k: 1.5 * turn(k * k) * heard(k, extra) for k in range(-24, 25, 4) if k}, over)
    data = wave({k: random.choice((1, -1)) * heard(k, extra) for k in CARRIERS}, over)
    packet = short * 2 + short[: N * over // 2] + long[N * over // 2:] + long + long + data * 2
    gap = 100 * over
    out = []
    for i, v in enumerate([0j] * gap + packet + [0j] * gap):
        v = v * 10 * turn(0.01 * i / over)  # the two radios aren't tuned quite the same
        # whole numbers, as the chip would give
        out.append(complex(round(v.real + random.uniform(-noise, noise)), round(v.imag + random.uniform(-noise, noise))))
    return out, gap + 192 * over


def seen(over, extra):
    gc.collect()
    samples, start = recording(over, extra)
    found = find(samples, over)
    assert found and start - 32 * over <= found[0][0] <= start, (found, start)
    strengths, quality = room(samples, found[0][0], over)
    assert quality > 20, quality
    truth = [abs(heard(k, extra)) for k in CARRIERS]
    mean = sum(truth) / len(truth)
    assert difference(strengths, [v / mean for v in truth]) < 0.06
    return strengths


for over in (1, 2):
    still = difference(seen(over, 0.2), seen(over, 0.2))
    moved = difference(seen(over, 0.2), seen(over, 0.5))
    assert moved > 2 * still, (still, moved)
    print("sampling x%d: still %.3f, moved %.3f" % (over, still, moved))
assert not find([complex(random.randint(-50, 50), random.randint(-50, 50)) for _ in range(2000)])
assert not find([0j] * 500)
print("ok")
