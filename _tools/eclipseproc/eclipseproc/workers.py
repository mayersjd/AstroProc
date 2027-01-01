"""Worker processes for the stages' parallel work: astrocore's pool, with eclipseproc's test-reader
hook run in every worker (the tests' stand-in raw readers; nothing happens outside the tests), and an
error that says what to do when memory runs out. count() decides how many workers a step starts."""
from __future__ import annotations

from concurrent.futures.process import BrokenProcessPool
from contextlib import contextmanager

from astrocore import workers as _workers


# A worker's memory in each step above Python's own (astrocore.resources.OVERHEAD), bytes per sensor pixel: the
# measured peak on synthetic 6 and 18 megapixel sessions, rounded up, with room for the most masters a worker keeps
# (Calibrator's: a dark for each exposure of a bracket) in the steps that calibrate frames.
BYTES_PER_PX = {
    "inventory": 15,         # frames.process_file
    "master": 70,            # calibrate._build_job
    "moon": 45,              # hdr._prepare, _refine_rescued_one, _limb_view_one and _corona_run_one; lunar._measure and ring._measure
    "earthshine": 90,        # render._stack_moon
    "phase": 65,             # composite._stack_phase, the timelapse's short stacks too
    "moment": 75,            # lunar._merge_job
    "totality": 45,          # timelapse._render_real, besides what it holds of the video's size (extra)
}


def sensor_pixels(rows: list[dict]) -> int:
    """The largest frame's sensor pixels in a manifest's rows, for count()."""
    from astrocore.inventory import manifest_pixels
    return manifest_pixels(rows)


def count(step: str, sensor_px: int, requested: int = 0, jobs: int | None = None, rep=None, extra: float = 0.0,
          avail: float | None = None) -> int:
    """How many workers a step starts: `requested` if given (a workers setting), else as many as the processor and
    the free memory allow, leaving some of both (astrocore.resources.plan), and no more than there are jobs.
    extra: bytes a worker holds that don't depend on the sensor."""
    from astrocore import resources as R
    return R.plan(step, sensor_px, int(requested or 0), cap=jobs, reporter=rep, what=LABELS[step], avail=avail,
                  worker_bytes=R.OVERHEAD + BYTES_PER_PX[step] * sensor_px + extra)


LABELS = {"inventory": "inventory", "master": "calibration masters", "moon": "finding the Moon",
          "earthshine": "earthshine", "phase": "stacking the phases", "moment": "merging the brackets",
          "totality": "totality frames"}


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
    runs out it raises OutOfMemory, which says what to do. advice: another way to need less memory. Every
    worker gets the same few OpenCV threads, because a step may start a worker for nearly every processor thread."""
    try:
        with _workers.pool(max_workers, initializer, initargs, setup=(_install_test_readers,),
                           threads=_workers.THREADS) as p:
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
