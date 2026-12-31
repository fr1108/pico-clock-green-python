#!/usr/bin/env python3
"""Squeezes a llama2.c model into the 8-bit file the box runs.

    python tools/llm/convert.py stories260K.bin tok512.bin native/llm/model.bin

Both inputs are in https://huggingface.co/karpathy/tinyllamas/tree/main/stories260K
Every row of every matrix gets its own scale; the norms stay as floats.
The layout is documented by `llm_load` in native/llm/engine.c.
"""
import struct
import sys

import numpy as np

model, vocab, out = sys.argv[1:4]
raw = open(model, "rb").read()
dim, hidden, layers, heads, kv_heads, vocab_size, context = struct.unpack("<7i", raw[:28])
if vocab_size < 0:
    sys.exit("This model has separate output weights, which the engine doesn't support")
weights = np.frombuffer(raw, "<f4", offset=28)
kv_dim = dim // heads * kv_heads
at = 0


def take(*shape):
    global at
    n = int(np.prod(shape))
    at += n
    return weights[at - n:at].reshape(shape)


# llama2.c groups its weights by kind, then layer.
emb = take(vocab_size, dim)
norm_att = take(layers, dim)
wq = take(layers, dim, dim)
wk = take(layers, kv_dim, dim)
wv = take(layers, kv_dim, dim)
wo = take(layers, dim, dim)
norm_ffn = take(layers, dim)
w1 = take(layers, hidden, dim)
w2 = take(layers, dim, hidden)
w3 = take(layers, hidden, dim)
norm_out = take(dim)

blob = bytearray(struct.pack("<4s7I", b"LLM1", dim, hidden, layers, heads, kv_heads, vocab_size, context))


def floats(a):
    blob.extend(a.astype("<f4").tobytes())


def matrix(a):
    scale = np.abs(a).max(axis=1) / 127
    scale[scale == 0] = 1
    floats(scale)
    blob.extend(np.round(a / scale[:, None]).astype(np.int8).tobytes())


matrix(emb)
floats(norm_out)
for i in range(layers):
    floats(norm_att[i])
    floats(norm_ffn[i])
    for m in (wq, wk, wv, wo, w1, w2, w3):
        matrix(m[i])

raw = open(vocab, "rb").read()
at, pieces, scores = 4, [], []
for _ in range(vocab_size):
    score, n = struct.unpack_from("<fi", raw, at)
    piece = raw[at + 8:at + 8 + n]
    at += 8 + n
    if len(piece) == 6 and piece.startswith(b"<0x"):
        piece = bytes([int(piece[3:5], 16)])
    pieces.append(piece)
    scores.append(score)
floats(np.array(scores))
ends = np.cumsum([len(p) for p in pieces])
blob += np.array([0, *ends], "<u2").tobytes() + b"".join(pieces)
blob += b"\0" * (-len(blob) % 4)
open(out, "wb").write(blob)
print(f"{len(weights):,} weights, {len(blob):,} bytes")
