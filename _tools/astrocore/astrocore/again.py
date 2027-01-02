"""The steps of a look for a picture that is drawn again and again (the sliders of a live view, astrocore.adjust).

WHOLE takes each step as the finish does. An Again takes the very same functions, so it gives the same numbers, and
is faster in two ways:
  - what works pixel by pixel runs on strips of the picture, on several cores at once;
  - what the last drawings measured is used again while nothing that it depends on has changed.
Nothing here is for a picture that is saved."""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import finish as _finish
from . import resources

STRIP = 96                      # rows of a strip: what a core works on then stays in its own fast memory
MOST = 16                       # threads: with more, they wait for the memory


class Levels:
    """The brightness that a stretch's statistics are taken from, each statistic worked out once."""

    def __init__(self, values: np.ndarray):
        self.values = values
        self._stats: dict[tuple, tuple] = {}

    def stats(self, white_pct: float, filled: bool = False) -> tuple[float, float, float]:
        if (white_pct, filled) not in self._stats:
            self._stats[white_pct, filled] = _finish.level_stats(self.values, white_pct, filled)
        return self._stats[white_pct, filled]


class Whole:
    """Each step on the whole picture at once."""
    stretch = staticmethod(_finish.stretch)
    colour_stretch = staticmethod(_finish.colour_stretch)

    @staticmethod
    def compress(x, valid, noise, fs, px):
        return _finish.hdr_compress(x, valid, noise, fs, px)

    @staticmethod
    def levels(make, before, after):
        return make(before, after)


WHOLE = Whole()


class Recent:
    """The last results of a step, by what it was given: an array is the same when it is the very same object."""

    def __init__(self, most: int = 2):
        self.most, self.items = most, []

    def get(self, arrays: tuple, numbers: tuple, make):
        for i, (a, n, result) in enumerate(self.items):
            if n == numbers and len(a) == len(arrays) and all(p is q for p, q in zip(a, arrays, strict=True)):
                self.items.append(self.items.pop(i))
                return result
        result = make()
        self.items = [*self.items, (arrays, numbers, result)][-self.most:]
        return result


class Again:
    """The same steps, for one picture at one size."""

    def __init__(self, threads: int | None = None):
        self.threads = threads or min(MOST, max(2, resources.cores_to_use()))
        self.pool = ThreadPoolExecutor(self.threads, thread_name_prefix="again") if self.threads > 1 else None
        self._compressed, self._measured, self._levels = Recent(), Recent(), Recent()

    def strips(self, rows: int, each: bool = False) -> list[slice]:
        """The picture's rows in strips. each: no more than one for each thread, so that they all run at once."""
        n = max(1, rows // STRIP)
        n = min(n, self.threads) if each else n
        at = np.linspace(0, rows, n + 1).round().astype(int)
        return [slice(int(a), int(b)) for a, b in zip(at[:-1], at[1:], strict=True)]

    def map(self, fn, strips: list[slice]) -> list:
        return list(self.pool.map(fn, strips)) if self.pool and len(strips) > 1 else [fn(s) for s in strips]

    def by_rows(self, fn, shape: tuple, dtype=np.float32, strips: list[slice] | None = None) -> tuple[np.ndarray, list]:
        """fn(rows) for each strip, its first result put together as one array; (that, every strip's other result)."""
        out = np.empty(shape, dtype)

        def one(s):
            out[s], other = fn(s)
            return other
        return out, self.map(one, strips or self.strips(shape[0]))

    # ------------------------------------------------------------------ the steps
    def levels(self, make, before, after):
        """make(before, after): the brightness that the stretch is measured on, while both stay the same."""
        v = self._measured.get((before, after), (), lambda: make(before, after))
        return self._levels.get((v,), (), lambda: Levels(v))        # (another picture can be measured on the same levels)

    def compress(self, x, valid, noise, fs, px):
        return self._compressed.get((x, valid), (noise, fs["hdr_strength"], fs["hdr_scale"], px),
                                    lambda: _finish.hdr_compress(x, valid, noise, fs, px))

    def stretch(self, rgb, valid, noise, fs, white_pct=99.995, star_share=None, levels=None, tone=None):
        strips = self.strips(len(rgb), each=tone is not None)
        whole, toned = (np.empty(rgb.shape[:2], np.float32), []) if tone is not None else (None, [])
        # tone looks at the whole picture: the strips wait for one another, and one of them does it for all
        gate = threading.Barrier(len(strips), lambda: toned.append(tone(whole))) if tone is not None else None

        def one(s):
            def part(y):
                whole[s] = y
                gate.wait()
                return toned[0][s]
            try:
                return _finish.stretch(rgb[s], valid[s], noise, fs, white_pct=white_pct, levels=levels,
                                       star_share=None if star_share is None else star_share[s],
                                       tone=None if tone is None else part)
            except BaseException:
                if gate is not None:
                    gate.abort()                    # (the others would wait for ever)
                raise
        if levels is None:                          # its statistics need the whole picture
            return _finish.stretch(rgb, valid, noise, fs, white_pct=white_pct, star_share=star_share, tone=tone)
        if isinstance(levels, Levels):
            levels.stats(white_pct, bool(fs.get("_filled")))        # (once, before the strips ask for it side by side)
        y, p = self.by_rows(one, rgb.shape, strips=strips)
        return y, p[0]

    def colour_stretch(self, rgb, lum_new, lum_old, saturation, keep_colour=None):
        def cut(a, s):
            return a[s] if isinstance(a, np.ndarray) and a.ndim else a

        def one(s):
            return _finish.colour_stretch(rgb[s], lum_new[s], lum_old[s], cut(saturation, s), cut(keep_colour, s)), None
        return self.by_rows(one, rgb.shape)[0]
