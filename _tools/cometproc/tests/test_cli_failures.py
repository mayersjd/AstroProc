"""What ends a run outside its stages is an error event and exit code 4 too, not a bare stack trace and code 1 (#1701)."""
import errno
import json

import numpy as np
import pytest

from cometproc import cli                       # (first: cometproc finds astrocore)
from astrocore import readers


@pytest.mark.parametrize("fault, said", [(OSError(errno.EROFS, "Read-only file system", "_processed"), "can't be written"),
                                         (KeyboardInterrupt(), "cancelled"), (ValueError("odd"), "ValueError: odd")])
def test_a_session_that_cant_start(tmp_path, monkeypatch, capsys, fault, said):
    comet = tmp_path / "C2099 Z9 Synthetic"
    comet.mkdir()
    for i in range(6):
        readers.write_fits(comet / f"{i}.fits", np.zeros((16, 16)),
                           {"IMAGETYP": "Light", "EXPTIME": 60.0, "DATE-OBS": f"2099-01-13T11:0{i}:00"})

    def fails(*_a, **_k):
        raise fault
    monkeypatch.setattr(cli, "_start_session", fails)
    assert cli.main(["run", "--root", str(tmp_path), "--json"]) == 4
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    error = next(e for e in events if e["event"] == "error")
    assert said in error["message"] and events[-1]["event"] == "run_done" and events[-1]["status"] == "error"
    assert ("traceback" in error) == isinstance(fault, ValueError)
