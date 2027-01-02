"""Export for posting (#1230): a finished picture as a JPEG sized for sharing, and a caption written from the
run's own records. Qt-free; the window does the drawing and the saving (ui/export_dialog.py).

The caption: the target, the camera and optics, the total exposure and the frames, the dates, the tool and
its version, each line only when the run's records say it. They are read from the run folder's
session.json (every tool writes one: its object, date or nights, tool and version, and for most the gear
check), the report.json files between the picture and its run folder, and for an integration of several
nights each night's gear check. AstroProc doesn't import the tools, so it reads what they wrote; their
layouts differ, and anything not found is left out rather than guessed.

Left out by design: the site, its coordinates and any place, and every file and folder name, since a
caption is posted where anyone can read it. A picture from the sample library says that it is synthetic, in the
caption and in its title, instead of when it was taken (#1282). The exported picture carries the same few facts as XMP (tool,
version, target), an sRGB profile, and nothing else: no EXIF, no GPS, no list of input files.

The picture: never enlarged; shrunk so its longest side is the chosen one, then sharpened lightly, as
shrinking softens it. Where it goes: a folder the person chooses, never inside `_processed`, so the
results stay as the tools wrote them.
"""
from __future__ import annotations

import json
import re
import struct
from pathlib import Path

from . import outputs, runs
from .gearinfo import as_record

PRESETS = (1080, 2048, 4096)       # longest side, in pixels: social posts, forums, full screens
DEFAULT = 2048
SOURCES = (".jpg", ".jpeg", ".png", ".tif", ".tiff")
PROCESSED = "_processed"
MAX_UP = 6
JPEG_QUALITY = 92
XMP_HEADER = b"http://ns.adobe.com/xap/1.0/\x00"
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


# ============================================================================ which pictures
def can_export(path) -> bool:
    """A finished picture to export: a JPEG, PNG or TIFF that isn't a linear file."""
    p = Path(path)
    name = p.stem.lower()
    return p.suffix.lower() in SOURCES and "linear" not in name and "float32" not in name


def inside_processed(folder) -> bool:
    """Is the folder `_processed` or inside it? Exports never go there."""
    return any(part == PROCESSED for part in Path(folder).resolve().parts)


