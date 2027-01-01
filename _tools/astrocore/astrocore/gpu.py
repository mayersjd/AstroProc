"""The computer's graphics card, for steps that work on every pixel of every frame (#1266).

    card = gpu.card()            the card to use, or Unavailable with the reason in plain words
    card.pipeline(code, "main")  a compiled WGSL compute shader (kept, so each is compiled once)
    card.buffer(nbytes)          memory on the card
    card.run(pipeline, buffers, params, rows)   one shader over rows of a picture
    card.read(buffer, dtype)     a buffer back as a numpy array

It goes through WebGPU (the `wgpu` package), which drives Direct3D 12 or Vulkan on Windows, Vulkan on Linux and
Metal on macOS, so it isn't tied to one maker's cards. `wgpu` isn't one of a tool's ordinary requirements, because a
system that it has no package for must still get the tool: setup adds it where it can, and astrocore.gpucheck when a run
needs it. Without it, or without a card, card() raises Unavailable and the caller uses the processor.

A shader works in 32-bit floats. A long one is cut into strips of rows, each sent by itself, because Windows
restarts a driver that is busy with one piece of work for about two seconds.
"""
from __future__ import annotations

import os

import numpy as np

SOFTWARE_ENV = "ASTROPROC_GPU_SOFTWARE"      # "1": also take a software driver (for the tests: it is slow)
STRIP_PIXELS = 1 << 20                       # output pixels in one piece of work
GROUP = 8                                    # the shaders' workgroup is GROUP x GROUP pixels
_WANTED = ("max-buffer-size", "max-storage-buffer-binding-size", "max-storage-buffers-per-shader-stage")
_CARD: dict = {}


class Unavailable(RuntimeError):
    """No graphics card can be used; the text says why, for the log and the report."""


class TooBig(RuntimeError):
    """The card can't hold what was asked for."""


def installed() -> bool:
    import importlib.util
    return importlib.util.find_spec("wgpu") is not None


def card() -> "Card":
    """The computer's card, opened once. Raises Unavailable."""
    if "card" not in _CARD:
        try:
            _CARD["card"] = Card(_adapter())
        except Unavailable as e:
            _CARD["card"] = e
        except Exception as e:  # noqa: BLE001 - a driver that fails in any way: the processor does the work
            _CARD["card"] = Unavailable(f"the graphics driver failed ({type(e).__name__}: {_short(e)})")
    got = _CARD["card"]
    if isinstance(got, Unavailable):
        raise Unavailable(str(got))
    return got


def forget() -> None:
    """The next card() opens it again (after a failure, or in a test)."""
    _CARD.clear()


def _short(e: BaseException) -> str:
    return (str(e).strip().splitlines() or [""])[0][:200]


def _wgpu():
    if not installed():
        raise Unavailable("the wgpu package isn't installed")
    try:
        import wgpu
    except (ImportError, OSError, RuntimeError) as e:      # its library doesn't run on this system
        raise Unavailable(f"the wgpu package doesn't load here ({_short(e)})") from None
    return wgpu


def _adapter():
    wgpu = _wgpu()
    a = None
    try:
        a = wgpu.gpu.request_adapter_sync(power_preference="high-performance")
    except Exception as e:  # noqa: BLE001 - wgpu raises when there is no adapter at all
        raise Unavailable(f"no graphics card was found ({_short(e)})") from None
    if a is None:
        raise Unavailable("no graphics card was found")
    if str(a.info.get("adapter_type", "")).upper() == "CPU" and os.environ.get(SOFTWARE_ENV) != "1":
        raise Unavailable("no graphics card was found, only a software driver")
    return a


