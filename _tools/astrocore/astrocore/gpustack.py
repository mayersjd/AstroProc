"""A light group stacked on the graphics card (#1266): stack.two_pass's work for the ordinary stack.

The processor reads and calibrates each frame (astrocore.stack's _load_frame, in threads) and sends it to the card
with its masks. There it stays from start to end:

  develop    the colours filled in (stack.demosaic) and the brightness matched (stack.normalise_frame)
  pass 1     lined up with Lanczos-3 weights as OpenCV has them, and added to each pixel's running mean and spread
  pass 2     lined up again, each value tested against the other frames' mean and spread (stack._pass2_add), and the
             running mean of the values kept

Only the finished sums come back. The card has 32-bit floats, in which long sums of squares lose their last digits,
so each pixel keeps a running mean and a running sum of squared differences from it (Welford's method), taken from
the reference's sky level. The outlier test is the processor's, written for these.

can_do() says what the card can't do here (then the processor stacks): the other rejection methods, Bayer drizzle, an
interpolation other than Lanczos.
"""
from __future__ import annotations

from collections import deque
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import frames as _frames
from . import gpu

FINE = 1 << 15             # steps in a pixel for a position that isn't rounded to the interpolation table's 1/32
LARGEST_SIDE = 30000       # positions times FINE have to fit in 32 bits, the frame's and the picture's sides together
MOST_BANDS = 4             # a card with so little memory that it takes more passes than this isn't faster

_HEAD = """
struct Strip { y0: u32, y1: u32, a: u32, b: u32 };
struct P {
  w: i32, h: i32, W: i32, H: i32,          // the frame's and the picture's sizes
  row0: i32, cfa: i32, mono: i32, lens: i32,   // the band's first row; the 2 x 2 colours, two bits each
  k: f32, wgt: f32, floor_: f32, least: f32,
  bg: vec4<f32>, zero: vec4<f32>,          // zero: what a value outside the frame counts as
  gw: i32, gh: i32, step: f32, degree: i32,
  cx: f32, cy: f32, scale: f32, top: i32,
};
@group(0) @binding(0) var<uniform> strip: Strip;
@group(0) @binding(1) var<uniform> p: P;
"""

_DEVELOP = _HEAD + """
@group(0) @binding(2) var<storage, read> raw: array<f32>;
@group(0) @binding(3) var<storage, read> sky: array<vec4<f32>>;      // local normalization's surface, else one cell
@group(0) @binding(4) var<storage, read_write> rgb: array<f32>;

fn at(x: i32, y: i32) -> f32 {              // the edge's neighbours mirrored about the edge pixel
  let xx = select(select(x, -x, x < 0), 2 * p.w - 2 - x, x >= p.w);
  let yy = select(select(y, -y, y < 0), 2 * p.h - 2 - y, y >= p.h);
  return raw[yy * p.w + xx];
}
fn colour(x: i32, y: i32) -> i32 { return (p.cfa >> u32(2 * (2 * (y & 1) + (x & 1)))) & 3; }

fn surface(x: i32, y: i32) -> vec3<f32> {
  let gx = clamp((f32(x) + 0.5) / p.step - 0.5, 0.0, f32(p.gw - 1));
  let gy = clamp((f32(y) + 0.5) / p.step - 0.5, 0.0, f32(p.gh - 1));
  let x0 = i32(gx); let y0 = i32(gy);
  let x1 = min(x0 + 1, p.gw - 1); let y1 = min(y0 + 1, p.gh - 1);
  let f = vec2<f32>(gx - f32(x0), gy - f32(y0));
  return mix(mix(sky[y0 * p.gw + x0].xyz, sky[y0 * p.gw + x1].xyz, f.x),
             mix(sky[y1 * p.gw + x0].xyz, sky[y1 * p.gw + x1].xyz, f.x), f.y);
}

@compute @workgroup_size(8, 8)
fn main(@builtin(global_invocation_id) id: vec3<u32>) {
  let x = i32(id.x); let y = i32(id.y + strip.y0);
  if (x >= p.w || y >= i32(strip.y1)) { return; }
  var v = vec3<f32>(at(x, y));
  if (p.mono == 0) {
    let c = colour(x, y);
    let across = 0.5 * (at(x - 1, y) + at(x + 1, y));
    let down = 0.5 * (at(x, y - 1) + at(x, y + 1));
    if (c == 1) {
      if (colour(x + 1, y) == 0) { v.x = across; v.z = down; } else { v.x = down; v.z = across; }
    } else {
      let corner = 0.25 * (at(x - 1, y - 1) + at(x + 1, y - 1) + at(x - 1, y + 1) + at(x + 1, y + 1));
      v.y = 0.5 * (across + down);
      if (c == 0) { v.z = corner; } else { v.x = corner; }
    }
  }
  if (p.gw > 0) { v = v * p.k + surface(x, y); } else { v = (v - p.bg.xyz) * p.k; }
  let i = 3 * (y * p.w + x);
  rgb[i] = v.x; rgb[i + 1] = v.y; rgb[i + 2] = v.z;
}
"""

