"""Export for posting (#1230): the caption from a sample result of every tool, with no site, path or file name
in it; the exported JPEG's size, profile and metadata; the box, with real Qt (offscreen).

    python tests/postexport_check.py

data/export_results/processed holds the records (session.json, gear.json, report.json, cometproc's locate.json) of one
finished picture of each tool from the sample library, with the sample's folders replaced by a made-up
user's, to show that no path gets through. The pictures themselves are made here.
"""
import os
import re
import shutil
import struct
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")

from astrogui.core import postexport as PE  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


work = Path(tempfile.mkdtemp(prefix="export_"))
shutil.copytree(HERE / "data" / "export_results" / "processed", work / "_processed")   # (a _processed folder isn't kept in git)
pics = [work / "_processed" / ln for ln in (HERE / "data" / "export_results" / "pictures.txt").read_text().split("\n") if ln]
for p in pics:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"")                       # the caption reads only the records

# ---------------------------------------------------------------- the caption, for every tool
want = {
    "deepskyproc": ("NGC 9999 - Sample Nebula", "Sample 300 mm lens", "16 min total exposure in 8 frames", "2026-01-15"),
    "planetproc": ("Jupiter", "ZWO ASI224MC, Sample planet (2655 mm)", "the best 48 of 80 frames, 5 ms each", "2026-01-10"),
    "solarproc": ("Sun", "Sample Sun", "the best 17 of 30 frames", "2026-05-01"),
    "lunarproc": ("Moon", "Sample Moon", "the best 16 of 30 frames", "2026-05-26"),
    "eclipseproc": ("Solar Eclipse", "Sample DSLR, Sample eclipse (58 mm)", "19 frames", "2026-08-12"),
    "cometproc": ("C2020 F3 NEOWISE", "Sample DSLR, Sample 200 mm lens", "9.6 min total exposure in 22 frames",
                  "2020-07-18"),
}
seen = set()
private = re.compile(r"[\\/]|Pictures|Users|Pat\b|Hallgrim|Reykjav|64\.14|21\.92|\.(jpg|png|tif|ser|dng|json)\b", re.I)
for p in pics:
    f = PE.facts(p)
    cap = PE.caption(f)
    tool = f["tool"]
    seen.add(tool)
    target, gear, exposure, date = want.get(tool, ("?",) * 4)
    check(cap.startswith(target) and gear in cap and exposure in cap and f"Taken: {date}" in cap
          and f"AstroProc ({tool} {f['version']})" in cap, f"{tool}: the caption says what the run did ({cap!r})")
    check(not private.search(cap), f"{tool}: no site, path or file name gets through")
check(seen == set(want), f"a sample result of every tool ({sorted(seen)})")
check(PE.caption(PE.facts(work / "elsewhere.jpg")) == "", "a picture outside any run: nothing to say")
f = PE.facts(pics[0])
check("Gear:" not in PE.caption({**f, "gear": ""}), "a line whose value isn't known is left out")

# ---------------------------------------------------------------- the sample library says that it is synthetic (#1282)
check(not any("ynthetic" in PE.caption(PE.facts(p)) for p in pics), "photos in a folder of your own: no word of a sample")
(work / ".sample.json").write_text('{"recipe": 7, "parts": []}')
for p in pics:
    f = PE.facts(p)
    cap = PE.caption(f).split("\n")
    check(cap[1] == "Synthetic sample: made by a script, not real photos." and not any(c.startswith("Taken") for c in cap)
          and b"synthetic sample</rdf:li>" in PE.xmp_packet(f), f"{f['tool']}: a sample's caption and title say so ({cap[:2]})")
(work / ".sample.json").unlink()

# ---------------------------------------------------------------- rules
check(PE.can_export("a/final.png") and PE.can_export("b/natural.jpg") and PE.can_export("c/hdr.tif")
      and not PE.can_export("d/stack_linear.tif") and not PE.can_export("e/combined_float32.tif")
      and not PE.can_export("f/stack.fits"), "only finished JPEG, PNG and TIFF pictures, not linear ones")
check(PE.size_for(6000, 4000, 2048) == (2048, 1365) and PE.size_for(800, 600, 2048) == (800, 600)
      and PE.size_for(3000, 6000, 1080) == (540, 1080), "the longest side as chosen, never enlarged")
check(PE.inside_processed(work / "_processed" / "Moon") and not PE.inside_processed(work / "out"),
      "never into _processed")
check(PE.file_name({"target": 'M 42: "Orion"'}, "x/natural.jpg", 2048) == "M 42_ _Orion_ - natural - 2048px.jpg",
      "a file name safe on every system")

