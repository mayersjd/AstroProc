"""Worker processes for a tool's parallel work.

A worker that starts fresh (always on Windows, where processes are spawned) doesn't see anything
the main process set up after import, such as a test's stand-in readers. pool() runs the same
set-up in every worker, whichever way the operating system starts them, so a stage behaves the same
on Linux, macOS and Windows. The reader set-ups the main process ran (astrocore.readers.install,
noted in frames.installers()) are always run first, so FITS, JPEG/TIFF/PNG and video frames are
read in a worker just as in the main process.

Workers run below normal priority: a tool may use nearly the whole computer (astrocore.resources), and
the person's other programs should still come first.
"""
from __future__ import annotations

import contextlib
import os
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import context as _context

THREADS = 2                      # the threads OpenCV gets in each worker of a step that uses many workers. The same on
                                 # every computer: cv2's linear warp rounds by how many threads share the picture
_MATHS = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS",
          "NUMEXPR_NUM_THREADS")


def pool(max_workers: int | None = None, initializer=None, initargs: tuple = (),
         setup: tuple = (), start: str | None = None, threads: int | None = None) -> ProcessPoolExecutor:
    """A process pool whose workers first call each function in `setup` (module-level functions,
    no arguments: a tool's test-reader hook, say), then `initializer(*initargs)` if given. The
    reader set-ups noted in frames.installers() run before `setup`. start: "spawn" starts the
    workers fresh on every system (as Windows always does): needed once this process has run
    OpenCV's threads, which a forked worker can find locked; None: the system's default.
    threads: OpenCV's threads in each worker, and one thread for numpy's maths library where workers are
    spawned; for steps that run about as many workers as the processor has threads. None: the libraries'
    own choice, a thread for each core. Forked workers (Linux before Python 3.14) keep the main process's."""
    import multiprocessing
    from . import frames as _frames
    setup = _frames.installers() + tuple(fn for fn in setup if fn not in _frames.installers())
    ctx = multiprocessing.get_context(start)
    if threads and ctx.get_start_method() == "spawn":
        ctx = _OneMathsThread()
    if ctx.get_start_method() == "fork":
        threads = None           # a forked worker has the main process's OpenCV; changing its threads there hangs
    return ProcessPoolExecutor(max_workers=max_workers, initializer=_init,
                               initargs=(setup, initializer, initargs, threads), mp_context=ctx)


class _SpawnedWorker(_context.SpawnProcess):
    """A spawned process whose maths libraries use one thread. They read these variables when numpy is first
    loaded, so the variables are set just while the process starts; other programs a tool runs never see them."""

    def start(self) -> None:
        old = {k: os.environ.get(k) for k in _MATHS}
        os.environ.update(dict.fromkeys(_MATHS, "1"))
        try:
            super().start()
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


class _OneMathsThread(_context.SpawnContext):
    Process = _SpawnedWorker


def step_back() -> None:
    """Put this process below normal priority, so other programs come first. Never fails."""
    with contextlib.suppress(Exception):
        if os.name == "nt":
            import ctypes
            k = ctypes.WinDLL("kernel32", use_last_error=True)
            k.GetCurrentProcess.restype = ctypes.c_void_p
            k.SetPriorityClass.argtypes = (ctypes.c_void_p, ctypes.c_ulong)
            k.SetPriorityClass(k.GetCurrentProcess(), 0x00004000)        # BELOW_NORMAL_PRIORITY_CLASS
        else:
            os.nice(max(0, 5 - os.nice(0)))


def _init(setup: tuple = (), initializer=None, initargs: tuple = (), threads: int | None = None) -> None:
    step_back()
    if threads:
        import cv2
        cv2.setNumThreads(threads)
    for fn in setup:
        fn()
    if initializer is not None:
        initializer(*initargs)
