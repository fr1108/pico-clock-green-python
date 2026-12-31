"""Turns a recording of the raw radio signal into a picture of the room.

Every OFDM Wi-Fi packet starts with a pattern that never changes, sent twice at 52 frequencies.
What arrives is that pattern bent by the room: some frequencies stronger, some weaker, all of
them delayed. Dividing what arrived by what was sent leaves only the room.

A recording is a list of complex samples. The sampling rate is 20 million a second times `over`.
"""
from array import array
from math import atan2, cos, pi, sin

N = 64  # samples in one copy of the pattern, at 20 million a second
CARRIERS = [k for k in range(-26, 27) if k]
# What's sent on each carrier: L-LTF, IEEE 802.11 (17.3.3)
SENT = [
    1, 1, -1, -1, 1, 1, -1, 1, -1, 1, 1, 1, 1, 1, 1, -1, -1, 1, 1, -1, 1, -1, 1, 1, 1, 1,
    1, -1, -1, 1, 1, -1, 1, -1, 1, -1, -1, -1, -1, -1, 1, 1, -1, -1, 1, -1, 1, -1, 1, 1, 1, 1,
]


def conj(z):
    return complex(z.real, -z.imag)  # MicroPython's have no conjugate()


def likeness(samples, lag, width):
    """For each start, how alike `width` samples are to those `lag` later: 0 to 1."""
    out = array("f")
    match = 0j
    power = later = 0.0
    for i in range(len(samples) - lag):
        a, b = samples[i], samples[i + lag]
        match += conj(a) * b
        power += abs(a) ** 2
        later += abs(b) ** 2
        if i >= width:
            a, b = samples[i - width], samples[i - width + lag]
            match -= conj(a) * b
            power -= abs(a) ** 2
            later -= abs(b) ** 2
        if i >= width - 1:
            both = power * later
            out.append(abs(match) / both ** 0.5 if both > 1e-6 else 0.0)
    return out


def find(samples, over=1, least=0.5):
    """[(start, score)]: where the pattern is followed by itself.

    A packet begins with a shorter pattern, a quarter as long, that's also like itself this far
    on. So the score is how alike it is at this distance, less how alike at a quarter of it.
    """
    lag = N * over
    far = likeness(samples, lag, lag)
    near = likeness(samples, lag // 4, lag)
    scores = [a - b for a, b in zip(far, near)]
    found = []
    i = 0
    while i < len(scores):
        if scores[i] < least:
            i += 1
            continue
        near_by = scores[i:i + lag]
        top = max(near_by)
        # Anywhere on the flat top will do, as a spare half copy comes first. The middle is safest
        flat = [j for j, v in enumerate(near_by) if v > top - 0.05]
        found.append((i + (flat[0] + flat[-1]) // 2, top))
        i += 2 * lag
    return found


def carriers(samples, start, turn, over):
    """The 52 carriers in one copy of the pattern. `turn` undoes the two radios' difference in tuning."""
    lag = N * over
    out = []
    for k in CARRIERS:
        angle = -(2 * pi * k / lag + turn)
        step = complex(cos(angle), sin(angle))
        now = complex(cos(turn * -start), sin(turn * -start))
        total = 0j
        for i in range(start, start + lag):
            total += samples[i] * now
            now *= step
        out.append(total / lag)
    return out


def room(samples, start, over=1):
    """The strength of each of the 52 carriers, with an average of 1, and how alike the two copies are.

    Only the strengths: the packet's exact start isn't known, and it only affects the angles.
    """
    lag = N * over
    match = 0j
    for i in range(start, start + lag):
        match += conj(samples[i]) * samples[i + lag]
    turn = atan2(match.imag, match.real) / lag
    one = carriers(samples, start, turn, over)
    two = carriers(samples, start + lag, turn, over)
    signal = sum(abs(a + b) ** 2 for a, b in zip(one, two)) / 4
    noise = sum(abs(a - b) ** 2 for a, b in zip(one, two)) / 4
    strengths = [abs(a * s + b * s) / 2 for a, b, s in zip(one, two, SENT)]
    mean = sum(strengths) / len(strengths) or 1.0
    return array("f", [v / mean for v in strengths]), signal / noise if noise else 1e9


def difference(a, b):
    """How much two rooms differ, on average over the carriers. 0 is the same."""
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)