# ============================================================================ the records
def _read(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None


def run_folder(picture) -> Path | None:
    """The run folder a picture is in (its name ends `_processed-<date and time>_v<version>`)."""
    cur = Path(picture).parent
    for _ in range(MAX_UP + 1):
        if runs.RUN_RE.match(cur.name):
            return cur
        if cur.parent == cur or cur.name == PROCESSED:
            return None
        cur = cur.parent
    return None


def _reports(picture: Path, run: Path) -> list[dict]:
    """The report.json files from the picture's folder up to its run folder, nearest first."""
    out, cur = [], picture.parent
    while True:
        # a finish's report first, then the stack's: in details, or in the folder itself (a run from before AstroProc 2.0)
        for p in dict.fromkeys((outputs.find_finish(cur, "report.json"), outputs.find(cur, "report.json"))):
            d = _read(p)
            if isinstance(d, dict) and d not in out:
                out.append(d)
        if cur == run or cur.parent == cur:
            return out
        cur = cur.parent


def _num(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f and f not in (float("inf"), float("-inf")) else None


def _newest_night_run(target_dir: Path, night: str) -> Path | None:
    """A night's newest run folder in the target's folder (an integration reads that one's stacks)."""
    found = []
    try:
        for p in target_dir.iterdir():
            r = runs.parse_run(p) if p.is_dir() else None
            if r is not None and r.base == night:
                found.append(r)
    except OSError:
        return None
    return max(found, key=lambda r: (r.when, r.n)).path if found else None


def _gear_records(session: dict, run: Path, reports: list[dict]) -> list[dict]:
    """The gear checks behind the picture: the run's own (its gear.json, else its session's), else for an
    integration each night's, limited to the light groups it used."""
    rec = as_record(_read(outputs.find(run, "gear.json"))) or as_record(session.get("gear"))
    if rec:
        return [rec]
    used = {(u.get("night"), u.get("group")) for rep in reports for u in (rep.get("stacks") or [])
            if isinstance(u, dict)}
    recs = []
    for night in sorted({n for n, _ in used if isinstance(n, str)}):
        d = _newest_night_run(run.parent, night)
        r = (as_record(_read(outputs.find(d, "gear.json"))) or as_record((_read(d / "session.json") or {}).get("gear"))) if d else None
        if r:
            groups = {g: e for g, e in (r.get("groups") or {}).items() if (night, g) in used}
            recs.append({**r, "groups": groups or r.get("groups") or {}})
    return recs


def _gear_line(recs: list[dict]) -> str:
    """Each setup once: its camera, its name and focal length."""
    seen: list[str] = []
    for r in recs:
        for g in (r.get("groups") or {}).values():
            if not isinstance(g, dict):
                continue
            bits = []
            cam, setup = g.get("camera") or g.get("capture_camera"), g.get("setup")
            if cam and (not setup or str(cam) not in str(setup)):
                bits.append(str(cam))
            if setup:
                bits.append(str(setup))
            f = _num(g.get("focal_mm") or g.get("lens_focal_mm") or g.get("implied_focal_mm"))
            text = ", ".join(bits) + (f" ({f:.0f} mm)" if f and bits and f"{f:.0f} mm" not in ", ".join(bits)
                                      else (f"{f:.0f} mm" if f and not bits else ""))
            if text and text not in seen:
                seen.append(text)
    return "; ".join(seen)


def _minutes(s: float) -> str:
    m = s / 60
    if m < 1:
        return f"{s:.0f} s"
    if m < 100:
        return f"{m:.0f} min" if abs(m - round(m)) < 0.05 or m >= 10 else f"{m:.1f} min"
    h, mm = divmod(round(m), 60)
    return f"{h} h {mm:02d} min"


def _frame_list(run: Path) -> dict | None:
    """cometproc's locate.json: every frame it used, with its exposure; as a report with a total."""
    d = _read(outputs.find(run, "locate.json"))
    fl = d.get("frame_list") if isinstance(d, dict) else None
    if not isinstance(fl, list) or not fl:
        return None
    total = sum(_num(f.get("exposure_s")) or 0 for f in fl if isinstance(f, dict))
    return {"frames": len(fl), **({"total_exposure_s": total} if total else {})}


def _exposure_line(reports: list[dict], session: dict) -> str:
    """Total exposure and frames, as the run's report gives them."""
    for rep in reports:
        total, frames = _num(rep.get("total_exposure_s")), _num(rep.get("frames") if not isinstance(
            rep.get("frames"), (list, dict)) else None)
        if total or frames:
            bits = []
            if total:
                bits.append(f"{_minutes(total)} total exposure")
            if frames:
                bits.append(f"{frames:.0f} frames")
            return " in ".join(bits) if len(bits) == 2 else bits[0]
        st = rep.get("stack")
        if isinstance(st, dict) and (_num(st.get("frames_contributing")) or _num(st.get("frames_total"))):
            used, of = _num(st.get("frames_contributing")), _num(st.get("frames_total"))
            ms = _num(rep.get("exposure_ms"))
            text = (f"the best {used:.0f} of {of:.0f} frames" if used and of and used < of
                    else f"{(used or of):.0f} frames")
            return text + (f", {ms:g} ms each" if ms else "")
        used = _num(rep.get("frames_used"))
        if used:
            return f"{used:.0f} frames"
    return ""


def _dates_line(session: dict, run: runs.Run | None) -> str:
    nights = [n for n in (session.get("nights") or []) if isinstance(n, str) and _DATE.match(n)]
    if not nights and isinstance(session.get("date"), str) and _DATE.match(session["date"]):
        nights = [session["date"]]
    if not nights and run is not None and _DATE.match(run.base[:10] if run.base else ""):
        nights = [run.base[:10]]
    nights = sorted(set(nights))
    if not nights:
        return ""
    if len(nights) == 1:
        return nights[0]
    return f"{len(nights)} nights, {nights[0]} to {nights[-1]}"


def facts(picture) -> dict:
    """What a caption can say about a picture, from its run's records: target, gear, exposure, dates, tool,
    version, each "" when the records don't say; and the sample it is of, if any."""
    picture = Path(picture)
    run = run_folder(picture)
    out = {"target": "", "gear": "", "exposure": "", "dates": "", "tool": "", "version": "",
           "sample": runs.sample_of(run) if run is not None else None}
    if run is None:
        return out
    session = _read(run / "session.json")
    session = session if isinstance(session, dict) else {}
    parsed = runs.parse_run(run)
    reports = _reports(picture, run)
    comet = _frame_list(run)
    out["target"] = _clean(str(session.get("object") or session.get("target") or session.get("planet")
                               or (_target_folder(run) or "")))
    out["tool"] = str(session.get("tool") or "")
    out["version"] = str(session.get("version") or (parsed.version if parsed else ""))
    out["gear"] = _clean(_gear_line(_gear_records(session, run, reports)))
    out["exposure"] = _exposure_line(reports + ([comet] if comet else []), session)
    out["dates"] = _dates_line(session, parsed)
    return out


def _target_folder(run: Path) -> str | None:
    """The target's folder name: the one right under `_processed`."""
    parts = run.parts
    return parts[parts.index(PROCESSED) + 1] if PROCESSED in parts[:-1] else None


def _clean(text: str) -> str:
    """No path in a caption: a value that looks like one is dropped."""
    return "" if ("/" in text or "\\" in text) else text.strip()


def caption(f: dict) -> str:
    """The caption, one line a fact, the lines with no value left out."""
    lines = [f.get("target", "")]
    if f.get("sample"):
        lines.append(f"{f['sample'].note}.")
    if f.get("gear"):
        lines.append(f"Gear: {f['gear']}")
    if f.get("exposure"):
        lines.append(f"Exposure: {f['exposure']}")
    if f.get("dates") and f.get("sample") != runs.SYNTHETIC:
        lines.append(f"Taken: {f['dates']}")
    if f.get("tool"):
        lines.append(f"Processed with AstroProc ({f['tool']}" + (f" {f['version']})" if f.get("version") else ")"))
    return "\n".join(ln for ln in lines if ln)


# ============================================================================ the picture
def size_for(w: int, h: int, longest: int) -> tuple[int, int]:
    """The exported size: the longest side `longest`, never larger than the picture is."""
    big = max(w, h)
    if longest <= 0 or big <= longest:
        return w, h
    k = longest / big
    return max(1, round(w * k)), max(1, round(h * k))


def sharpen(a, amount: float = 0.35, sigma: float = 0.6):
    """A light unsharp mask for a shrunk picture (H x W or H x W x C): `amount` of the detail finer
    than a Gaussian of `sigma` pixels added back. Levels of 0 to 255, not rounded yet (`eight_bit` does that)."""
    import numpy as np
    x = a.astype(np.float32)
    r = 2
    t = np.arange(-r, r + 1, dtype=np.float32)
    k = np.exp(-t * t / (2 * sigma * sigma))
    k /= k.sum()
    pad = [(r, r), (r, r)] + [(0, 0)] * (x.ndim - 2)
    p = np.pad(x, pad, mode="edge")
    blur = sum(k[i] * p[i:i + x.shape[0]] for i in range(2 * r + 1))
    blur = sum(k[i] * blur[:, i:i + x.shape[1]] for i in range(2 * r + 1))
    return np.clip(x + amount * (x - blur), 0, 255)


def eight_bit(a):
    """Levels of 0 to 255 rounded to 8 bits, with half a level of noise, so that a smooth part shows no steps (#1626).
    What is a whole level already stays as it is. A copy of astrocore/dither.py, because the window doesn't import
    astrocore: change both together."""
    import numpy as np
    x = np.clip(a.astype(np.float32), 0, 255)
    n = np.random.default_rng(1626).normal(0, 0.5, x.shape[:2]).astype(np.float32)
    level = np.rint(x)
    n = n if x.ndim == 2 else n[..., None]
    return np.clip(np.where(np.abs(x - level) > 1e-3, np.floor(x + n + 0.5), level), 0, 255).astype(np.uint8)


def file_name(f: dict, picture, longest: int) -> str:
    """The exported file's name: the target, the picture's look and the size, safe on every system."""
    target = f.get("target") or "picture"
    look = Path(picture).stem
    name = f"{target} - {look} - {longest}px" if longest else f"{target} - {look}"
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .") + ".jpg"


def xmp_packet(f: dict) -> bytes:
    """The only metadata the exported picture carries: the tool, its version and the target."""
    from xml.sax.saxutils import escape
    tool = f"{f.get('tool') or 'AstroProc'} {f.get('version') or ''}".strip()
    target = " - ".join(t for t in (f.get("target") or "", "synthetic sample" if f.get("sample") == runs.SYNTHETIC else "") if t)
    target = escape(target)
    body = (f'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
            f'<rdf:Description rdf:about="" xmlns:xmp="http://ns.adobe.com/xap/1.0/" '
            f'xmlns:dc="http://purl.org/dc/elements/1.1/">'
            f'<xmp:CreatorTool>{escape(tool)}</xmp:CreatorTool>'
            + (f'<dc:title><rdf:Alt><rdf:li xml:lang="x-default">{target}</rdf:li></rdf:Alt></dc:title>'
               if target else "")
            + '</rdf:Description></rdf:RDF></x:xmpmeta>')
    return (b'<?xpacket begin="\xef\xbb\xbf" id="W5M0MpCehiHzreSzNTczkc9d"?>' + body.encode("utf-8")
            + b'<?xpacket end="w"?>')


def segments(data: bytes):
    """A JPEG's segments before its image data: (start, end, marker)."""
    i = 2
    while i + 4 <= len(data) and data[i] == 0xFF:
        m = data[i + 1]
        if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7:
            i += 2
            continue
        n = struct.unpack(">H", data[i + 2:i + 4])[0]
        if m == 0xDA:
            return
        yield i, i + 2 + n, m
        i += 2 + n


def only_ours(data: bytes, f: dict, icc: bytes) -> bytes:
    """A JPEG as Qt wrote it, keeping its JFIF header and dropping every other metadata segment (comments,
    EXIF, any APP segment, a profile), with the XMP of `xmp_packet` and the ICC profile `icc` added."""
    if data[:2] != b"\xff\xd8":
        raise ValueError("not a JPEG")
    if len(icc) > 65519:
        raise ValueError("the colour profile is too large for one JPEG segment")
    segs = list(segments(data))
    end = segs[-1][1] if segs else 2
    head = [data[s:e] for s, e, m in segs if m == 0xE0]
    rest = [data[s:e] for s, e, m in segs if not (0xE0 <= m <= 0xEF or m == 0xFE)]
    pkt = xmp_packet(f)
    xmp = b"\xff\xe1" + struct.pack(">H", 2 + len(XMP_HEADER) + len(pkt)) + XMP_HEADER + pkt
    prof = b"\xff\xe2" + struct.pack(">H", 2 + 12 + 2 + len(icc)) + b"ICC_PROFILE\0\x01\x01" + icc
    return b"".join([data[:2], *head, xmp, prof, *rest, data[end:]])
