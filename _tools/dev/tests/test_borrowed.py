"""A test's package from astrogui's .venv, when its own Python lacks it (#1600)."""
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import borrowed  # noqa: E402

OURS = f"{sys.version_info[0]}.{sys.version_info[1]}"


def venv(folder, version=OURS, key="version_info", windows=False, **modules):
    """A .venv with these modules, laid out as on Windows or elsewhere."""
    site = folder / "Lib" / "site-packages" if windows else folder / "lib" / f"python{OURS}" / "site-packages"
    site.mkdir(parents=True)
    (folder / "pyvenv.cfg").write_text(f"home = x\n{key} = {version}.7\n", encoding="utf-8")
    for name, text in modules.items():
        (site / f"{name}.py").write_text(text, encoding="utf-8")
    return folder


@pytest.mark.parametrize("windows", [False, True])
@pytest.mark.parametrize("key", ["version", "version_info"])             # venv's name for it, and uv's
def test_it_comes_from_the_other_venv(tmp_path, monkeypatch, windows, key):
    v = venv(tmp_path / "v", key=key, windows=windows, only_there_xyz="where = 'there'", json="where = 'the wrong one'")
    before = list(sys.path)
    with monkeypatch.context() as m:
        m.delitem(sys.modules, "only_there_xyz", raising=False)
        assert borrowed.need("only_there_xyz", m, v).where == "there"
        assert sys.path[:-1] == before                                    # last: everything else stays this Python's
        out = subprocess.run([sys.executable, "-c", f"import sys; sys.path = {sys.path!r}; import json; print(json.__file__)"],
                             capture_output=True, text=True).stdout
        assert str(v) not in out
        sys.modules.pop("only_there_xyz")
    assert sys.path == before


def test_ours_comes_first(tmp_path, monkeypatch):
    import json
    assert borrowed.need("json", monkeypatch, venv(tmp_path / "v", json="")) is json


def test_it_is_skipped_when_nobody_has_it(tmp_path, monkeypatch):
    """No .venv, one without the package, and one of another Python, whose compiled packages wouldn't load here. The
    reason doesn't start with platform:, so the run says INCOMPLETE."""
    for v in (tmp_path / "none", venv(tmp_path / "empty"), venv(tmp_path / "old", "3.1", only_there_xyz="")):
        with pytest.raises(pytest.skip.Exception, match="^only_there_xyz is in neither"):
            borrowed.need("only_there_xyz.sub", monkeypatch, v)
