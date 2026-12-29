"""Plate solving with ASTAP (optional, free: https://www.hnsky.org/astap.htm).

A solution says exactly where on the sky a frame looks: the image scale, where north is and
whether the image is mirrored (without relying on, e.g., a comet's motion), and with that where
a known object should be in the frame (cometproc checks its comet against JPL Horizons).

Frames are solved as a half-resolution brightness FITS written to a work folder (camera raw
files need no conversion by ASTAP that way). ASTAP is found in its usual install folders, on
PATH, in _tools\\astap, or at platesolve.astap_path. Without it, tools work as before.
"""
from __future__ import annotations

import contextlib
import math
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np

CANDIDATES = [r"C:\Program Files\astap\astap_cli.exe", r"C:\Program Files\astap\astap.exe",
              r"C:\Program Files (x86)\astap\astap.exe", "/usr/bin/astap_cli", "/usr/bin/astap",
              "/opt/astap/astap", "/Applications/ASTAP.app/Contents/MacOS/astap"]


def find_astap(settings: dict, library: Path | None = None) -> str | None:
    ps = settings.get("platesolve", {})
    if ps.get("astap_path"):
        p = Path(ps["astap_path"])
        return str(p) if p.exists() else None
    for c in CANDIDATES:
        if Path(c).exists():
            return c
    for name in ("astap_cli", "astap"):
        w = shutil.which(name)
        if w:
            return w
    if library is not None:
        for name in ("astap_cli.exe", "astap.exe", "astap_cli", "astap"):
            p = Path(library) / "_tools" / "astap" / name
            if p.exists():
                return str(p)
    return None


# --------------------------------------------------------------------------- WCS (TAN, with SIP distortion)

def _powers(order: int) -> list[tuple[int, int]]:
    """The terms of a SIP polynomial: u^p v^q with 2 <= p + q <= order."""
    return [(i, j) for i in range(order + 1) for j in range(order + 1 - i) if i + j >= 2]


