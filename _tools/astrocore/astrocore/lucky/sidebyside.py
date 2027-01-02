"""Captures of the lucky-imaging tools (planetproc, solarproc, lunarproc) processed side by side.

One capture can't keep a processor with many threads busy: its frames are measured in several processes
(stack.measure_workers), but finding the target, adding the frames up and the finish are one process's work.
So a run with several captures works on several of them at a time, each in a process of its own.

plan() decides how many, and how many processes each may measure its frames with (and threads decode its video). run() starts them and hands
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
from ..events import disk_trouble
from . import sources, stack
from .events import Kept

MAX_CAPTURES = 8           # at a time, however many threads there are: they all read from the same disk
# The memory of one capture's process above Python's own (resources.OVERHEAD), bytes per pixel of its frames' crop:
# the measured peak, rounded up, for frames in one colour and in three (raw Bayer frames are stacked in three)
BYTES_PER_PX = {1: 550, 3: 800}
# While its frames are read, before the stack: bytes per pixel of a whole frame (one decoded video frame and what the
# decoder keeps, measured with 4K H.264 and H.265; or a raw frame and the sums of its sky)
READING_PER_PX = 27
DECODING_PER_PX = 3.5      # and for each further thread that decodes the video: the frame it works on


class Size(NamedTuple):
    """What a capture's memory depends on: its crop's side in pixels, at most, 1 or 3 colours, and the drizzle; and
    the pixels of a whole frame, where the crop is much smaller."""
    side: int
    colours: int
    drizzle: float = 1.0
    frame_px: int = 0


def capture_bytes(size: Size) -> float:
    """The memory of the process that works on a capture: the frames are read first and the crops stacked then, so
    the larger of the two."""
    stacking = BYTES_PER_PX[3 if size.colours > 1 else 1] * (size.side * max(1.0, size.drizzle)) ** 2
    return R.OVERHEAD + max(stacking, READING_PER_PX * size.frame_px)


def work_of(rec: dict) -> float:
    """How much work a capture is, to start the longest first: its frames times their pixels."""
    return float(rec.get("n_frames") or 1) * float(rec.get("width") or 1) * float(rec.get("height") or 1)


def drizzle_of(cfg: dict) -> float:
    """stack.drizzle as a number: "auto" is 1."""
    v = cfg["stack"].get("drizzle")
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 1.0


def plan(setting, sizes: list[Size], rep=None, avail: float | None = None) -> tuple[int, int]:
    """(captures at a time, processes that measure each one's frames) for captures of these sizes. setting:
    general.workers, or 0 (or None) for as many captures as the processor and the free memory allow, leaving some
    of both, at most MAX_CAPTURES. The threads left over go to measuring."""
    cores = R.cores_to_use()
    if not sizes:
        return 1, cores
    need = sorted(((capture_bytes(s), _share_bytes(s)) for s in sizes), reverse=True)
    captures = min(len(need), int(setting or 0) or min(cores, MAX_CAPTURES))
    room = None
    avail = R.available_ram() if avail is None else avail
    if avail:
        room = R.memory_to_use(avail)
        # the largest ones at the same time, whatever order they come in
        fit = next((n for n in range(captures, 1, -1) if _together(need, n) <= room), 1)
        if setting and _together(need, captures) > 0.9 * avail and rep is not None:
            rep.warning(f"{captures} captures at a time need up to {R.gb(_together(need, captures))} of memory and "
                        f"{R.gb(avail)} is free; if this is slow or fails, use fewer (--workers {fit})")
        elif not setting and fit < captures:
            captures = fit
            if rep is not None:
                rep.info(f"{captures} capture{'s' if captures > 1 else ''} at a time: the largest need"
                         f"{'s' if captures == 1 else ''} up to {R.gb(_together(need, captures))} of memory, and "
                         f"{R.gb(avail)} is free")
    measuring = max(1, cores // captures)
    if room is not None and measuring > 1:
        each = sum(b for _c, b in need[:captures])
        measuring = max(1, min(measuring, int((room - _together(need, captures)) // each)))
    return captures, measuring


def _share_bytes(size: Size) -> float:
    """What one more of a capture's share of the threads needs: a process that measures its frames, or before
    that a thread that decodes its video."""
    return max(stack.measure_bytes(size.side), DECODING_PER_PX * size.frame_px)


def _together(need: list[tuple[float, float]], n: int) -> float:
    """The memory of the `n` captures that need the most."""
    return sum(b for b, _share in need[:n])


def _start(measuring: int) -> None:
    stack.MEASURE_SHARE = measuring
    sources.DECODE_SHARE = measuring


def _one(fn: Callable, args: tuple, tool: str) -> tuple:
    kept = Kept(tool)
    return fn(kept, *args), kept.said


def run(fn: Callable, jobs: list[tuple], captures: int, measuring: int, rep,
        work: list[float] | None = None) -> Iterator[tuple[int, object, list]]:
    """fn(reporter, *job) for each job, `captures` at a time in processes of their own: (the job's place in the list,
    its result or the exception it ended with, what it said), as each one is finished. fn is a function of a
    module (a process started fresh has to find it). work: how much work each job is (work_of): the most comes
    first, so that no long one is left to run on its own at the end."""
    lost = []
    with _pool(captures, measuring) as pool:
        order = sorted(range(len(jobs)), key=lambda i: -work[i]) if work else range(len(jobs))
        futs = {pool.submit(_one, fn, jobs[i], rep.tool): i for i in order}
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
    return W.pool(max_workers=captures, initializer=_start, initargs=(measuring,), threads=W.THREADS)


def crashed(e: BaseException) -> str:
    """Why a capture whose process ended with `e` has no result."""
    if isinstance(e, BrokenProcessPool):
        return "its process was stopped by the system, most likely because the computer ran out of memory"
    return disk_trouble(e) or f"worker crashed: {type(e).__name__}: {e}"
