"""Captures of the lucky-imaging tools (planetproc, solarproc, lunarproc) processed side by side.

One capture can't keep a processor with many threads busy: its frames are measured in several processes
(stack.measure_workers), but finding the target, adding the frames up and the finish are one process's work.
So a run with several captures works on several of them at a time, each in a process of its own.

plan() decides how many, and how many processes each may measure its frames with. run() starts them and hands
each result over as it is finished, with what the capture had to say, so the run's log reads as it would have
with one capture after another.

The processes are always started fresh ("spawn", as on Windows), and give OpenCV the same few threads on every
computer. A process that the system stops, most likely for its memory, doesn't take the other captures with it:
those without a result are processed again, one at a time.
"""
from __future__ import annotations

from concurrent.futures import as_completed
from concurrent.futures.process import BrokenProcessPool
from typing import Callable, Iterator, NamedTuple

from .. import resources as R
from .. import workers as W
from . import stack
from .events import Kept

MAX_CAPTURES = 8           # at a time, however many threads there are: they all read from the same disk
# The memory of one capture's process above Python's own (resources.OVERHEAD), bytes per pixel of its frames' crop:
# the measured peak, rounded up, for frames in one colour and in three (raw Bayer frames are stacked in three)
BYTES_PER_PX = {1: 550, 3: 800}


class Size(NamedTuple):
    """What a capture's memory depends on: its crop's side in pixels, at most, 1 or 3 colours, and the drizzle."""
    side: int
    colours: int
    drizzle: float = 1.0


def capture_bytes(size: Size) -> float:
    return R.OVERHEAD + BYTES_PER_PX[3 if size.colours > 1 else 1] * (size.side * max(1.0, size.drizzle)) ** 2


def drizzle_of(cfg: dict) -> float:
    """stack.drizzle as a number: "auto" is 1."""
    v = cfg["stack"].get("drizzle")
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 1.0


def plan(setting, sizes: list[Size], rep=None, avail: float | None = None) -> tuple[int, int]:
    """(captures at a time, processes that measure each one's frames) for captures of these sizes. setting:
    general.workers, or 0 (or None) for as many captures as the processor and the free memory allow, leaving some
    of both, at most MAX_CAPTURES. The threads left over go to measuring."""
    cores = R.cores_to_use()
    n = len(sizes)
    if n < 1:
        return 1, cores
    each = max(capture_bytes(s) for s in sizes)
    captures = min(n, int(setting or 0) or min(cores, MAX_CAPTURES))
    room = None
    avail = R.available_ram() if avail is None else avail
    if avail:
        room = R.memory_to_use(avail)
        fit = max(1, int(room // each))
        if setting and captures * each > 0.9 * avail and rep is not None:
            rep.warning(f"{captures} captures at a time need up to {R.gb(captures * each)} of memory and "
                        f"{R.gb(avail)} is free; if this is slow or fails, use fewer (--workers {fit})")
        elif not setting and fit < captures:
            captures = fit
            if rep is not None:
                rep.info(f"{captures} capture{'s' if captures > 1 else ''} at a time: each needs up to {R.gb(each)} "
                         f"of memory, and {R.gb(avail)} is free")
    measuring = max(1, cores // captures)
    if room is not None and measuring > 1:
        measuring = max(1, min(measuring, int((room / captures - each)
                                              // stack.measure_bytes(max(s.side for s in sizes)))))
    return captures, measuring


def _start(measuring: int) -> None:
    stack.MEASURE_SHARE = measuring


def _one(fn: Callable, args: tuple, tool: str) -> tuple:
    kept = Kept(tool)
    return fn(kept, *args), kept.said


def run(fn: Callable, jobs: list[tuple], captures: int, measuring: int, rep) -> Iterator[tuple[int, object, list]]:
    """fn(reporter, *job) for each job, `captures` at a time in processes of their own: (the job's place in the list,
    its result or the exception it ended with, what it said), as each one is finished. fn is a function of a
    module (a process started fresh has to find it)."""
    lost = []
    with _pool(captures, measuring) as pool:
        futs = {pool.submit(_one, fn, job, rep.tool): i for i, job in enumerate(jobs)}
        for fut in as_completed(futs):
            try:
                res, said = fut.result()
            except BrokenProcessPool:
                lost.append(futs[fut])
                continue
            except Exception as e:  # noqa: BLE001 - one capture's fault must not stop the others
                res, said = e, []
            yield futs[fut], res, said
    if not lost:
        return
    rep.warning(f"a capture's process was stopped by the system, most likely because the computer ran out of memory; "
                f"the {len(lost)} captures without a result are processed one at a time")
    for i in sorted(lost):
        try:
            with _pool(1, 1) as pool:
                res, said = pool.submit(_one, fn, jobs[i], rep.tool).result()
        except Exception as e:  # noqa: BLE001
            res, said = e, []
        yield i, res, said


def _pool(captures: int, measuring: int):
    return W.pool(max_workers=captures, initializer=_start, initargs=(measuring,), start="spawn", threads=W.THREADS)


def crashed(e: BaseException) -> str:
    """Why a capture whose process ended with `e` has no result."""
    if isinstance(e, BrokenProcessPool):
        return "its process was stopped by the system, most likely because the computer ran out of memory"
    return f"worker crashed: {type(e).__name__}: {e}"