# tab: the numbers a frame's warp needs, in one buffer: 32 x 8 Lanczos weights, the Student-t limits, the lens model's
# coefficients (from LENS on, 2 x 16), and from MAP on the frame's position for each column and row, as OpenCV's
# warpAffine rounds it (1/1024 pixel) and finer (1/FINE): 4 numbers a column, then 4 a row
T_TABLE, LENS = 256, 256 + 512
MAP = LENS + 32

_WARP = _HEAD + f"""
const FINE = {FINE}.0;
const T_TABLE = {T_TABLE};
const LENS = {LENS};
const MAP = {MAP};
""" + """
@group(0) @binding(2) var<storage, read> rgb: array<f32>;
@group(0) @binding(3) var<storage, read> flags: array<u32>;          // four pixels in each number
@group(0) @binding(4) var<storage, read> tab: array<u32>;

fn flag(x: i32, y: i32) -> u32 {
  if (x < 0 || y < 0 || x >= p.w || y >= p.h) { return 0u; }
  let i = u32(y * p.w + x);
  return (flags[i >> 2u] >> (8u * (i & 3u))) & 255u;
}

struct Spot { table: vec2<i32>, fine: vec2<i32> };      // in 1/32 pixel, and in 1/FINE

fn lens_offset(X: i32, Y: i32) -> vec2<f32> {
  let u = (f32(X) - p.cx) / p.scale; let v = (f32(Y) - p.cy) / p.scale;
  var o = vec2<f32>(0.0);
  var n = 0;
  var up = 1.0;
  for (var i = 0; i <= p.degree; i++) {                 // lensmap._powers' order
    var vp = 1.0;
    for (var j = 0; j <= p.degree - i; j++) {
      o += up * vp * vec2<f32>(bitcast<f32>(tab[LENS + n]), bitcast<f32>(tab[LENS + 16 + n]));
      n++; vp *= v;
    }
    up *= u;
  }
  return o;
}

fn spot(X: i32, Y: i32) -> Spot {
  let c = MAP + 4 * X; let r = MAP + 4 * p.W + 4 * Y;
  var s: Spot;
  s.fine = vec2<i32>(bitcast<i32>(tab[c + 2]) + bitcast<i32>(tab[r + 2]),
                     bitcast<i32>(tab[c + 3]) + bitcast<i32>(tab[r + 3]));
  if (p.lens != 0) {
    s.fine += vec2<i32>(round(lens_offset(X, Y) * FINE));
    s.table = (s.fine + vec2<i32>(512)) >> vec2<u32>(10u);
  } else {
    s.table = vec2<i32>(bitcast<i32>(tab[c]) + bitcast<i32>(tab[r]),
                        bitcast<i32>(tab[c + 1]) + bitcast<i32>(tab[r + 1])) >> vec2<u32>(5u);
  }
  return s;
}

// how much of each mask lies under the pixel: footprint, not saturated, trails, left out
fn masks(s: Spot) -> vec4<f32> {
  let i = s.fine >> vec2<u32>(15u);
  let f = vec2<f32>(s.fine & vec2<i32>(32767)) / FINE;
  let a = flag(i.x, i.y); let b = flag(i.x + 1, i.y); let c = flag(i.x, i.y + 1); let d = flag(i.x + 1, i.y + 1);
  if ((a | b | c | d) == 0u) { return vec4<f32>(0.0); }
  let w = vec4<f32>((1.0 - f.x) * (1.0 - f.y), f.x * (1.0 - f.y), (1.0 - f.x) * f.y, f.x * f.y);
  var out: vec4<f32>;
  for (var k = 0u; k < 4u; k++) {
    out[k] = dot(w, vec4<f32>(vec4<u32>(a >> k, b >> k, c >> k, d >> k) & vec4<u32>(1u)));
  }
  return out;
}

fn lanczos(s: Spot) -> vec3<f32> {
  let first = (s.table >> vec2<u32>(5u)) - vec2<i32>(3);
  let part = (s.table & vec2<i32>(31)) * 8;
  var sum = vec3<f32>(0.0);
  for (var j = 0; j < 8; j++) {
    let y = first.y + j;
    var line = vec3<f32>(0.0);
    for (var i = 0; i < 8; i++) {
      let x = first.x + i;
      var v = p.zero.xyz;
      if (x >= 0 && y >= 0 && x < p.w && y < p.h) {
        let n = 3 * (y * p.w + x);
        v = vec3<f32>(rgb[n], rgb[n + 1], rgb[n + 2]);
      }
      line += v * bitcast<f32>(tab[part.x + i]);
    }
    sum += line * bitcast<f32>(tab[part.y + j]);
  }
  return sum;
}
"""

