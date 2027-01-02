"""The edits that `deepskyproc adjust` offers for a finished picture."""
import copy
import io
import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from deepskyproc import adjust  # noqa: E402  (before astrocore: it finds the folder that holds it)
from deepskyproc.config import DEFAULTS  # noqa: E402
from astrocore import adjust as live_adjust  # noqa: E402
from astrocore import finish, keep, layout, limits, render  # noqa: E402
from astrocore.events import Reporter  # noqa: E402


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    """A small finished picture: coloured stars and a nebula."""
    tmp = tmp_path_factory.mktemp("finished")
    rng = np.random.default_rng(8)
    h, w = 360, 540
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    img = 0.02 + (0.1 * np.exp(-((xx - 270) ** 2 + (yy - 180) ** 2) / 5000) * (1 + 0.3 * np.sin(xx / 6)))[..., None] * [1, .4, .5]
    for _ in range(70):
        x, y, peak = rng.uniform(12, w - 12), rng.uniform(12, h - 12), 0.03 * 10 ** rng.uniform(0, 1.5)
        img += (peak * np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / 6))[..., None] * [rng.uniform(.5, 1.5), 1, rng.uniform(.5, 1.5)]
    render.write_float(tmp / "combined_float32.tif", (img + rng.normal(0, 0.001, img.shape)).astype(np.float32))
    s = copy.deepcopy(DEFAULTS)
    s["finish"].update(chart=False, colour="matrix", crop="none")
    s["platesolve"]["enabled"] = False
    finish.finish_one(tmp / "combined_float32.tif", tmp, s, Reporter("test"), None)
    return tmp / "finished"


def other_value(e: dict):
    if e["type"] == "bool":
        return not e["value"]
    if e.get("choices"):
        return next(c for c in e["choices"] if c != e["value"])
    return e["max"] if e["max"] - e["value"] > e["value"] - e["min"] else e["min"]


def check_the_edits(folder, only=None):
    """Every edit changes the looks that it says and no other. only: the group to check."""
    tool = adjust.tool()
    redraw = tool.redraw(keep.Kept(keep.find(folder)))
    looks, groups = tool.fits(redraw.kept)
    run = {**DEFAULTS["finish"], **redraw.kept.meta["finish"]}

    def drawn(look, **changes):
        return redraw.draw(look, tool.resolve({**run, **changes}))[0]
    plain = {look: drawn(look) for look in looks}
    for g in tool.described(tool.resolve(run), [g for g in groups if only in (None, g["name"])]):
        for e in g["edits"]:
            values = {f"finish.{k}": v for k, v in tool.resolve(run).items()}
            on = {}                                   # what else has to be set for this one to do anything
            for need in e.get("depends_on", []):
                if not limits.holds(need, values):
                    on[need["key"].partition(".")[2]] = need["values"][0]
            base = plain if not on else {look: drawn(look, **on) for look in looks}
            for look in looks:
                moved = np.abs(drawn(look, **on, **{e["key"].partition(".")[2]: other_value(e)}) - base[look]).mean() * 255
                if e["key"] == "finish.apart":          # by itself it changes next to nothing: the stars start as they were
                    assert 0 < moved < 0.3, (look, moved)
                    continue
                own_stars = look == "eye" and e["key"] in ("finish.star_colour", "finish.star_colour_amount")
                if (g["looks"] and look not in g["looks"]) or own_stars or e.get("unseen"):
                    assert moved == 0, (e["key"], look)
                else:
                    assert moved > 0.02, (e["key"], look, moved)
    return looks, groups


def test_every_edit_changes_the_looks_that_it_says_and_no_other(folder):
    looks, groups = check_the_edits(folder)
    assert (looks, groups) == (adjust.LOOKS, adjust.GROUPS), "no lines, no recipe for them"


def lines_stack() -> np.ndarray:
    """A picture of three lines, SII in red, H-alpha in green and OIII in blue, each with a nebula of its own and one
    that all have."""
    rng = np.random.default_rng(9)
    h, w = 360, 540
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    img = np.full((h, w, 3), 0.02, np.float32)
    for k, x0 in enumerate((130, 270, 410)):
        img[..., k] += 0.03 * np.exp(-((xx - x0) ** 2 + (yy - 120) ** 2) / 4000) + 0.02 * np.exp(-((xx - 270) ** 2 + (yy - 270) ** 2) / 4000)
    for _ in range(70):
        x, y, peak = rng.uniform(12, w - 12), rng.uniform(12, h - 12), 0.03 * 10 ** rng.uniform(0, 1.5)
        img += (peak * np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / 6))[..., None]
    return (img + rng.normal(0, 0.001, img.shape)).astype(np.float32)


