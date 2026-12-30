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