# mean: each pixel's running mean, and its weights' sum; sq: the sum of squared differences, and the footprint's
# weights; more: the saturated weights, the frames summed, the frames with a trail there, the values rejected
_PASS1 = _WARP + """
@group(0) @binding(5) var<storage, read_write> mean: array<vec4<f32>>;
@group(0) @binding(6) var<storage, read_write> sq: array<vec4<f32>>;
@group(0) @binding(7) var<storage, read_write> more: array<vec4<u32>>;

@compute @workgroup_size(8, 8)
fn main(@builtin(global_invocation_id) id: vec3<u32>) {
  let X = i32(id.x); let y = i32(id.y + strip.y0);
  if (X >= p.W || y >= i32(strip.y1)) { return; }
  let s = spot(X, y + p.row0);
  let m = masks(s);
  if (m.x <= 0.999) { return; }
  let i = y * p.W + X;
  sq[i].w += p.wgt;
  if (m.y <= 0.999) { more[i].x = bitcast<u32>(bitcast<f32>(more[i].x) + p.wgt); return; }
  if (m.z > 0.001) { more[i].z += 1u; return; }
  let x = lanczos(s);
  let a = mean[i];
  let w = a.w + p.wgt;
  let d = x - a.xyz;
  let now = a.xyz + d * (p.wgt / w);
  mean[i] = vec4<f32>(now, w);
  sq[i] = vec4<f32>(sq[i].xyz + p.wgt * d * (x - now), sq[i].w);
  more[i].y += 1u;
}
"""

