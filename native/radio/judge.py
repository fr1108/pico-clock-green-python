"""Does the speaker's line react to someone moving? Reads live.csv on a computer:

    python3 judge.py live.csv [another live.csv ...]

The method was fixed before any of Finlay's ordinary walking had been seen. The extender's line, which the walk
tests support, says when someone was moving. If the speaker's line is any use, it moves about more at those
times. It's no proof of position, and something that disturbs both signals at once would look the same.

1. Leave out the first minute, and cut the rest into 20-second blocks.
2. A block is "moving" if the extender's chance passes 0.9 in it, and "quiet" if it stays under 0.4. Leave out
   the rest, and any block where the speaker gave no figure for half the time.
3. Score: how often a moving block's average speaker spread beats a quiet one's. 0.5 is a coin toss.
4. Chance: slide the speaker's blocks along in time against the extender's, all the way round, and count how
   often that scores as well. This allows for slow changes, which neighbouring blocks share.

REACTS needs a score of at least 0.65, reached by at most 1 slide in 20. With 15 or more blocks of each kind,
anything less is NOT SHOWN. With fewer, or fewer than 40 blocks in all, it's TOO LITTLE DATA.
"""
import sys

BLOCK, SKIP = 20, 60  # s
MOVING, QUIET = 0.9, 0.4
SCORE, LUCK, EACH, ALL = 0.65, 0.05, 15, 40


def blocks(rows):
    """[(1 moving, 0 quiet or None, the speaker's average spread or None)] in order of time."""
    found = {}
    for r in rows:
        if len(r) == 9 and r[0] >= SKIP:
            found.setdefault(int(r[0] - SKIP) // BLOCK, []).append(r)
    out = []
    for i in range(max(found, default=-1) + 1):
        got = found.get(i, [])
        chances = [r[3] for r in got]
        spreads = [r[5] for r in got if r[5] > 0]
        state = None if len(got) < 5 else 1 if max(chances) > MOVING else 0 if max(chances) < QUIET else None
        out.append((state, sum(spreads) / len(spreads) if got and len(spreads) * 2 >= len(got) else None))
    return out


def score(states, spreads):
    pairs = [(s, v) for s, v in zip(states, spreads) if s is not None and v is not None]
    moving, quiet = [v for s, v in pairs if s], [v for s, v in pairs if not s]
    if not moving or not quiet:
        return None, len(moving), len(quiet)
    wins = sum((a > b) + (a == b) / 2 for a in moving for b in quiet)
    return wins / len(moving) / len(quiet), len(moving), len(quiet)


def judge(runs):
    """(verdict, score, share of slides that did as well, moving blocks, quiet blocks)"""
    every = [b for rows in runs for b in blocks(rows)]
    states, spreads = [s for s, _ in every], [v for _, v in every]
    real, moving, quiet = score(states, spreads)
    if real is None or min(moving, quiet) < EACH or moving + quiet < ALL:
        return "TOO LITTLE DATA", real, None, moving, quiet
    slid = [score(states, spreads[k:] + spreads[:k])[0] for k in range(3, len(every) - 2)]
    slid = [s for s in slid if s is not None]
    luck = (1 + sum(s >= real for s in slid)) / (1 + len(slid))
    return "REACTS" if real >= SCORE and luck <= LUCK else "NOT SHOWN", real, luck, moving, quiet


def read(name):
    with open(name) as f:
        for line in f:
            try:
                yield [float(v) for v in line.split(",")]
            except ValueError:
                pass  # cut short


if __name__ == "__main__":
    verdict, real, luck, moving, quiet = judge([list(read(name)) for name in sys.argv[1:]])
    print("%d moving blocks and %d quiet ones" % (moving, quiet))
    if real is not None:
        print("score %.2f (needs %.2f)" % (real, SCORE) + ("" if luck is None else ", matched by %.0f%% of slides (at most %.0f%%)" % (100 * luck, 100 * LUCK)))
    print("RESULT: " + verdict)
