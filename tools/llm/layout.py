#!/usr/bin/env python3
"""Decides which dot stands for which neuron, so that neurons that fire together sit
together and the display shows shapes rather than static.

    python tools/llm/layout.py activity.bin > native/llm/layout.h

`activity.bin` is the engine's `neurons` array, saved after every layer while it writes
some stories: float32, 172 a time, the five layers in turn.
"""
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

LAYERS, NEURONS, WIDTH, HEIGHT = 5, 172, 22, 7
CELLS = WIDTH * HEIGHT
SWAPS = 4_000_000


def neighbours(cell):
    y, x = divmod(cell, WIDTH)
    return [
        ny * WIDTH + nx
        for ny in range(max(0, y - 1), min(HEIGHT, y + 2))
        for nx in range(max(0, x - 1), min(WIDTH, x + 2))
        if (ny, nx) != (y, x)
    ]


def arrange(args):
    layer, seen = args
    rng = np.random.default_rng(layer)
    seen = np.abs(seen)
    seen = np.minimum(seen / np.sqrt((seen ** 2).mean(axis=1, keepdims=True)), 3)
    alike = np.corrcoef(seen.T)
    np.fill_diagonal(alike, 0)
    alike = alike.tolist()
    near = [neighbours(c) for c in range(CELLS)] + [[]] * (NEURONS - CELLS)
    place = rng.permutation(NEURONS).tolist()  # cell -> neuron; the last few aren't shown
    picks = rng.integers(0, NEURONS, (SWAPS, 2)).tolist()
    luck = np.log(rng.random(SWAPS)).tolist()
    for i, (a, b) in enumerate(picks):
        if a == b:
            continue
        na, nb = place[a], place[b]
        ra, rb = alike[na], alike[nb]
        gain = 0
        for c in near[a]:
            if c != b:
                gain += rb[place[c]] - ra[place[c]]
        for c in near[b]:
            if c != a:
                gain += ra[place[c]] - rb[place[c]]
        heat = 0.5 * (1 - i / SWAPS) ** 2 + 1e-6
        if gain > luck[i] * heat:
            place[a], place[b] = nb, na
    score = np.mean([alike[place[c]][place[d]] for c in range(CELLS) for d in near[c]])
    return place[:CELLS], score


if __name__ == "__main__":
    activity = np.fromfile(sys.argv[1], "<f4").reshape(-1, LAYERS, NEURONS)
    with ProcessPoolExecutor() as pool:
        done = list(pool.map(arrange, [(i, activity[:, i]) for i in range(LAYERS)]))
    print("// Made by tools/llm/layout.py: the neuron behind each dot, row by row, for each layer.")
    print("static const uint8_t layout[LAYERS][%d] = {" % CELLS)
    for place, score in done:
        print("    {")
        for y in range(HEIGHT):
            print("        " + ", ".join(map(str, place[y * WIDTH:][:WIDTH])) + ",")
        print("    },")
        print("neighbours' average correlation: %.2f" % score, file=sys.stderr)
    print("};")