_PASS2 = _WARP + """
@group(0) @binding(5) var<storage, read> mean: array<vec4<f32>>;
@group(0) @binding(6) var<storage, read> sq: array<vec4<f32>>;
@group(0) @binding(7) var<storage, read_write> more: array<vec4<u32>>;
@group(0) @binding(8) var<storage, read_write> kept: array<vec4<f32>>;

@compute @workgroup_size(8, 8)
fn main(@builtin(global_invocation_id) id: vec3<u32>) {
  let X = i32(id.x); let y = i32(id.y + strip.y0);
  if (X >= p.W || y >= i32(strip.y1)) { return; }
  let s = spot(X, y + p.row0);
  let m = masks(s);
  if (m.y <= 0.999 || m.z > 0.001) { return; }
  let i = y * p.W + X;
  let x = lanczos(s);
  let all = mean[i];
  let n = f32(more[i].y) - 1.0;                 // the other frames
  let w = all.w - p.wgt;
  if (n >= p.least && w > 0.0) {
    // the others' mean and variance, from everyone's: this value and its weight taken out again
    let d = (x - all.xyz) * (all.w / w);
    let v = max(sq[i].xyz - p.wgt * (x - all.xyz) * d, vec3<f32>(0.0)) / w * (n / max(n - 1.0, 1.0));
    let t = bitcast<f32>(tab[T_TABLE + clamp(i32(n) - 1, 1, p.top)]);
    let limit = max(sqrt(v), vec3<f32>(p.floor_)) * (t * sqrt(1.0 + 1.0 / max(n, 1.0)));
    if (any(abs(d) > limit)) { more[i].w += 1u; return; }
  }
  let a = kept[i];
  let sum = a.w + p.wgt;
  kept[i] = vec4<f32>(a.xyz + (x - a.xyz) * (p.wgt / sum), sum);
}
"""


def can_do(method: str, drizzle, interp: str, cfa, shape: tuple[int, int]) -> str | None:
    """Why the card can't make this stack, in plain words; None when it can."""
    from .stack import REJECTION_NAMES, _is_bayer
    if drizzle:
        return "Bayer drizzle runs on the processor"
    if method != "sigma":
        return f"{REJECTION_NAMES.get(method, method)} runs on the processor"
    if interp != "lanczos":
        return f"the {interp} interpolation runs on the processor"
    if not (_frames.is_mono(cfa) or _is_bayer(cfa)):
        return "this sensor's colour pattern runs on the processor"
    if sum(shape) > LARGEST_SIDE or min(shape) < 16:
        return "frames of this size run on the processor"
    return None


def lanczos_table() -> np.ndarray:
    """OpenCV's 8 Lanczos weights for each 1/32 of a pixel (interpolateLanczos4), 32 x 8."""
    r = np.sqrt(0.5)
    turn = np.array([[1, 0], [-r, -r], [0, 1], [r, -r], [-1, 0], [r, r], [0, -1], [-r, r]])
    out = np.zeros((32, 8), np.float32)
    out[0, 3] = 1
    for i in range(1, 32):
        x = i / 32
        a = -(x + 3) * np.pi / 4
        y = -(x + 3 - np.arange(8)) * np.pi / 4
        w = (turn @ np.array([np.sin(a), np.cos(a)])) / (y * y)
        out[i] = w / w.sum()
    return out


def _tables(fr: dict, job: dict, t_table: np.ndarray, first: np.ndarray) -> np.ndarray:
    """A frame's `tab` buffer (see _WARP)."""
    from . import lensmap
    h, w = job["shape"]
    inv = lensmap._invert(np.asarray(fr["m"], np.float64))
    x, y = np.arange(w, dtype=np.float64), np.arange(h, dtype=np.float64)
    place = np.empty((w + h, 4), np.int32)
    for k in (0, 1):
        place[:w, k] = np.rint(inv[k, 0] * x * 1024)
        place[w:, k] = np.rint((inv[k, 1] * y + inv[k, 2]) * 1024) + 16
        place[:w, 2 + k] = np.rint(inv[k, 0] * x * FINE)
        place[w:, 2 + k] = np.rint((inv[k, 1] * y + inv[k, 2]) * FINE)
    tab = np.zeros(MAP + place.size, np.uint32)
    tab[:256] = first.reshape(-1).view(np.uint32)
    tab[T_TABLE:T_TABLE + len(t_table)] = t_table.astype(np.float32).view(np.uint32)
    if fr.get("lens") is not None:
        for at, key in ((LENS, "x"), (LENS + 16, "y")):
            c = np.asarray(fr["lens"][key], np.float32)
            tab[at:at + len(c)] = c.view(np.uint32)
    tab[MAP:] = place.reshape(-1).view(np.uint32)
    return tab


