"""deepskyproc runs end to end on synthetic nights (an astronomy camera's FITS and a DSLR's raws), and
what it stacks is the sky the generator says it drew: the stars where the reference frame's known offset
and rotation put them, and the same picture once the noise is smoothed away. No internet (made-up stars)."""
import csv
import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

DEV = Path(__file__).resolve().parents[1]
TOOLS = DEV.parent
sys.path.insert(0, str(DEV))
sys.path.insert(0, str(TOOLS / "astrocore"))
import synthetic_night as S  # noqa: E402
from astrocore import layout  # noqa: E402

NIGHTS = {
    "fits": dict(camera="ZWO ASI2600MC Pro", optic="Sky-Watcher Esprit 100ED", clouds=1, trails=1, rotation=1.5),
    "dslr": dict(camera="Canon EOS 4000D", optic="Sky-Watcher Evostar 72ED", trails=1),
}


def run_deepskyproc(out: Path, *more: str) -> str:
    """deepskyproc in auto: it matches the night's gear setup itself."""
    env = dict(os.environ, ASTRO_GEAR=str(out / "synthetic_gear.json"))
    cmd = [sys.executable, "-m", "deepskyproc", "run", "--root", str(out / "library"), "--workers", "1", *more]
    r = subprocess.run(cmd, cwd=TOOLS / "deepskyproc", env=env, capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]
    return r.stdout + r.stderr


@pytest.mark.parametrize("kind", sorted(NIGHTS))
def test_deepskyproc_stacks_the_sky_the_generator_drew(tmp_path, kind):
    from astrocore import readers as R
    from scipy import ndimage
    n = S.Night(**NIGHTS[kind], random_stars=True, frames=6, darks=3, flats=3, bias=3, seed=11)
    t = S.make_night(n, tmp_path)
    assert t["first_light_measured"]["stars"] >= 20
    log = run_deepskyproc(tmp_path)
    assert "Done." in log
    # the gear: FITS frames carry the telescope's focal length (FOCALLEN) and match the setup by it (#55);
    # DNG raws from a camera on a telescope carry none and match the camera's locked setup
    gear = json.loads(next((tmp_path / "library" / "_processed").rglob("gear.json")).read_text())
    (group,) = gear["groups"].values()
    assert group["setup"] == t["setup"]["name"] and group["mismatches"] == [] and gear["mismatches"] == []
    assert group["how"] == ("telescope focal length" if kind == "fits" else "camera locked")
    # the flat check: the night's flat explains the lights' vignetting better than no flat. The FITS lights
    # carry a camera offset and no PEDESTAL, which used to hide their vignetting (#56)
    (plan,) = csv.DictReader(next((tmp_path / "library" / "_processed").rglob("calibration_plan.csv"))
                             .open(newline="", encoding="utf-8"))
    no_flat = float(re.search(r"no flat \(([\d.]+|inf)\)", plan["flat_alternatives"]).group(1))
    assert float(plan["flat_score"]) < no_flat and "CHECK flat" not in log, (plan, log[-2000:])
    ref = re.search(r"(\d+) frames aligned to (Light_\d+\.\w+)", log)
    assert ref and int(ref.group(1)) >= 5, log[-2000:]
    stack = next((tmp_path / "library" / "_processed").rglob("stacks/*/linear/stack.fits"))
    assert list((tmp_path / "library" / "_processed").rglob("linear/linear_*.fits"))
    img, _ = R.read_fits_data(stack)
    green = np.asarray(img[1], float)

    fr = next(f for f in t["frames"] if f["file"] == ref.group(2))
    p = t["pointing"]
    pt = S.Pointing(p["ra"], p["dec"], p["scale_arcsec_px"], p["angle_deg"], p["width"], p["height"])
    move = {"dx": fr["dx"], "dy": fr["dy"], "rot": fr["rot_deg"]}

    # the stars: centroids within a third of a pixel of where the truth puts them
    stars = sorted(t["stars"], key=lambda s: -s["e_s"][1])[:40]
    xs, ys = S.transform(np.array([s["x"] for s in stars]), np.array([s["y"] for s in stars]), move, pt)
    errs = []
    for x, y in zip(xs, ys, strict=True):
        if not (10 < x < pt.w - 10 and 10 < y < pt.h - 10):
            continue
        x0, y0 = int(round(x)), int(round(y))
        cut = green[y0 - 4:y0 + 5, x0 - 4:x0 + 5]
        cut = np.clip(cut - np.median(green[y0 - 9:y0 + 10, x0 - 9:x0 + 10]), 0, None)
        if cut.sum() <= 0:
            continue
        yy, xx = np.mgrid[-4:5, -4:5]
        errs.append(math.hypot((cut * xx).sum() / cut.sum() + x0 - x, (cut * yy).sum() / cut.sum() + y0 - y))
    assert len(errs) >= 10 and float(np.median(errs)) < 0.3, errs

    # the picture: the truth sky, seen from the reference frame, matches the smoothed stack (gain, sky
    # level and any leftover gradient fitted away)
    sky, _ = R.read_fits_data(next((tmp_path / "truth").rglob("sky.fits")))
    want = S.warp_object(np.asarray(sky, np.float32), move, pt)[1]
    m = 12
    g = ndimage.gaussian_filter(green, 2)[m:-m, m:-m]
    w = ndimage.gaussian_filter(want, 2)[m:-m, m:-m]
    yy, xx = np.mgrid[0:g.shape[0], 0:g.shape[1]]
    a = np.column_stack([w.ravel(), np.ones(w.size), xx.ravel(), yy.ravel()])
    coef, *_ = np.linalg.lstsq(a, g.ravel(), rcond=None)
    corr = np.corrcoef(w.ravel(), g.ravel() - a[:, 1:] @ coef[1:])[0, 1]
    assert coef[0] > 0 and corr > 0.5, corr


