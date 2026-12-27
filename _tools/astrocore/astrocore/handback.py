"""Large results handed back from worker processes through shared memory, not through the pool's pipe (#1201).

A stacking worker sends back its part's sums: about 500 MB for 8-megapixel frames in pass 1. Through the
pipe they are pickled, copied and unpickled, which took 1.4 s a part here. Through shared memory the worker copies
each array once into a block of memory that both processes see, and the main process copies it out and frees the
block: 0.6 s, the adding included.

    pool.submit(handback.call, fn, job)    in the worker: fn(job), its large arrays put into shared memory
    handback.receive(result)               in the main process: the arrays copied out, the blocks freed

Only on macOS and Linux. On Windows a block of shared memory goes as soon as no process holds it open, so the
worker would have to keep it open until the main process has taken it, and a pool can't tell one worker when;
there the results go through the pipe as before. Wherever shared memory can't be had (full, or too small, as in
some containers), the worker hands back its arrays the old way.

A block that is never taken (a run cancelled while a worker finished) is freed by Python's resource tracker,
which every worker shares with the main process, when the main process ends.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

import numpy as np

USE = os.name != "nt"
LEAST_BYTES = 1 << 20                  # smaller arrays aren't worth a block of their own


@dataclass(frozen=True)
class Shared:
    """An array the worker put into shared memory: the block's name, and the array's shape and type."""
    name: str
    shape: tuple
    dtype: str


def _share(v: np.ndarray, made: list):
    from multiprocessing import shared_memory
    m = shared_memory.SharedMemory(create=True, size=max(1, v.nbytes))
    made.append(m)
    np.ndarray(v.shape, v.dtype, buffer=m.buf)[...] = v
    return Shared(m.name, tuple(v.shape), v.dtype.str)


def hand_over(result):
    """A result dict with its large arrays moved into shared memory (in the worker). Anything else, and every
    array when shared memory can't be had, stays as it is."""
    if not USE or not isinstance(result, dict):
        return result
    made: list = []
    try:
        out = {k: (_share(v, made) if isinstance(v, np.ndarray) and v.nbytes >= LEAST_BYTES and not v.dtype.hasobject
                   else v) for k, v in result.items()}
    except (OSError, ValueError, BufferError):
        for m in made:                  # what was made before it failed goes again
            try:
                m.close()
                m.unlink()
            except OSError:
                pass
        return result
    for m in made:
        m.close()                       # the block stays until the main process unlinks it
    return out


def call(fn, job):
    """Run fn(job) in a worker and hand its result over through shared memory."""
    return hand_over(fn(job))


def receive(result):
    """The result with each shared array copied out of its block, and the block freed (in the main process)."""
    if not isinstance(result, dict) or not any(isinstance(v, Shared) for v in result.values()):
        return result
    from multiprocessing import shared_memory
    out = {}
    for k, v in result.items():
        if not isinstance(v, Shared):
            out[k] = v
            continue
        m = shared_memory.SharedMemory(name=v.name)
        try:
            view = np.ndarray(v.shape, np.dtype(v.dtype), buffer=m.buf)
            out[k] = view.copy()
            del view
        finally:
            m.close()
            try:
                m.unlink()
            except FileNotFoundError:
                pass
    return out


def free(result) -> None:
    """Free the blocks of a result that won't be used (a run that stops)."""
    if not isinstance(result, dict):
        return
    from multiprocessing import shared_memory
    for v in result.values():
        if isinstance(v, Shared):
            try:
                m = shared_memory.SharedMemory(name=v.name)
                m.close()
                m.unlink()
            except OSError:
                pass
