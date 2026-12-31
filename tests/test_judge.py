"""The judge of the speaker's line, on made-up hours. Run with python3 from the top folder."""
import random
import sys

sys.path.insert(0, "native/radio")
import judge

random.seed(1)


def hour(effect, busy=0.3, slow=0.0, minutes=60):
    rows, moving, drift = [], False, 0
    for s in range(0, minutes * 60, 2):
        if random.random() < (0.04 if moving else 0.04 * busy / (1 - busy)):
            moving = not moving
        drift = drift * 0.99 + random.gauss(0, slow)
        rows.append([s, 2, 1.7, random.uniform(0.7, 1) if moving else random.uniform(0, 0.3), -50,
                     max(0.1, random.gauss(2.3, 0.4) + drift + effect * moving), 2.3, 0, -64])
    return rows


said = lambda n, *a, **k: [judge.judge([hour(*a, **k)])[0] for _ in range(n)]
real, none, slow = said(30, 0.5), said(60, 0), said(60, 0, slow=0.06)
print("reacts: %d of 30. By luck: %d of 60, and %d of 60 with slow changes" % (real.count("REACTS"), none.count("REACTS"), slow.count("REACTS")))
assert real.count("REACTS") >= 27 and none.count("REACTS") <= 5 and slow.count("REACTS") <= 8
assert set(said(5, 1, minutes=8)) == {"TOO LITTLE DATA"}
print("ok")
