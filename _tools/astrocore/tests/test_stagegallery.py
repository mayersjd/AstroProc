"""A run's stage gallery (#239): a small picture and a line for each stage, kept by the reporter."""
import io
import json

from PIL import Image

from astrocore import stagegallery
from astrocore.events import Reporter
from astrocore.lucky.events import Reporter as LuckyReporter
from astrocore import layout


def _picture(p, size=(1200, 800), colour=(90, 60, 30)):
    p.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, colour).save(p)
    return p


def test_picture_of_prefers_a_named_picture_then_the_cover_then_images_then_the_light_sheet():
    assert stagegallery.picture_of({"stage_picture": "/r/a.jpg", "cover": "/r/b.jpg"}) == "/r/a.jpg"
    assert stagegallery.picture_of({"cover": "/r/b.jpg", "images": ["/r/c.jpg"]}) == "/r/b.jpg"
    assert stagegallery.picture_of({"images": ["/r/x.jpg", "/r/preview.jpg"]}) == "/r/preview.jpg"
    sheets = ["/r/contact_sheets/dark.jpg", "/r/contact_sheets/light.jpg"]
    assert stagegallery.picture_of({"contact_sheets": sheets}) == "/r/contact_sheets/light.jpg"
    assert stagegallery.picture_of({"images": ["/r/stack.fits"], "cover": "/r/stack.tif"}) is None
    assert stagegallery.picture_of({}) is None and stagegallery.picture_of(None) is None


def test_the_reporter_keeps_each_stage_in_order_with_small_pictures(tmp_path):
    run = tmp_path / "2026-12-01_processed-20261201-2000_v1.0.0"
    sheet = _picture(run / "contact_sheets" / "light.jpg")
    stack = _picture(run / "stacks" / "preview.jpg", colour=(10, 20, 200))
    rep = Reporter("deepskyproc", json_mode=True, stream_json=io.StringIO(), stream_human=io.StringIO())
    rep.session_start("night", tmp_path, run, "2026-12-01")
    rep.stage_start("inventory", text="sorting and grading frames")
    rep.stage_done({}, {"contact_sheets": [str(sheet)]})
    rep.stage_start("calibrate", text="building master calibration frames")
    rep.stage_done({}, {"masters": []})
    rep.stage_start("stack", text="registering and stacking")
    rep.stage_done({}, {"images": [str(stack)], "cover": str(stack)})
    rep.session_done("ok", run)

    rec = json.loads(layout.at(run, stagegallery.FILE_NAME).read_text(encoding="utf-8"))
    assert rec["tool"] == "deepskyproc"
    assert [(s["stage"], s["text"], s["picture"], s["source"]) for s in rec["stages"]] == [
        ("inventory", "sorting and grading frames", "details/stages/01_inventory.jpg", "contact_sheets/light.jpg"),
        ("calibrate", "building master calibration frames", None, None),
        ("stack", "registering and stacking", "details/stages/03_stack.jpg", "stacks/preview.jpg")]
    with Image.open(layout.at(run, "stages/03_stack.jpg")) as im:
        assert max(im.size) == stagegallery.SIZE
    got = stagegallery.stages(run)
    assert [s["stage"] for s in got] == ["inventory", "calibrate", "stack"]
    assert got[0]["before"] is None and got[1]["picture"] is None
    assert got[1]["before"] == layout.at(run, "details/stages/01_inventory.jpg")
    assert got[2]["before"] == layout.at(run, "details/stages/01_inventory.jpg")
    assert got[2]["picture"] == layout.at(run, "stages/03_stack.jpg")


def test_a_stage_run_again_replaces_its_entry_and_keeps_its_place(tmp_path):
    run = tmp_path / "run"
    a, b = _picture(run / "a.jpg"), _picture(run / "b.png")
    for stage, pic in (("stack", a), ("finish", a)):
        stagegallery.record(run, "t", stage, stage, {"cover": str(pic)})
    stagegallery.record(run, "t", "stack", "again", {"cover": str(b)})
    got = stagegallery.stages(run)
    assert [(s["stage"], s["text"]) for s in got] == [("stack", "again"), ("finish", "finish")]
    assert got[0]["picture"].name == "01_stack.jpg" and got[1]["before"] == got[0]["picture"]
    stagegallery.record(run, "t", "stack", "no picture now", {})
    assert not layout.at(run, "stages/01_stack.jpg").exists() and stagegallery.stages(run)[0]["picture"] is None


def test_bad_records_and_pictures_read_as_none_and_writing_never_raises(tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    (run / "broken.jpg").write_bytes(b"not a picture")
    assert stagegallery.record(run, "t", "stack", "", {"cover": str(run / "broken.jpg")}) is not None
    assert stagegallery.stages(run)[0]["picture"] is None
    assert stagegallery.record(tmp_path / "missing", "t", "stack", "", {}) is None
    assert stagegallery.record(run, "t", None, "", {}) is None
    outside = _picture(tmp_path / "outside.jpg")
    for bad in ("../outside.jpg", str(outside), "gone.jpg"):
        layout.to(run, stagegallery.FILE_NAME).write_text(json.dumps({"stages": [{"stage": "s", "picture": bad}]}),
                                                  encoding="utf-8")
        assert stagegallery.stages(run)[0]["picture"] is None
    layout.to(run, stagegallery.FILE_NAME).write_text("not json", encoding="utf-8")
    assert stagegallery.stages(run) == [] and stagegallery.read(run) is None


def test_quiet_and_sessionless_reporters_keep_no_gallery(tmp_path):
    run = tmp_path / "cap_processed-20261201-2000_v1.0.0"
    pic = _picture(layout.at(run, "final.jpg"))
    rep = Reporter("x", quiet=True, stream_human=io.StringIO())
    rep.session_start("cap", tmp_path, run, "")
    rep.stage_start("process")
    rep.stage_done({}, {"cover": str(pic)})
    assert not layout.at(run, stagegallery.FILE_NAME).exists()
    lucky = LuckyReporter("planetproc", stream_human=io.StringIO())
    lucky.stage_start("process", text="best frames, stacked and sharpened")
    lucky.stage_done({}, {"cover": str(pic)})
    assert not layout.at(run, stagegallery.FILE_NAME).exists()
    lucky.session_start("cap", tmp_path, run, "2026-12-01")
    lucky.stage_start("process", text="best frames, stacked and sharpened")
    lucky.stage_done({}, {"cover": str(pic)})
    got = stagegallery.stages(run)
    assert [(s["stage"], s["text"]) for s in got] == [("process", "best frames, stacked and sharpened")]
    assert got[0]["picture"] == layout.at(run, "stages/01_process.jpg")
