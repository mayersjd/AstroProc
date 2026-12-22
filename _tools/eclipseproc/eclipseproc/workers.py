"""Worker processes for the stages' parallel work: astrocore's pool, with eclipseproc's test-reader
hook run in every worker (the tests' stand-in raw readers; nothing happens outside the tests), and an
error that says what to do when memory runs out."""
from __future__ import annotations

from concurrent.futures.process import BrokenProcessPool
from contextlib import contextmanager

from astrocore import workers as _workers


class OutOfMemory(RuntimeError):
    """The computer ran out of memory during parallel work, or most likely did."""


def _memory_reason(e: BaseException) -> str:
    """What to say when `e` means that memory ran out, or "". Linux and macOS stop a process without a word,
    which Python reports only as a pool "terminated abruptly"; on Windows the worker's own request for
    memory fails, in Python or in OpenCV."""
    if isinstance(e, BrokenProcessPool):
        return "a worker process was stopped by the system, most likely because the computer ran out of memory"
    if isinstance(e, MemoryError) or "insufficient memory" in str(e).lower():
        return "the computer ran out of memory"
    return ""


@contextmanager
def pool(max_workers: int | None = None, initializer=None, initargs: tuple = (), advice: str = ""):
    """A process pool whose workers are ready for eclipseproc's work (see astrocore.workers). When memory
    runs out it raises OutOfMemory, which says what to do. advice: another way to need less memory."""
    try:
        with _workers.pool(max_workers, initializer, initargs, setup=(_install_test_readers,)) as p:
            yield p
    except Exception as e:
        reason = _memory_reason(e)
        if not reason:
            raise
        ways = ["close other programs"]
        if max_workers != 1:
            ways.append("run with fewer workers (--workers 1)")
        if advice:
            ways.append(advice)
        raise OutOfMemory(f"{reason}. To need less: {', or '.join(ways)}") from e


def _install_test_readers() -> None:
    from . import frames
    frames._install_test_readers()
