"""The edits that `deepskyproc adjust` offers for a finished picture."""
import copy
import io
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from deepskyproc import adjust  # noqa: E402  (before astrocore: it finds the folder that holds it)
from deepskyproc.config import DEFAULTS  # noqa: E402
from astrocore import adjust as live_adjust  # noqa: E402
from astrocore import finish, keep, limits, render  # noqa: E402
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
    finish.finish_one(tmp / "combined_float32.tif", tmp / "finished", s, Reporter("test"), None)
    return tmp / "finished"


def other_value(e: dict):
    if e["type"] == "bool":
        return not e["value"]
    if e.get("choices"):
        return next(c for c in e["choices"] if c != e["value"])
    return e["max"] if e["max"] - e["value"] > e["value"] - e["min"] else e["min"]


def test_every_edit_changes_the_looks_that_it_says_and_no_other(folder):
    tool = adjust.tool()
    redraw = tool.redraw(keep.Kept(folder / keep.FILE))
    run = {**DEFAULTS["finish"], **redraw.kept.meta["finish"]}

    def drawn(look, **changes):
        return redraw.draw(look, tool.resolve({**run, **changes}))[0]
    plain = {look: drawn(look) for look in tool.looks}
    for g in tool.described(tool.resolve(run)):
        for e in g["edits"]:
            values = {f"finish.{k}": v for k, v in tool.resolve(run).items()}
            on = {}                                   # what else has to be set for this one to do anything
            for need in e.get("depends_on", []):
                if not limits.holds(need, values):
                    on[need["key"].partition(".")[2]] = need["values"][0]
            base = plain if not on else {look: drawn(look, **on) for look in tool.looks}
            for look in tool.looks:
                moved = np.abs(drawn(look, **on, **{e["key"].partition(".")[2]: other_value(e)}) - base[look]).mean() * 255
                if e["key"] == "finish.apart":          # by itself it changes next to nothing: the stars start as they were
                    assert 0 < moved < 0.3, (look, moved)
                    continue
                own_stars = look == "eye" and e["key"] in ("finish.star_colour", "finish.star_colour_amount")
                if (g["looks"] and look not in g["looks"]) or own_stars:
                    assert moved == 0, (e["key"], look)
                else:
                    assert moved > 0.02, (e["key"], look, moved)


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