class WCS:
    """Gnomonic (TAN) projection: pixel (x, y), 0-based, x right, y down <-> RA, Dec (degrees).

    sip: the lens's distortion as the SIP convention writes it, or None: {"order", "a", "b"}, each a list of
    [p, q, coefficient]. A pixel's place from the reference pixel, (u, v), becomes (u + A(u, v), v + B(u, v))
    before the matrix is used."""

    def __init__(self, crval1, crval2, crpix1, crpix2, cd, sip: dict | None = None):
        self.ra0, self.dec0 = math.radians(crval1), math.radians(crval2)
        self.crpix = np.array([crpix1 - 1.0, crpix2 - 1.0])         # FITS is 1-based
        self.cd = np.asarray(cd, np.float64).reshape(2, 2)
        self.cdinv = np.linalg.inv(self.cd)
        self.sip = sip or None

    @classmethod
    def from_dict(cls, d: dict | None) -> "WCS | None":
        """What as_dict gave (from a report.json), or None for nothing."""
        return cls(*d["crval"], *d["crpix"], d["cd"], d.get("sip")) if d else None

    def _bend(self, uv: np.ndarray) -> np.ndarray:
        """The distortion (px) at places uv from the reference pixel."""
        out = np.zeros_like(uv)
        for k, key in enumerate(("a", "b")):
            for i, j, c in self.sip[key]:
                out[:, k] += c * uv[:, 0] ** i * uv[:, 1] ** j
        return out

    def _unbend(self, flat: np.ndarray, rounds: int = 12) -> np.ndarray:
        """The other way: where a place without the distortion lies with it. The distortion changes slowly over the
        field, so a few rounds settle; far outside the picture, where the polynomial runs away, they would not, and
        the place is left as it is."""
        uv = flat.copy()
        with np.errstate(over="ignore", invalid="ignore"):
            for _ in range(rounds):
                uv = flat - self._bend(uv)
            lost = ~(np.hypot(*(uv + self._bend(uv) - flat).T) < 0.01)
        uv[lost] = flat[lost]
        return uv

    @property
    def scale_arcsec(self) -> float:
        return 3600.0 * math.sqrt(abs(np.linalg.det(self.cd)))

    @property
    def mirrored(self) -> bool:
        # pixels here are (column, row) with rows counted down the displayed image (the FITS files
        # are written top row first). The sky as seen (north up, east left) then has RA falling with
        # the column and Dec falling with the row: det(CD) > 0. A mirror image flips the sign.
        return bool(np.linalg.det(self.cd) < 0)

    def pix2world(self, xy: np.ndarray) -> np.ndarray:
        xy = np.atleast_2d(np.asarray(xy, np.float64))
        uv = xy - self.crpix
        if self.sip:
            uv = uv + self._bend(uv)
        d = uv @ self.cd.T                                            # intermediate world coords (deg)
        xi, eta = np.radians(d[:, 0]), np.radians(d[:, 1])
        den = math.cos(self.dec0) - eta * math.sin(self.dec0)
        ra = self.ra0 + np.arctan2(xi, den)
        dec = np.arctan2(math.sin(self.dec0) + eta * math.cos(self.dec0), np.hypot(xi, den))
        return np.column_stack([np.degrees(ra) % 360.0, np.degrees(dec)])

    def world2pix(self, rd: np.ndarray) -> np.ndarray:
        rd = np.radians(np.atleast_2d(np.asarray(rd, np.float64)))
        ra, dec = rd[:, 0], rd[:, 1]
        cosc = math.sin(self.dec0) * np.sin(dec) + math.cos(self.dec0) * np.cos(dec) * np.cos(ra - self.ra0)
        xi = np.cos(dec) * np.sin(ra - self.ra0) / cosc
        eta = (math.cos(self.dec0) * np.sin(dec) - math.sin(self.dec0) * np.cos(dec) * np.cos(ra - self.ra0)) / cosc
        d = np.column_stack([np.degrees(xi), np.degrees(eta)])
        uv = d @ self.cdinv.T
        return (self._unbend(uv) if self.sip else uv) + self.crpix

    def north_deg(self, xy) -> float:
        """Direction of north at pixel xy, degrees counter-clockwise from +x on the displayed image."""
        rd = self.pix2world(xy)[0]
        p0 = self.world2pix(rd)[0]
        p1 = self.world2pix([rd[0], min(rd[1] + 1.0 / 60, 89.999)])[0]
        return math.degrees(math.atan2(-(p1[1] - p0[1]), p1[0] - p0[0])) % 360

    def east_deg(self, xy) -> float:
        rd = self.pix2world(xy)[0]
        p0 = self.world2pix(rd)[0]
        p1 = self.world2pix([(rd[0] + (1.0 / 60) / max(math.cos(math.radians(rd[1])), 1e-6)) % 360, rd[1]])[0]
        return math.degrees(math.atan2(-(p1[1] - p0[1]), p1[0] - p0[0])) % 360

    def scaled(self, f: float, shift: float = 0.0) -> "WCS":
        """The same sky for pixel coordinates p' = f p + shift (e.g. half -> full: f = 2, shift = 0.5)."""
        w = WCS.__new__(WCS)
        w.ra0, w.dec0 = self.ra0, self.dec0
        w.crpix = f * self.crpix + shift
        w.cd = self.cd / f
        w.cdinv = np.linalg.inv(w.cd)
        w.sip = self.sip and {**self.sip, **{k: [[i, j, c * f ** (1 - i - j)] for i, j, c in self.sip[k]] for k in "ab"}}
        return w

    def as_dict(self) -> dict:
        return {"crval": [math.degrees(self.ra0) % 360, math.degrees(self.dec0)],
                "crpix": (self.crpix + 1).tolist(), "cd": self.cd.tolist(), **({"sip": self.sip} if self.sip else {})}


def wcs_from_keys(k: dict) -> WCS | None:
    try:
        if "CD1_1" in k:
            cd = [[float(k["CD1_1"]), float(k.get("CD1_2", 0))], [float(k.get("CD2_1", 0)), float(k["CD2_2"])]]
        else:
            c1, c2 = float(k["CDELT1"]), float(k["CDELT2"])
            rot = math.radians(float(k.get("CROTA2", k.get("CROTA1", 0.0))))
            cd = [[c1 * math.cos(rot), -c2 * math.sin(rot)], [c1 * math.sin(rot), c2 * math.cos(rot)]]
        return WCS(float(k["CRVAL1"]), float(k["CRVAL2"]), float(k["CRPIX1"]), float(k["CRPIX2"]), cd, _sip_from_keys(k))
    except (KeyError, ValueError, np.linalg.LinAlgError):
        return None