@pytest.mark.thorough         # each push: deepskyproc/tests/test_channels.py
def test_a_mono_camera_s_filters_become_one_picture_each_and_one_together(tmp_path):
    """#1307: a night through three narrow filters whose nebulae differ and whose flats have dust in different places.
    Every filter is calibrated with its own flat, stacked by itself, and stands in the right colour of the SHO picture."""
    from astrocore import readers as R
    from scipy import ndimage
    n = S.Night(camera="ZWO ASI1600MM Pro", optic="Sky-Watcher Esprit 100ED", random_stars=True, frames=5, darks=3, flats=3,
                bias=3, exposure=300.0, object="nebula", object_sb=19.0, sky_mag=21.0, mag_limit=19.0, size=(600, 440),
                filters=["Ha", "OIII", "SII"], seed=11)
    t = S.make_night(n, tmp_path)
    log = run_deepskyproc(tmp_path)
    plan = list(csv.DictReader(next((tmp_path / "library" / "_processed").rglob("calibration_plan.csv"))
                               .open(newline="", encoding="utf-8")))
    for row in plan:
        assert "CHECK flat" not in row["notes"], row
    assert {b: b in row["flat"] for b in n.filters for row in plan if f"+{b}_" in row["group"]} == dict.fromkeys(n.filters, True), plan
    (night,) = (tmp_path / "library" / "_processed").glob("*/combined_processed-*")
    assert {p.name.split("+")[1] for p in night.glob("*+*")} == {"Ha", "OIII", "SII", "HOO", "SHO"}, log[-3000:]

    p, ref = t["pointing"], re.search(r"\+Ha_\S+: \d+ frames aligned to (Light_\d+\.\w+)", log).group(1)
    pt = S.Pointing(p["ra"], p["dec"], p["scale_arcsec_px"], p["angle_deg"], p["width"], p["height"])
    fr = next(f for f in t["frames"] if f["file"] == ref)
    move = {"dx": fr["dx"], "dy": fr["dy"], "rot": fr["rot_deg"]}

    def smooth(a):
        return ndimage.gaussian_filter(np.asarray(a, float), 3)[20:-20, 20:-20].ravel()
    truth = {}
    for b in n.filters:
        sky, _ = R.read_fits_data(next((tmp_path / "truth").rglob(f"sky_{b}.fits")))
        truth[b] = smooth(S.warp_object(np.asarray(np.stack([sky] * 3), np.float32), move, pt)[1])
    img, _ = R.read_fits_data(next(night.glob("*+SHO/linear/combined.fits")))
    for k, b in enumerate(("SII", "Ha", "OIII")):
        like = {f: np.corrcoef(smooth(img[k]), v)[0, 1] for f, v in truth.items()}
        assert max(like, key=like.get) == b and like[b] > 0.9, (b, like)
    done = sorted(q.parent.parent.name.split("+")[1] for q in night.glob("*/finished/natural.jpg"))
    assert done == ["HOO", "Ha", "OIII", "SHO", "SII"]


