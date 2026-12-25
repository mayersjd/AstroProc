"""Write the sRGB colour profiles that the finished pictures carry (#1229).

    python dev/make_srgb_icc.py

Two small ICC version 2.1 display profiles, made here from the published numbers so that they are the
same bytes every time (a profile maker writes the time into the header, so two runs would differ) and
free of anyone else's licence:

  astrocore/astrocore/data/sRGB.icc    colour pictures: the sRGB primaries and white of IEC 61966-2-1,
                                       adapted to the profile connection space's D50 white with the
                                       Bradford transform, as ICC.1 asks; the sRGB tone curve
  astrocore/astrocore/data/sGray.icc   grey pictures (a PNG, JPEG or TIFF with one channel can't carry an
                                       RGB profile): the same tone curve, the same white

The tone curve is the sRGB one (a straight part near black, then a power of 2.4), sampled at 1024 points.
"""
from __future__ import annotations

import struct
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "astrocore" / "astrocore" / "data"
DATE = (2026, 12, 25, 0, 0, 0)               # fixed, so the file is the same every time
D50 = (0.9642, 1.0, 0.8249)
# sRGB's primaries, adapted to D50 (Bradford): the colorants every sRGB ICC profile carries
RED = (0.4360747, 0.2225045, 0.0139322)
GREEN = (0.3850649, 0.7168786, 0.0971045)
BLUE = (0.1430804, 0.0606169, 0.7141733)
CURVE_POINTS = 1024
COPYRIGHT = "No copyright: made by AstroProc's dev/make_srgb_icc.py from IEC 61966-2-1's published values (CC0)"


def s15(v: float) -> bytes:
    return struct.pack(">i", int(round(v * 65536)))


def xyz(v) -> bytes:
    return b"XYZ \0\0\0\0" + b"".join(s15(x) for x in v)


def srgb_to_linear(v: float) -> float:
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def curve() -> bytes:
    vals = [round(65535 * srgb_to_linear(i / (CURVE_POINTS - 1))) for i in range(CURVE_POINTS)]
    return b"curv\0\0\0\0" + struct.pack(">I", CURVE_POINTS) + struct.pack(f">{CURVE_POINTS}H", *vals)


def desc(text: str) -> bytes:
    a = text.encode("ascii") + b"\0"
    return (b"desc\0\0\0\0" + struct.pack(">I", len(a)) + a + b"\0\0\0\0" + b"\0\0\0\0"
            + b"\0\0" + b"\0" + b"\0" * 67)


def text(t: str) -> bytes:
    return b"text\0\0\0\0" + t.encode("ascii") + b"\0"


def profile(space: bytes, name: str, tags: list[tuple[bytes, bytes]]) -> bytes:
    """An ICC v2.1 display profile: its header, tag table and tags (one copy of data that tags share)."""
    blobs, table = [], []
    start = 128 + 4 + 12 * len(tags)
    at = start
    seen: dict[bytes, int] = {}
    for sig, data in tags:
        if data not in seen:
            seen[data] = at
            blobs.append(data + b"\0" * (-len(data) % 4))
            at += len(blobs[-1])
        table.append(sig + struct.pack(">II", seen[data], len(data)))
    body = struct.pack(">I", len(tags)) + b"".join(table) + b"".join(blobs)
    size = 128 + len(body)
    head = (struct.pack(">I", size) + b"\0\0\0\0" + bytes([2, 0x10, 0, 0]) + b"mntr" + space + b"XYZ "
            + struct.pack(">6H", *DATE) + b"acsp" + b"\0" * 4 + b"\0" * 4 + b"\0" * 4 + b"\0" * 4 + b"\0" * 8
            + b"\0\0\0\0" + b"".join(s15(x) for x in D50) + b"\0" * 4 + b"\0" * 44)
    assert len(head) == 128
    return head + body


def srgb() -> bytes:
    trc = curve()
    return profile(b"RGB ", "sRGB", [(b"desc", desc("sRGB (IEC 61966-2-1), AstroProc")),
                                     (b"cprt", text(COPYRIGHT)), (b"wtpt", xyz(D50)),
                                     (b"rXYZ", xyz(RED)), (b"gXYZ", xyz(GREEN)), (b"bXYZ", xyz(BLUE)),
                                     (b"rTRC", trc), (b"gTRC", trc), (b"bTRC", trc)])


def sgray() -> bytes:
    return profile(b"GRAY", "sGray", [(b"desc", desc("Grey with the sRGB tone curve, AstroProc")),
                                      (b"cprt", text(COPYRIGHT)), (b"wtpt", xyz(D50)), (b"kTRC", curve())])


def main() -> int:
    for name, data in (("sRGB.icc", srgb()), ("sGray.icc", sgray())):
        (DATA / name).write_bytes(data)
        print(f"wrote {DATA / name} ({len(data)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