def _sip_from_keys(k: dict) -> dict | None:
    """The distortion in a header that says it has one (CTYPE1 ending in -SIP), else None."""
    if not str(k.get("CTYPE1", "")).strip("' ").endswith("-SIP"):
        return None
    out = {}
    for key in "ab":
        order = int(float(k.get(f"{key.upper()}_ORDER", 0)))
        out[key] = [[i, j, float(k[n])] for i, j in _powers(order) if (n := f"{key.upper()}_{i}_{j}") in k]
        out["order"] = max(order, out.get("order", 0))
    return out if out["a"] or out["b"] else None


def sip_keys(sip: dict | None) -> dict:
    """The SIP keywords for a distortion (Shupe et al. 2005), {} for none."""
    if not sip:
        return {}
    return {"A_ORDER": sip["order"], "B_ORDER": sip["order"],
            **{f"{key.upper()}_{i}_{j}": c for key in "ab" for i, j, c in sip[key]}}


def read_ini(path: Path) -> dict:
    out = {}
    for line in Path(path).read_text(encoding="latin-1", errors="replace").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip().upper()] = v.strip()
    return out


# --------------------------------------------------------------------------- solving

def solve(astap: str, lum_half: np.ndarray, name: str, workdir: Path, scale_half: float | None = None,
          ra_deg: float | None = None, dec_deg: float | None = None, radius_deg: float = 30.0,
          timeout_s: float = 120, extra: list[str] | None = None) -> tuple[WCS | None, str]:
    """Solve a half-resolution brightness image. Returns (WCS in those half-res pixels, message).

    name: what the working files in workdir are called. ASTAP takes everything after the last dot of its
    output name for an extension and drops it ("..._60.00s_0002" gives "..._60.ini"), so dots are replaced."""
    from .readers import write_fits
    workdir.mkdir(parents=True, exist_ok=True)
    img = np.nan_to_num(lum_half.astype(np.float32))
    lo, hi = np.percentile(img, [1, 99.995])
    img = np.clip((img - lo) / max(hi - lo, 1e-9) * 60000 + 1000, 0, 65535)
    name = name.replace(".", "_")
    fits = workdir / f"{name}.fits"
    write_fits(fits, img, {"IMAGETYP": "Light"})
    base = workdir / name
    for ext in (".ini", ".wcs"):
        (Path(str(base) + ext)).unlink(missing_ok=True)
    cmd = _astap_command(astap, fits, base, img.shape[0], scale_half, ra_deg, dec_deg, radius_deg, extra)
    try:
        w, msg = _run_astap(cmd, base, timeout_s)
        if w is None and msg.startswith("not solved"):
            msg += _database_reason(astap, img.shape[0] * scale_half / 3600 if scale_half else None, extra)
        return w, msg
    finally:
        if not os.environ.get("COMETPROC_KEEP_SOLVE"):
            with contextlib.suppress(OSError):          # Windows: a stopped ASTAP may still hold it
                fits.unlink(missing_ok=True)


def _database_reason(astap: str, field_deg: float | None, extra: list[str] | None) -> str:
    """"; the star database may be why ...", when the one ASTAP uses doesn't suit a field this high (#1303)."""
    if field_deg is None:
        return ""
    from . import stardb
    named = extra[extra.index("-D") + 1] if extra and "-D" in extra[:-1] else None
    why = stardb.why_not(astap, field_deg, named)
    return f"; {why}" if why else ""


def _run_astap(cmd: list[str], base: Path, timeout_s: float) -> tuple[WCS | None, str]:
    """Run ASTAP and read what it wrote beside base: (WCS or None, message)."""
    try:
        cp = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout_s,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        return None, f"ASTAP took longer than {timeout_s:.0f} s"
    except OSError as e:
        return None, f"ASTAP could not be started ({e})"
    ini = Path(str(base) + ".ini")
    if not ini.exists():
        return None, f"ASTAP wrote no result (exit {cp.returncode})"
    k = read_ini(ini)
    if k.get("PLTSOLVD", "F").upper() not in ("T", "TRUE", "1"):
        return None, f"not solved ({k.get('ERROR') or k.get('WARNING') or 'no match'})"
    w = wcs_from_keys(k)
    if w is None:
        w = _wcs_file_solution(base)
    if w is None:
        return None, "solution not readable"
    return w, "solved"


