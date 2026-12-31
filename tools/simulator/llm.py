"""Stands in for the firmware's `llm` module: the same engine and model, in WebAssembly."""
import js


def start(prompt, temperature, seed):
    js.llmStart(prompt, temperature, seed)


def step():
    new = js.llmStep()
    if new == 0:
        return None
    if new == 2:
        return False
    return new.encode()


def scan(columns):
    return bytes(int(js.llmScan(columns, i)) for i in range(columns))


def rivals(least):
    return int(js.llmRivals(least))


def consider(n):
    js.llmConsider(n)


def chance():
    return js.llmChance()
