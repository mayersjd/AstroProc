"""The live command that changes a finished picture's look (astrocore.adjust), with a small tool of its own."""
import io
import json
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore import adjust, keep, live  # noqa: E402

H, W = 400, 640
SETTINGS = [{"key": "finish.level", "type": "float", "default": 0.5, "min": 0, "max": 1, "step": 0.1,
             "depends_on": [{"key": "finish.looks", "values": ["plain"]}, {"key": "finish.way", "values": ["a"]}]},
            {"key": "finish.way", "type": "str", "default": "a", "choices": ["a", "b"]}]
GROUPS = [adjust.group("one", "One", ("finish.level", "Level", "How bright")),
          adjust.group("two", "Two", ("finish.way", "Way", "Which way", {"a": "This way"}), text="From a guide", looks=("other",), recipe=True)]


class Flat:
    """Draws a picture that is as bright everywhere as finish.level says."""

    def __init__(self, kept):
        self.kept = kept

    def draw(self, look, fs):
        return np.full((*self.kept.valid.shape, 3), fs["level"], np.float32)


@pytest.fixture
def server(tmp_path):
    x = np.random.default_rng(1).normal(0.1, 0.01, (H, W, 3)).astype(np.float32)
    keep.write(tmp_path, {"clean": x}, np.ones((H, W), bool), 0.01, None, {"finish": {"level": 0.25, "looks": ["other"]},
                                                                           "object": "M 0"})
    tool = adjust.Adjustable({"plain": "Plain", "other": "Other"}, GROUPS, SETTINGS, Flat, defaults={"level": 0.9, "way": "a"})
    return adjust.Server(tool, "1.2.3", io.StringIO()), tmp_path


def ask(srv, **req):
    return srv.handle({"id": 1, **req})


def test_open_says_what_can_be_changed(server):
    srv, folder = server
    r = ask(srv, op="open", folder=str(folder))
    assert r["ok"], r
    got = r["result"]
    assert got["looks"] == [{"name": "other", "title": "Other", "made": True},      # the run's own first
                            {"name": "plain", "title": "Plain", "made": False}]
    assert got["settings"] == {"finish.level": 0.25, "finish.way": "a", "finish.looks": ["other"]}
    assert got["size"] == (W, H) and got["scale"] == 0.5 and got["object"] == "M 0"
    level = got["groups"][0]["edits"][0]
    assert level["value"] == 0.25 and (level["min"], level["max"], level["step"]) == (0, 1, 0.1)
    assert level["depends_on"] == [{"key": "finish.way", "values": ["a"]}]
    two = got["groups"][1]
    assert two["recipe"] and two["looks"] == ["other"] and two["edits"][0]["value"] == "a"      # the run had none yet
    assert two["edits"][0]["words"] == {"a": "This way"} and "words" not in level
    json.dumps(got)


def test_a_draw_changes_only_what_it_is_told(server):
    srv, folder = server
    ask(srv, op="open", folder=str(folder))
    for changes, level in (({}, 0.25), ({"finish.level": 0.75}, 0.75), ({}, 0.25)):
        r = ask(srv, op="draw", look="plain", set=changes)["result"]
        assert (r["width"], r["height"], r["scale"]) == (W // 2, H // 2, 0.5)
        picture = np.asarray(Image.open(r["image"]))
        assert np.all(picture == round(level * 255))


def test_a_small_view_gets_a_small_picture(server):
    srv, folder = server
    ask(srv, op="open", folder=str(folder))
    for width, drawn in ((None, 320), (400, 320), (161, 320), (160, 160), (100, 160), (40, 40), (320, 320)):
        assert ask(srv, op="draw", look="plain", width=width)["result"]["width"] == drawn, width


def test_what_cant_be_done_is_said(server, tmp_path):
    srv, folder = server
    assert "open a picture first" in ask(srv, op="draw", look="plain")["error"]
    (tmp_path / "older").mkdir()
    assert "need a new finish first" in ask(srv, op="open", folder=str(tmp_path / "older"))["error"]
    ask(srv, op="open", folder=str(folder))
    assert "no look 'x'" in ask(srv, op="draw", look="x")["error"]
    assert "not an edit: finish.engine" in ask(srv, op="draw", look="plain", set={"finish.engine": "off"})["error"]


def test_the_process_answers_line_by_line_and_cleans_up(server):
    srv, folder = server
    lines = [{"id": 1, "op": "open", "folder": str(folder)}, {"id": 2, "op": "draw", "look": "plain"}, "no json",
             {"id": 3, "op": "fly"}, {"id": 4, "op": "quit"}, {"id": 5, "op": "draw", "look": "plain"}]
    assert srv.run(io.StringIO("\n".join(x if isinstance(x, str) else json.dumps(x) for x in lines))) == 0
    said = [json.loads(x) for x in srv.out.getvalue().splitlines()]
    assert said[0] == {"event": "ready", "protocol": "adjust/1", "version": "1.2.3"}
    assert [(m["id"], m["ok"]) for m in said[1:]] == [(1, True), (2, True), (None, False), (3, False), (4, True)]
    assert not srv.tmp.exists()


def test_only_the_last_answers_pictures_are_kept(server):
    srv, folder = server
    ask(srv, op="open", folder=str(folder))
    made = [Path(srv.handle({"id": i, "op": "draw", "look": "plain"})["result"]["image"]) for i in range(live.Server.KEEP + 2)]
    assert [p.exists() for p in made] == [False, False] + [True] * live.Server.KEEP


def test_a_bmp_holds_the_same_picture(server):
    srv, folder = server
    ask(srv, op="open", folder=str(folder))
    png, bmp = (ask(srv, op="draw", look="plain", **more)["result"]["image"] for more in ({}, {"format": "bmp"}))
    assert png.endswith(".png") and bmp.endswith(".bmp")
    assert np.array_equal(np.asarray(Image.open(png)), np.asarray(Image.open(bmp)))
    assert "no format" in ask(srv, op="draw", look="plain", format="gif")["error"]


def test_a_draft_is_told_what_draws_the_picture_at_rest(server, monkeypatch):
    srv, folder = server
    told = []
    monkeypatch.setattr(Flat, "draft", lambda self, look, fs, rest: told.append((self, rest)) or self.draw(look, fs), raising=False)
    ask(srv, op="open", folder=str(folder))
    ask(srv, op="draw", look="plain")
    full = srv.sizes[1]
    ask(srv, op="draw", look="plain", width=W // 4, draft=True)
    ask(srv, op="draw", look="plain", width=W // 8, draft=True)
    assert told == [(srv.sizes[2], full), (srv.sizes[4], full)]         # (and both sizes are kept)