def _astap_command(astap: str, fits: Path, base: Path, rows: int, scale_half: float | None,
                   ra_deg: float | None, dec_deg: float | None, radius_deg: float,
                   extra: list[str] | None) -> list[str]:
    """ASTAP's command line: the field of view from the scale (else let ASTAP find it), and a
    search around ra/dec within radius_deg when both are known (else the whole sky)."""
    cmd = [astap, "-f", str(fits), "-o", str(base), "-z", "0"]
    if scale_half:
        cmd += ["-fov", f"{rows * scale_half / 3600:.4f}"]
    else:
        cmd += ["-fov", "0"]
    if ra_deg is not None and dec_deg is not None:
        cmd += ["-ra", f"{(ra_deg / 15.0) % 24:.5f}", "-spd", f"{dec_deg + 90:.5f}", "-r", f"{radius_deg:g}"]
    else:
        cmd += ["-r", "180"]
    return cmd + (extra or [])


def _wcs_file_solution(base: Path) -> WCS | None:
    """The solution from ASTAP's .wcs file, when its .ini had none readable."""
    wcs_file = Path(str(base) + ".wcs")
    if not wcs_file.exists():
        return None
    from .readers import read_fits_header
    try:
        return wcs_from_keys(read_fits_header(wcs_file)[0])
    except (OSError, ValueError, KeyError):
        return None


def transform_between(w_src: WCS, w_dst: WCS, shape: tuple[int, int]) -> np.ndarray:
    """Similarity transform (2x3) taking pixels of one solved frame onto another, through the sky."""
    from . import stars as _stars
    h, w = shape
    gx, gy = np.meshgrid(np.linspace(0.1 * w, 0.9 * w, 5), np.linspace(0.1 * h, 0.9 * h, 5))
    src = np.column_stack([gx.ravel(), gy.ravel()])
    dst = w_dst.world2pix(w_src.pix2world(src))
    return _stars.similarity_lsq(src, dst)


def _say_no_astap(reporter, mode) -> None:
    """Say ASTAP isn't installed: a warning when plate solving was asked for, else a note."""
    if not reporter:
        return
    msg = ("ASTAP not found: no plate solve (install it with a star database such as D50 from "
           "https://www.hnsky.org/astap.htm, or set platesolve.astap_path)")
    (reporter.warning if mode is True or str(mode).lower() == "true" else reporter.info)(msg)


def solve_picture(lum: np.ndarray, settings: dict, library: Path | None, workdir: Path,
                  scale_arcsec: float | None = None, ra_deg: float | None = None, dec_deg: float | None = None,
                  reporter=None, name: str = "picture") -> tuple[WCS | None, str]:
    """Solve a full-resolution brightness image (a stack or finished picture) with ASTAP, if
    platesolve.enabled allows and ASTAP is installed. Hints: the image scale (arcsec per pixel)
    and the position (e.g. of the object a folder is named after); without a position the whole
    sky is searched (slower). If a hinted solve fails, one blind try follows.
    Returns (WCS in the image's own pixels, or None; a message)."""
    from .frames import block_mean
    ps = settings.get("platesolve", {})
    mode = ps.get("enabled", "auto")
    if mode is False or str(mode).lower() in ("false", "off", "no", "0"):
        return None, "plate solving off (platesolve.enabled)"
    exe = find_astap(settings, library)
    if not exe:
        _say_no_astap(reporter, mode)
        return None, "ASTAP not installed"
    half = block_mean(np.nan_to_num(lum.astype(np.float32)), 2)
    extra = ["-D", str(ps["database"])] if ps.get("database") else []
    timeout = float(ps.get("timeout_s", 180))
    if reporter:
        reporter.info(f"plate solving {name} with {Path(exe).name}...")
    tries = [(scale_arcsec, ra_deg, dec_deg)] + ([(None, None, None)] if scale_arcsec or ra_deg is not None else [])
    msg = "not solved"
    for sc, ra, dec in tries:
        w, msg = solve(exe, half, name, workdir, scale_half=2 * sc if sc else None, ra_deg=ra, dec_deg=dec,
                       radius_deg=float(ps.get("radius_deg", 15)), timeout_s=timeout, extra=extra)
        if w is not None:
            return w.scaled(2.0, 0.5), msg
    return None, msg