def test_a_mono_camera_s_lines_have_a_recipe_of_their_own(tmp_path):
    render.write_float(tmp_path / "combined_float32.tif", lines_stack())
    s = copy.deepcopy(DEFAULTS)
    s["finish"].update(chart=False, crop="none")
    s["platesolve"]["enabled"] = False
    finish.finish_one(tmp_path / "combined_float32.tif", tmp_path / "sho", s, Reporter("test"), None, palette="SHO")
    _, groups = check_the_edits(tmp_path / "sho", "palette")
    edits = {e["key"].partition(".")[2]: e for e in groups[-1]["edits"]}
    assert list(edits) == ["palette", "palette_ha", "palette_oiii", "palette_sii"]
    assert edits["palette"]["choices"] == ["own", "HSO", "OHS", "HOO", "dynamic"]


def test_a_dual_band_filter_s_lines_have_a_picture_and_a_recipe_of_their_own(folder, tmp_path):
    """The recipe for the lines changes their picture only."""
    k = keep.Kept(keep.find(folder))
    shutil.copy(keep.find(folder), layout.to(tmp_path, f"finish/{keep.FILE}"))
    x = k.pictures["clean"]
    keep.write(tmp_path, {"clean": np.repeat(np.repeat(x[..., [0, 2, 2]], 2, 0), 2, 1)}, np.ones((360, 540), bool), k.noise,
               None, {"palette": "HOO", "ranges": {"Ha": [0, 0.05], "OIII": [0, 0.02]}}, keep.LINES_FILE)
    looks, groups = check_the_edits(tmp_path, "palette")
    assert list(looks) == [*adjust.LOOKS, "hoo"] and [e["key"] for e in groups[-1]["edits"]] == \
        ["finish.palette", "finish.palette_ha", "finish.palette_oiii"]


def test_the_command_opens_a_run_and_draws_it(folder):
    asks = [{"id": 1, "op": "open", "folder": str(folder)}, {"id": 2, "op": "draw", "look": "hdr", "width": 200},
            {"id": 3, "op": "quit"}]
    r = subprocess.run([sys.executable, "-m", "deepskyproc", "adjust", "--root", str(folder)], text=True, timeout=120,
                       capture_output=True, cwd=Path(__file__).resolve().parents[1], input="\n".join(map(json.dumps, asks)))
    said = [json.loads(x) for x in r.stdout.splitlines()]
    assert r.returncode == 0 and said[0]["event"] == "ready", r.stderr
    assert [x["name"] for x in said[1]["result"]["looks"] if x["made"]] == ["natural", "hdr", "enhanced"] and said[2]["result"]["width"] == 270


def test_the_file_is_as_the_server_says_when_it_is_gone(tmp_path):
    srv = live_adjust.Server(adjust.tool(), "0", io.StringIO())
    assert not srv.handle({"id": 1, "op": "open", "folder": str(tmp_path)})["ok"]


def test_a_look_is_kept_as_a_preset_and_put_on_another_picture(folder, tmp_path, monkeypatch):
    from astrocore import presets
    monkeypatch.setenv("ASTRO_PRESETS", str(tmp_path / "presets.json"))
    srv = live_adjust.Server(adjust.tool(), "0", io.StringIO())
    assert not srv.handle({"id": 1, "op": "presets"})["ok"], "no picture is open"

    def ask(op, **req):
        return srv.handle({"id": 1, "op": op, **req})
    assert ask("open", folder=str(folder))["result"]["presets"] is True
    look = {"finish.saturation": 1.8, "finish.star_reduction": 0.3, "finish.stretch_method": "ghs", "finish.apart": True}
    assert ask("save_preset", name="Mine", set=look)["result"] == {"saved": "Mine", "set": look}, "what differs from the defaults"
    assert ask("save_preset", name="mine", set={"finish.saturation": 1.1})["result"] == {"exists": True}
    assert presets.get("deepskyproc", "mine", {})["finish"]["saturation"] == 1.8
    assert ask("save_preset", name="mine", set={**look, "finish.saturation": 1.6}, replace=True)["ok"]
    for name, wrong in (("no: colon", look), ("stretch-strong", look), ("Empty", {})):
        assert not ask("save_preset", name=name, set=wrong)["ok"], name
    found = {p["name"]: p for p in ask("presets")["result"]["presets"]}
    assert found["mine"] == {"name": "mine", "builtin": False, "set": {**look, "finish.saturation": 1.6}, "unseen": []}
    strong = finish.STRETCH_PRESETS["strong"]
    assert found["stretch-strong"]["set"] == {f"finish.{k}": strong[k] for k in ("stretch_level", "sky_level", "shadows_mad")}
    assert found["noise-strong"] == {"name": "noise-strong", "builtin": True, "set": {"finish.denoise": 1.7, "finish.colour_denoise": 2.2},
                                     "unseen": []}
    over = cli_settings(["--preset", "mine"])["finish"]
    assert all(over[k.partition(".")[2]] == v for k, v in found["mine"]["set"].items()), "a run takes it too"


def cli_settings(argv) -> dict:
    from deepskyproc import cli
    return cli._settings(cli.build_parser().parse_args(["finish", "--root", ".", *argv]))