# ---------------------------------------------------------------- the exported picture (real Qt)
try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    print("skip the picture and the box: PySide6 isn't installed")
else:
    import numpy as np
    from PySide6.QtGui import QImage
    from astrogui.ui import export_dialog as ED
    app = QApplication.instance() or QApplication([])
    rng = np.random.default_rng(1)

    def segs(data):
        return [(m, data[s:e]) for s, e, m in PE.segments(data)]

    src = pics[0].parent / "natural.jpg"
    rgb = (rng.random((900, 1500, 3)) * 255).astype(np.uint8)
    rgb[:, :, 0] = np.linspace(0, 255, 1500)[None, :]
    ED._qimage(rgb).save(str(src), "JPEG", 95)
    raw = src.read_bytes()       # an Exif block with a GPS tag and a comment, to show they're dropped
    exif = b"Exif\0\0MM\0*\0\0\0\x08\0\x01\x88\x25\0\x04\0\0\0\x01\0\0\0\0GPSLatitude 64.14"
    raw = raw[:2] + b"\xff\xe1" + struct.pack(">H", 2 + len(exif)) + exif + b"\xff\xfe\0\x0eIMG_0016.CR2" + raw[2:]
    src.write_bytes(raw)
    out = work / "exports"
    f = PE.facts(src)
    dest = ED.export_picture(src, out, 1080, f)
    img = QImage(str(dest))
    data = dest.read_bytes()
    kinds = [m for m, _ in segs(data)]
    check(img.width() == 1080 and img.height() == 648, f"shrunk to 1080 on its longest side ({img.width()} x {img.height()})")
    check(img.colorSpace().isValid() and img.colorSpace().primaries().name == "SRgb" and 0xE2 in kinds,
          "it carries an sRGB profile")
    meta = [s for m, s in segs(data) if 0xE1 <= m <= 0xEF or m == 0xFE]
    xmp = [s for s in meta if PE.XMP_HEADER in s]
    check(len(meta) == 2 and len(xmp) == 1 and not any(b"Exif" in s or b"GPS" in s for s in meta) and 0xFE not in kinds,
          f"no EXIF, GPS or comment, only its profile and the XMP ({[hex(k) for k in kinds]})")
    x = xmp[0].decode("utf-8", "replace")
    check("deepskyproc 1.22.0" in x and "NGC 9999 - Sample Nebula" in x and "natural" not in x and "IMG_" not in x
          and "Users" not in x, "the XMP says the tool, its version and the target, and nothing else")
    check(dest.name == "NGC 9999 - Sample Nebula - natural - 1080px.jpg" and dest.parent == out, f"named for what it is ({dest.name})")
    again = ED.export_picture(src, out, 1080, f)
    check(again.name.endswith("(2).jpg") and dest.exists(), "a second export doesn't overwrite the first")
    big = ED.export_picture(src, out, 4096, f)
    check(QImage(str(big)).width() == 1500 and "4096px" not in big.name, "never enlarged: kept at its own size")
    try:
        ED.export_picture(src, work / "_processed" / "Moon", 1080, f)
        check(False, "refuses a folder inside _processed")
    except ValueError as e:
        check("_processed" in str(e), f"refuses a folder inside _processed ({e})")
    # a 16-bit TIFF and a grey PNG
    t16 = pics[0].parent / "hdr.tif"
    a16 = (rng.random((500, 700, 3)) * 65535).astype(np.uint16)
    q = QImage(np.dstack([a16, np.full(a16.shape[:2], 65535, np.uint16)]).astype("<u2").tobytes(),
               700, 500, 700 * 8, QImage.Format.Format_RGBA64).convertToFormat(QImage.Format.Format_RGBX64)
    q.save(str(t16), "TIFF")
    d16 = ED.export_picture(t16, out, 350, f)
    back = QImage(str(d16)).convertToFormat(QImage.Format.Format_RGB888)
    check(back.width() == 350 and back.height() == 250, "a 16-bit TIFF exports too")
    # a smooth 16-bit picture, shrunk: no steps of a level in the JPEG (#1626)
    ramp = np.tile(np.linspace(9000, 13000, 1400), (600, 1)).astype("<u2")
    q = QImage(np.dstack([ramp] * 3 + [np.full_like(ramp, 65535)]).tobytes(), 1400, 600, 1400 * 8,
               QImage.Format.Format_RGBA64).convertToFormat(QImage.Format.Format_RGBX64)
    q.save(str(t16), "TIFF")
    line = ED._levels(QImage(str(ED.export_picture(t16, out, 700, f))))[60:240].reshape(180, 700, -1)[..., 0].mean(axis=0)[20:-20]
    off = line - np.polyval(np.polyfit(np.arange(line.size), line, 1), np.arange(line.size))
    check(off.std() < 0.2, f"a smooth picture keeps no steps ({off.std():.2f} of a level left; 0.29 when it is only rounded)")
    grey_src = pics[2]
    grey_src.unlink()
    gsrc = grey_src.with_name("final.png")
    ED._qimage((rng.random((400, 400)) * 255).astype(np.uint8)).save(str(gsrc), "PNG")
    dg = ED.export_picture(gsrc, out, 200, PE.facts(gsrc))
    gi = QImage(str(dg))
    check(gi.isGrayscale() and gi.width() == 200 and gi.colorSpace().isValid(), "a grey picture stays grey, with a profile")
    # sharpening: a shrunk edge stays crisp
    sharp = PE.sharpen(np.tile(np.r_[np.zeros(10), np.full(10, 200)].astype(np.uint8), (5, 1)))
    check(sharp[2, 9] <= 1 and sharp[2, 10] >= 200, "sharpening keeps flat parts flat and steepens an edge")

    # the box
    dlg = ED.ExportDialog(src, settings=ED.AppSettings(Path(os.environ["ASTROGUI_HOME"]) / "s.json"))
    check(dlg.caption.toPlainText() == PE.caption(f), "the box shows the caption to edit")
    dlg.folder.setText(str(work / "exports2"))
    dlg.size.setCurrentIndex(dlg.size.findData(1080))
    saved = dlg.export()
    check(saved is not None and saved.exists() and "Saved" in dlg.result.text(), "Export writes it and says so")
    dlg.copy_caption()
    check(QApplication.clipboard().text() == dlg.caption.toPlainText(), "Copy caption puts it on the clipboard")
    check(dlg.settings.get(ED.FOLDER_KEY) == str(work / "exports2"), "the folder is remembered for next time")
    dlg.folder.setText(str(work / "_processed"))
    check(dlg.export() is None and "_processed" in dlg.result.text(), "the box refuses _processed, saying why")
    check(ED.open_export(work / "x_linear.tif") is None, "no export for a linear file")
    dlg.close()

print(f"\n{'ALL PASSED' if not fails else str(len(fails)) + ' FAILED'}")
sys.exit(1 if fails else 0)