@pytest.mark.thorough         # each push: deepskyproc/tests/test_panels.py
def test_a_mosaic_s_panels_become_one_even_picture(tmp_path):
    """#1309: four panels, each with its own frames. Every star of the joined picture is where the whole field has it, and
    the nebula across the seams is as bright as the truth says."""
    from astrocore import readers as R
    from scipy import ndimage
    from scipy.spatial import cKDTree
    n = S.Night(camera="ZWO ASI2600MC Pro", optic="Sky-Watcher Esprit 100ED", random_stars=True, frames=5, darks=3, flats=3,
                bias=3, exposure=300.0, object="nebula", object_sb=19.0, sky_mag=21.0, mag_limit=19.0, size=(700, 500),
                panels=(2, 2), seed=1)
    t = S.make_night(n, tmp_path)
    log = run_deepskyproc(tmp_path, "--set", "integrate.mosaic=on")
    (run,) = (tmp_path / "library" / "_processed").glob("*/combined_processed-*")
    rep = json.loads(layout.at(run / "550mm", "report.json").read_text(encoding="utf-8"))
    assert len(rep["mosaic"]["panels"]) == 4 and rep["frames"] == 20, log[-3000:]
    assert layout.at(run / "550mm", "finish/natural.jpg").exists()
    img, _ = R.read_fits_data(layout.at(run / "550mm", "combined.fits"))
    green = np.asarray(img[1], float)
    view = t["pointing"]
    assert green.shape[1] > 0.98 * view["width"] and green.shape[0] > 0.98 * view["height"], green.shape

    # its brightest spots, against the truth's stars: one turn, scale and shift lays all of them on each other
    smooth = ndimage.gaussian_filter(green, 1)
    peak = (smooth == ndimage.maximum_filter(smooth, 9)) & (smooth > np.percentile(smooth, 99))
    at = np.argwhere(peak)[:, ::-1]
    at = at[np.argsort(-smooth[at[:, 1], at[:, 0]])][:150].astype(float)
    stars = np.array([(q["x"], q["y"]) for q in sorted(t["stars"], key=lambda q: -q["e_s"][1])[:400]])
    tree = cKDTree(at)
    fit = np.array([[1, 0], [0, 1], [(green.shape[1] - view["width"]) / 2, (green.shape[0] - view["height"]) / 2]], float)
    for near in (25, 12, 6, 3, 2, 2):
        d, i = tree.query(np.column_stack([stars, np.ones(len(stars))]) @ fit)
        ok = d < near
        fit = np.linalg.lstsq(np.column_stack([stars[ok], np.ones(ok.sum())]), at[i[ok]], rcond=None)[0]
    assert ok.sum() > 100 and np.median(d[ok]) < 0.6, (ok.sum(), np.median(d[ok]))           # (whole pixels)

    # the picture itself, the sky's level and an even slope left out
    sky, _ = R.read_fits_data(next((tmp_path / "truth").rglob("sky.fits")))
    back = np.linalg.inv(fit[:2].T)
    want = ndimage.affine_transform(np.asarray(sky[1], float), back[::-1, ::-1], (-back @ fit[2])[::-1], green.shape, order=1)
    m = 30
    g, w = (ndimage.gaussian_filter(v, 4)[m:-m, m:-m] for v in (green, want))
    yy, xx = np.mgrid[0:g.shape[0], 0:g.shape[1]]
    a = np.column_stack([w.ravel(), np.ones(w.size), xx.ravel() / g.shape[1], yy.ravel() / g.shape[0]])
    keep = w.ravel() < np.percentile(w, 97)                                      # (the nebula, not the stars)
    coef, *_ = np.linalg.lstsq(a[keep], g.ravel()[keep], rcond=None)
    off = (g.ravel() - a @ coef).reshape(g.shape) / (coef[0] * np.ptp(w.ravel()[keep]))
    near_seam = np.zeros(g.shape, bool)
    near_seam[abs(yy - g.shape[0] / 2) < 60] = near_seam[abs(xx - g.shape[1] / 2) < 60] = True
    left = np.abs(off.ravel()[keep & near_seam.ravel()])
    print("mosaic: median and 95 % difference across the seams", np.median(left), np.percentile(left, 95), "stars", ok.sum(), np.median(d[ok]))
    assert np.median(left) < 0.03 and np.percentile(left, 95) < 0.12


FAKE_ASTAP = r'''
# stand-in for ASTAP (#1226): solves a half-resolution picture of the synthetic night by finding which
# frame's star pattern it shows (the stack keeps its reference frame's pixels) and answering with that
# frame's true solution; anything else (a cropped finished picture) is "not solved".
import json, sys
from pathlib import Path
import numpy as np
from scipy import ndimage
sys.path.insert(0, {astrocore!r})
from astrocore import readers
a = sys.argv[1:]
o = a[a.index("-o") + 1]
img, _ = readers.read_fits_data(Path(a[a.index("-f") + 1]))
img = np.asarray(img, float)
img = img if img.ndim == 2 else img.mean(axis=0)
pk = (img == ndimage.maximum_filter(img, 5)) & (img > np.percentile(img, 99.7))
py, px = np.nonzero(pk)
truth = json.loads(Path({truth!r}).read_text())
best, hits = None, 0
for f in truth:
    s = np.asarray(f["stars"])
    if not len(px):
        break
    d = np.hypot(s[:, None, 0] - px[None], s[:, None, 1] - py[None]).min(axis=1)
    n = int((d < 1.5).sum())
    if n > hits:
        best, hits = f, n
if best is None or hits < 8 or img.shape != tuple(best["shape"]):
    open(o + ".ini", "w").write("PLTSOLVD=F\nERROR=no match\n")
    sys.exit(1)
k = best["wcs"]
open(o + ".ini", "w").write("PLTSOLVD=T\n" + "".join(f"{{n}}={{v}}\n" for n, v in k.items()))
'''