PARAMS = np.dtype([("i", np.int32, 8), ("f", np.float32, 4), ("bg", np.float32, 4), ("zero", np.float32, 4),
                   ("gw", np.int32), ("gh", np.int32), ("step", np.float32), ("degree", np.int32),
                   ("cx", np.float32), ("cy", np.float32), ("scale", np.float32), ("top", np.int32)])


def _params(fr: dict, job: dict, src: tuple, cfa, y0: int, top: int) -> np.ndarray:
    from .localnorm import CELL
    from .stack import _floor
    p = np.zeros((), PARAMS)
    mono = _frames.is_mono(cfa)
    codes = [1 if v == 3 else int(v) for row in cfa for v in row]
    lens, ln = fr.get("lens"), fr.get("ln")
    p["i"] = [src[1], src[0], job["shape"][1], job["shape"][0], y0,
              0 if mono else sum(c << (2 * i) for i, c in enumerate(codes)), mono, lens is not None]
    p["f"] = [fr["k"], fr["w"], _floor(fr, job), job["min_clip_frames"] - 1]
    p["bg"][:3] = fr["bg"]
    p["zero"][:3] = -np.asarray(job["ref_bg"], np.float32)
    if ln is not None:
        p["gh"], p["gw"] = ln.shape[:2]
        p["step"] = 2 * CELL
    if lens is not None:
        p["degree"], p["scale"] = int(lens["degree"]), lens["scale"]
        p["cx"], p["cy"] = lens["centre"]
    p["top"] = top
    return p


def _ready(fr: dict, job: dict) -> dict:
    """A frame calibrated by the processor, and its masks in one byte a pixel: 1 its usable pixels, 2 those that
    aren't saturated, 4 the ones under a trail."""
    from . import trails as _trails
    from .stack import _load_frame
    meta, img, field, _use, sat = _load_frame(fr, job)
    flags = field.astype(np.uint8)
    flags |= (field & ~sat).astype(np.uint8) << 1
    if job.get("trail_mask") and fr.get("trails"):
        flags |= (_trails.mask(fr["trails"], field.shape) & field).astype(np.uint8) << 2
    return {"img": np.asarray(img, np.float32), "flags": flags, "cfa": meta["cfa"]}


class _OnCard:
    """The buffers of one stack on the card, and a frame's way through them."""

    def __init__(self, card, job: dict, src: tuple[int, int], rows: int, t_table: np.ndarray):
        self.card, self.job, self.src, self.rows = card, job, src, rows
        self.t_table, self.first = t_table, lanczos_table()
        px, out = src[0] * src[1], rows * job["shape"][1]
        self.raw, self.flags, self.rgb = card.buffer(4 * px), card.buffer(px), card.buffer(12 * px)
        self.mean, self.sq, self.more = (card.buffer(16 * out) for _ in range(3))
        self.kept = card.buffer(16 * out)

    def add(self, fr: dict, got: dict, y0: int, second: bool) -> None:
        card, w = self.card, self.job["shape"][1]
        if got["img"].shape != self.src:
            raise ValueError(f"a frame of another size: {got['img'].shape}, not {self.src}")
        par = _params(fr, self.job, self.src, got["cfa"], y0, len(self.t_table) - 1)
        card.upload(got["img"], self.raw)
        card.upload(got["flags"], self.flags)
        tab = card.upload(_tables(fr, self.job, self.t_table, self.first))
        ln = fr.get("ln")
        cells = np.zeros((1, 1, 4), np.float32) if ln is None else \
            np.dstack([ln - np.asarray(self.job["ref_bg"], np.float32), np.zeros(ln.shape[:2], np.float32)])
        card.run(card.pipeline(_DEVELOP), [self.raw, card.upload(cells.astype(np.float32)), self.rgb], par, *self.src)
        out = [self.mean, self.sq, self.more] + ([self.kept] if second else [])
        card.run(card.pipeline(_PASS2 if second else _PASS1), [self.rgb, self.flags, tab, *out], par, self.rows, w)
        card.wait()

    def results(self, n: int, w: int, trails: bool) -> dict:
        """The band's sums as two_pass hands them back (n rows)."""
        px, shape = n * w, (n, w)
        mean, kept = (self.card.read(b, np.float32, 4 * px).reshape(n, w, 4) for b in (self.mean, self.kept))
        more = self.card.read(self.more, np.uint32, 4 * px).reshape(n, w, 4)
        sq = self.card.read(self.sq, np.float32, 4 * px).reshape(n, w, 4)
        zero = np.asarray(self.job["ref_bg"], np.float32)
        sw = mean[..., 3].copy()
        stack = np.where(kept[..., 3:] > 0, kept[..., :3], mean[..., :3]) + zero
        stack[sw == 0] = 0.0
        out = {"stack": stack.astype(np.float32), "nrej": more[..., 3].astype(np.uint16), "sw": sw,
               "swcov": sq[..., 3].copy(), "swsat": more[..., 0].copy().view(np.float32).reshape(shape),
               "ncount": more[..., 1].astype(np.uint16)}
        if trails:
            out["ntrail"] = more[..., 2].astype(np.uint16)
        return out


