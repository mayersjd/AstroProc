"""A warning's items: carried as a list in the JSON event, one line each in the readable output."""
import errno
import io
import json

from astrocore.events import Reporter, disk_trouble, failure, recorded
from astrocore.lucky.events import Reporter as LuckyReporter


def _run(cls, json_mode, **kw):
    out, err = io.StringIO(), io.StringIO()
    rep = cls("t", json_mode=json_mode, stream_human=err, stream_json=out)
    rep.warning("settings no longer used", **kw)
    return out.getvalue(), err.getvalue()


def test_items_in_the_event():
    for cls in (Reporter, LuckyReporter):
        out, _ = _run(cls, True, items=["camera.pixel_um", 3])
        ev = json.loads(out)
        assert ev["level"] == "warning" and ev["message"] == "settings no longer used"
        assert ev["items"] == ["camera.pixel_um", "3"]


def test_no_items_no_key():
    for cls in (Reporter, LuckyReporter):
        ev = json.loads(_run(cls, True)[0])
        assert "items" not in ev
        assert "items" not in json.loads(_run(cls, True, items=[])[0])


def test_items_one_line_each_when_readable():
    for cls in (Reporter, LuckyReporter):
        _, err = _run(cls, False, items=["a", "b"])
        assert err.splitlines() == ["WARNING: settings no longer used", "  - a", "  - b"]


def _events(cls, **kw):
    out = io.StringIO()
    rep = cls("t", json_mode=True, stream_human=io.StringIO(), stream_json=out, **kw)
    rep.stage_start("s", 2)
    rep.session_start("n", "/src", "/out", None)
    rep.progress(1, None, "frames")
    rep.info("  x  ")
    rep.session_done("ok", "/out")
    return [json.loads(line) for line in out.getvalue().splitlines()]


def test_each_family_keeps_its_fields():
    """One Reporter class: the frame tools' events and the lucky-imaging tools' stay as they were."""
    core = _events(Reporter)
    assert list(core[1]) == ["event", "tool", "time", "session", "stage", "source", "out", "date"]
    assert list(core[-1]) == ["event", "tool", "time", "session", "stage", "status", "out"]
    assert core[3]["message"] == "  x  " and core[2]["total"] is None
    lucky = _events(LuckyReporter)
    assert list(lucky[1]) == ["event", "tool", "time", "stage", "session", "source", "out", "date"]
    assert list(lucky[-1]) == ["event", "tool", "time", "stage", "session", "status", "out"]
    assert lucky[3]["message"] == "x"
    assert _events(LuckyReporter, quiet=True) == [] and _events(Reporter, quiet=True) == []


def _raised(e, cause=None):
    try:
        raise e from cause
    except OSError as err:
        return err
    except RuntimeError as err:
        return err


def test_a_full_disk_says_what_to_do(tmp_path):
    """No stack trace and no crash.txt: it isn't a fault in the tool. NumPy's and a wrapped error are known too (#1701)."""
    full = OSError(errno.ENOSPC, "No space left on device", str(tmp_path / "stack.tif"))
    for e in (full, OSError("1620000 requested and 1441264 written"), _raised(RuntimeError("stage"), full)):
        for json_mode in (True, False):
            out, err = io.StringIO(), io.StringIO()
            rep = Reporter("t", json_mode=json_mode, stream_human=err, stream_json=out)
            rep.session_start("s", "in", tmp_path, "2026-01-10")
            assert rep.crash(e, f"stack failed: {type(e).__name__}: {e}") is None
            said = json.loads(out.getvalue().splitlines()[-1]) if json_mode else {"message": err.getvalue()}
            assert "stack failed: the disk is full" in said["message"] and "Make room" in said["message"], said
            assert "traceback" not in said and "Traceback" not in said["message"] and "Errno" not in said["message"]
    assert not list(tmp_path.iterdir())
    assert str(tmp_path / "stack.tif") in disk_trouble(full)


def test_a_folder_that_cant_be_written(tmp_path):
    for code in (errno.EROFS, errno.EACCES):
        said = disk_trouble(OSError(code, "no", str(tmp_path / "_processed")))
        assert str(tmp_path / "_processed") in said and "can't be written" in said and "--out" in said


def test_other_errors_keep_their_trace(tmp_path):
    for e in (OSError(errno.ENOENT, "No such file", "x"), ValueError("1 requested and 2 written"), OSError("could not encode x.tif")):
        assert disk_trouble(e) is None
        try:
            raise e
        except Exception as err:  # noqa: BLE001
            r = failure(err)
        assert r["reason"] == f"{type(e).__name__}: {e}" and "Traceback" in r["traceback"]


def test_a_report_that_cant_be_written():
    """The capture counts as failed, for the first reason."""
    full = OSError(errno.ENOSPC, "No space left on device", "report.json")
    for before, after in ({"status": "ok"}, "the disk is full"), ({"status": "failed", "reason": "no planet"}, "no planet"):
        with recorded(before):
            raise full
        assert before["status"] == "failed" and before["reason"].startswith(after) and "traceback" not in before