def _frame_wcs(pt, fr):
    """A frame's true solution at half resolution (ASTAP's picture): sky-grid pixel s -> frame pixel
    f = R (s - c) + c + d, so its CD is the pointing's times R^-1."""
    a = math.radians(fr["rot_deg"])
    rot = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
    c = np.array([pt.w / 2, pt.h / 2])
    f0 = rot @ (np.array(pt.crpix) - c) + c + np.array([fr["dx"], fr["dy"]])
    cd = pt.cd() @ np.linalg.inv(rot) * 2
    h0 = (f0 - 0.5) / 2
    return {"CRVAL1": pt.ra, "CRVAL2": pt.dec, "CRPIX1": h0[0] + 1, "CRPIX2": h0[1] + 1,
            "CD1_1": cd[0, 0], "CD1_2": cd[0, 1], "CD2_1": cd[1, 0], "CD2_2": cd[1, 1]}


def test_the_stack_is_placed_on_the_sky(tmp_path):
    """#1226: the plate solve that checks the stack's image scale also writes its sky coordinates into
    stack.fits (pixels unchanged) and report.json; they put the night's stars where they are."""
    from astrocore import readers as R
    from astrocore.platesolve import wcs_from_keys
    from astrocore.render import read_float
    from astrocore.standin import make_program
    n = S.Night(**NIGHTS["fits"], random_stars=True, frames=6, darks=3, flats=3, bias=3, seed=11)
    t = S.make_night(n, tmp_path)
    p = t["pointing"]
    pt = S.Pointing(p["ra"], p["dec"], p["scale_arcsec_px"], p["angle_deg"], p["width"], p["height"])
    stars = sorted(t["stars"], key=lambda s: -s["e_s"][1])[:60]
    sx, sy = np.array([s["x"] for s in stars]), np.array([s["y"] for s in stars])
    truth = []
    for fr in t["frames"]:
        xs, ys = S.transform(sx, sy, {"dx": fr["dx"], "dy": fr["dy"], "rot": fr["rot_deg"]}, pt)
        truth.append({"wcs": _frame_wcs(pt, fr), "stars": np.column_stack([(xs - 0.5) / 2, (ys - 0.5) / 2]).tolist(),
                      "shape": [pt.h // 2, pt.w // 2]})
    (tmp_path / "truth.json").write_text(json.dumps(truth))
    astap = make_program(tmp_path / "astap_cli", FAKE_ASTAP.format(astrocore=str(TOOLS / "astrocore"),
                                                                   truth=str(tmp_path / "truth.json")))
    env = dict(os.environ, ASTRO_GEAR=str(tmp_path / "synthetic_gear.json"))
    cmd = [sys.executable, "-m", "deepskyproc", "run", "--root", str(tmp_path / "library"), "--workers", "1",
           "--set", f"platesolve.astap_path={astap}", "--set", "finish.colour=matrix", "--set", "platesolve.distortion=off"]
    r = subprocess.run(cmd, cwd=TOOLS / "deepskyproc", env=env, capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]
    log = r.stdout + r.stderr
    ref = re.search(r"(\d+) frames aligned to (Light_\d+\.\w+)", log).group(2)
    stack = next((tmp_path / "library" / "_processed").rglob("stacks/*/linear/stack.fits"))
    img, hdr = R.read_fits_data(stack)
    assert np.array_equal(np.moveaxis(np.asarray(img, np.float32), 0, -1),
                          np.nan_to_num(read_float(stack.parent / "stack_float32.tif")))      # the pixels as written
    w = wcs_from_keys(hdr)
    assert w is not None and hdr.get("CTYPE1", "").strip() == "RA---TAN", hdr
    report = json.loads(layout.at(layout.result_of(stack), "report.json").read_text())
    assert report["sky"]["wcs"]["crval"] == pytest.approx(w.as_dict()["crval"])
    fr = next(f for f in t["frames"] if f["file"] == ref)
    xs, ys = S.transform(sx, sy, {"dx": fr["dx"], "dy": fr["dy"], "rot": fr["rot_deg"]}, pt)
    got = w.world2pix(np.column_stack(pt.to_sky(sx, sy)))
    err = np.hypot(got[:, 0] - xs, got[:, 1] - ys)
    assert float(np.max(err)) < 1.0, err