def _in_turn(pool, ready, frames: list[dict], job: dict, ahead: int):
    """The frames in order, each calibrated by the pool, `ahead` of them on their way."""
    waiting: deque = deque()
    todo = iter(frames)
    for fr in todo:
        waiting.append((fr, pool.submit(ready, fr, job)))
        if len(waiting) > ahead:
            fr, fut = waiting.popleft()
            yield fr, fut.result()
    while waiting:
        fr, fut = waiting.popleft()
        yield fr, fut.result()


def bands_for(card, shape: tuple[int, int]) -> int:
    """How many bands of rows the sums need so that each fits in one piece of the card's memory."""
    return max(1, -(-16 * shape[0] * shape[1] // card.largest))


def two_pass(card, frames: list[dict], job: dict, shape: tuple[int, int], rep, label: str, workers: int, ready=None) -> dict:
    """Both passes on the card, with `workers` threads calibrating frames ahead of it. Returns what stack.two_pass
    does, "swtp" too. When the card's memory is too small for the whole picture's sums, they are made in bands of
    rows (the same result; the frames are read again for each). Raises gpu.TooBig when that isn't enough.
    ready(frame, job): a frame's calibrated picture and masks (_ready; another for made-up frames)."""
    from .stack import _t_thresholds, band_rows
    bands = bands_for(card, shape)
    t_table = _t_thresholds(job["clip_sigma"])
    while True:
        if bands > MOST_BANDS:
            raise gpu.TooBig("its memory is too small for these frames")
        try:
            return _in_bands(card, frames, job, band_rows(shape[0], bands), t_table, rep, label, max(1, workers),
                             ready or _ready)
        except gpu.TooBig:
            if bands == MOST_BANDS:
                raise
            bands = min(MOST_BANDS, 2 * bands)


def _in_bands(card, frames, job: dict, bands: list, t_table: np.ndarray, rep, label: str, workers: int, ready) -> dict:
    from .stack import _add_throughput
    h, w = job["shape"]
    out: dict = {"swtp": np.zeros((h // 8 + 1, w // 8 + 1), np.float32)}
    done, steps = 0, 2 * len(frames) * len(bands)
    on = None
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for b, (y0, y1) in enumerate(bands):
            on = None                            # the last band's memory goes first
            for second in (False, True):
                for fr, got in _in_turn(pool, ready, frames, job, workers):
                    if on is None:
                        on = _OnCard(card, job, got["img"].shape, y1 - y0, t_table)
                    if not second and b == 0 and job["cal_dir"]:
                        _add_throughput(out["swtp"], job, np.asarray(fr["m"], np.float64), np.float32(fr["w"]),
                                        fr.get("lens"))
                    on.add(fr, got, y0, second)
                    done += 1
                    rep.progress(done, steps, f"{label}: stacking on the graphics card (pass {1 + second})", every_s=0)
            for k, v in on.results(y1 - y0, w, bool(job.get("trail_mask"))).items():
                if k not in out:
                    out[k] = np.zeros((h, *v.shape[1:]), v.dtype)
                out[k][y0:y1] = v
    return out