class Card:
    """An open graphics card."""

    def __init__(self, adapter):
        self.flags = _wgpu().BufferUsage
        limits = {k: adapter.limits[k] for k in _WANTED if k in adapter.limits}
        self.device = adapter.request_device_sync(required_limits=limits)
        self.info = {"name": str(adapter.info.get("device") or "graphics card").strip(),
                     "driver": str(adapter.info.get("backend_type") or ""),
                     "kind": str(adapter.info.get("adapter_type") or "")}
        self.largest = int(min(limits.get("max-buffer-size", 1 << 28),
                               limits.get("max-storage-buffer-binding-size", 1 << 27)))
        self._pipes: dict = {}
        self._strips: dict = {}

    @property
    def name(self) -> str:
        return f"{self.info['name']} ({self.info['driver']})"

    def pipeline(self, code: str, entry: str = "main"):
        key = (code, entry)
        if key not in self._pipes:
            module = self.device.create_shader_module(code=code)
            self._pipes[key] = self.device.create_compute_pipeline(layout="auto",
                                                                   compute={"module": module, "entry_point": entry})
        return self._pipes[key]

    def buffer(self, nbytes: int):
        """Memory on the card, all zeros."""
        nbytes = max(16, -(-int(nbytes) // 16) * 16)
        if nbytes > self.largest:
            raise TooBig(f"{nbytes / 1e6:.0f} MB in one piece, and the card gives {self.largest / 1e6:.0f} MB")
        f = self.flags
        try:
            return self.device.create_buffer(size=nbytes, usage=f.STORAGE | f.COPY_SRC | f.COPY_DST)
        except Exception as e:  # noqa: BLE001 - the driver's own error class
            if "memory" in f"{type(e).__name__} {e}".lower():
                raise TooBig(f"its memory is full ({nbytes / 1e6:.0f} MB more were asked for)") from None
            raise

    def upload(self, array: np.ndarray, into=None):
        """An array's bytes in a buffer (a new one, or `into`)."""
        a = np.ascontiguousarray(array)
        if a.nbytes % 4:
            a = np.concatenate([a.reshape(-1).view(np.uint8), np.zeros(4 - a.nbytes % 4, np.uint8)])
        buf = into if into is not None else self.buffer(a.nbytes)
        self.device.queue.write_buffer(buf, 0, a)
        return buf

    def read(self, buf, dtype, count: int | None = None) -> np.ndarray:
        size = None if count is None else -(-count * np.dtype(dtype).itemsize // 4) * 4
        return np.frombuffer(self.device.queue.read_buffer(buf, 0, size), dtype)[:count]

    def _strip(self, y0: int, y1: int):
        """The uniform buffer that tells a shader which rows are its own (kept: a stack asks for the same ones)."""
        key = (y0, y1)
        if key not in self._strips:
            self._strips[key] = self.device.create_buffer_with_data(
                data=np.array([y0, y1, 0, 0], np.uint32), usage=self.flags.UNIFORM)
        return self._strips[key]

    def run(self, pipe, buffers: list, params: np.ndarray, rows: int, width: int) -> None:
        """The shader over rows x width pixels. In the shader, binding 0 is the strip's rows (y0, y1), binding 1
        `params` (both uniform) and the bindings from 2 on `buffers`."""
        par = self.device.create_buffer_with_data(data=np.ascontiguousarray(params), usage=self.flags.UNIFORM)
        layout = pipe.get_bind_group_layout(0)
        step = max(GROUP, int(STRIP_PIXELS // max(1, width)) // GROUP * GROUP)
        for y0 in range(0, rows, step):
            y1 = min(rows, y0 + step)
            bound = [self._strip(y0, y1), par, *buffers]
            group = self.device.create_bind_group(layout=layout, entries=[
                {"binding": i, "resource": {"buffer": b, "offset": 0, "size": b.size}} for i, b in enumerate(bound)])
            enc = self.device.create_command_encoder()
            p = enc.begin_compute_pass()
            p.set_pipeline(pipe)
            p.set_bind_group(0, group)
            p.dispatch_workgroups(-(-width // GROUP), -(-(y1 - y0) // GROUP))
            p.end()
            self.device.queue.submit([enc.finish()])

    def wait(self) -> None:
        """Until the card has done everything it was sent."""
        self.device.queue.on_submitted_work_done_sync()
