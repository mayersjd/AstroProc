"""A run's cover picture (#212): astrocore.cover and the reporter that keeps it."""
import io
import json

from astrocore import cover
from astrocore.events import Reporter
from astrocore.lucky.events import Reporter as LuckyReporter
from astrocore import layout


def _touch(p):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"x")
    return p


def test_pick_prefers_named_pictures_then_the_first_jpeg():
    imgs = ["/r/stack.fits", "/r/a/background_model.jpg", "/r/a/natural.jpg", "/r/a/natural.tif"]
    assert cover.pick(imgs, ("natural", "eye")) == "/r/a/natural.jpg"
    assert cover.pick(imgs, ("eye",)) == "/r/a/background_model.jpg"
    assert cover.pick(["/r/stack.fits", "/r/s.tif"]) is None
    assert cover.pick([]) is None and cover.pick(None) is None


def test_write_and_read(tmp_path):
    run = tmp_path / "M42" / "combined_processed-20261201-2100_v1.0.0"
    pic = _touch(run / "optics1" / "finished" / "natural.jpg")
    p = cover.write(run, pic, "deepskyproc", "finish")
    rec = json.loads(p.read_text(encoding="utf-8"))
    assert rec["picture"] == "optics1/finished/natural.jpg" and rec["tool"] == "deepskyproc"
    assert rec["stage"] == "finish"
    assert cover.read(run) == pic
    # the library moves: the record still holds
    moved = tmp_path / "moved"
    run.rename(moved)
    assert cover.read(moved) == moved / "optics1" / "finished" / "natural.jpg"


def test_nothing_kept_for_a_picture_outside_the_folder_or_gone(tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    outside = _touch(tmp_path / "elsewhere.jpg")
    assert cover.write(run, outside, "t") is None and not layout.at(run, cover.FILE_NAME).exists()
    assert cover.write(run, run / "missing.jpg", "t") is None
    for bad in ({"picture": "../elsewhere.jpg"}, {"picture": str(outside)}, {"picture": "gone.jpg"}, [1]):
        layout.to(run, cover.FILE_NAME).write_text(json.dumps(bad), encoding="utf-8")
        assert cover.read(run) is None
    layout.to(run, cover.FILE_NAME).write_text("not json", encoding="utf-8")
    assert cover.read(run) is None


def test_the_reporter_keeps_a_stage_cover_and_a_later_one_replaces_it(tmp_path):
    run = tmp_path / "2026-12-01_processed-20261201-2000_v1.0.0"
    stack, final = _touch(run / "stacks" / "preview.jpg"), _touch(run / "finished" / "composite.jpg")
    out = io.StringIO()
    rep = Reporter("cometproc", json_mode=True, stream_json=out, stream_human=io.StringIO())
    rep.session_start("night", tmp_path, run, "2026-12-01")
    rep.stage_start("stack")
    rep.stage_done({}, {"images": [str(stack)], "cover": str(stack)})
    assert cover.read(run) == stack
    rep.stage_start("finish")
    rep.stage_done({}, {"images": [str(final)], "cover": str(final)})
    assert cover.read(run) == final
    assert json.loads(layout.at(run, cover.FILE_NAME).read_text(encoding="utf-8"))["stage"] == "finish"
    rep.stage_start("extra")
    rep.stage_done({}, {"images": []})                 # no cover named: the last one stays
    assert cover.read(run) == final
    rep.session_done("ok", run)
    events = [json.loads(line) for line in out.getvalue().splitlines()]
    assert [e["outputs"].get("cover") for e in events if e["event"] == "stage_done"] == [str(stack), str(final), None]


def test_quiet_and_sessionless_reporters_write_nothing(tmp_path):
    run = tmp_path / "cap_processed-20261201-2000_v1.0.0"
    pic = _touch(run / "final.jpg")
    rep = Reporter("x", quiet=True, stream_human=io.StringIO())
    rep.session_start("cap", tmp_path, run, "")
    rep.stage_start("process")
    rep.stage_done({}, {"cover": str(pic)})
    assert not layout.at(run, cover.FILE_NAME).exists()
    lucky = LuckyReporter("planetproc", stream_human=io.StringIO())
    lucky.stage_start("process")
    lucky.stage_done({}, {"cover": str(pic)})          # outside a session: nowhere to keep it
    assert not layout.at(run, cover.FILE_NAME).exists()
    lucky.session_start("cap", tmp_path, run, "2026-12-01")
    lucky.stage_start("process")
    lucky.stage_done({}, {"cover": str(pic)})
    assert cover.read(run) == pic
