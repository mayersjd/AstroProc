"""Named finish presets (#198): built-in ones from the choices, saving (from a run's report.json),
applying, exporting and importing, and the tools' preset command."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astrocore import clitools  # noqa: E402
from astrocore import defaults as D  # noqa: E402
from astrocore import presets as P  # noqa: E402
from astrocore import layout  # noqa: E402

FIN = D.DEFAULTS["finish"]
CHOICES = {"finish.stretch": ["gentle", "normal", "strong"], "finish.noise_reduction": ["off", "light", "normal", "strong"],
           "finish.star_colour": ["measured", "true", "white"], "finish.sky_colour": ["compare", "keep"]}


def test_look_keys_are_finish_settings():
    assert all(k in FIN for k in P.LOOK_KEYS)


def test_builtins_one_per_choice():
    b = P.builtins("deepskyproc", CHOICES)
    assert len(b) == 3 + 4 + 3
    assert b["stretch-gentle"]["finish"] == {"stretch": "gentle"} and b["noise-strong"]["builtin"]
    assert b["stars-white"]["finish"] == {"star_colour": "white"}
    assert P.builtins("cometproc", {}) == {}


def test_validate():
    assert P.validate({"stretch": "strong", "saturation": 1.2, "looks": ["natural"]}, FIN, CHOICES) == []
    probs = P.validate({"stretch": "huge", "crop": "none", "nope": 1, "saturation": "lots", "looks": "hdr"},
                       FIN, CHOICES)
    assert len(probs) == 5 and any("huge" in p for p in probs) and any("crop" in p for p in probs)
    assert P.validate({}, FIN, CHOICES)


def test_save_get_delete(tmp_path):
    f = tmp_path / "presets.json"
    p = P.save("deepskyproc", "My M42", {"stretch": "gentle"}, FIN, CHOICES, f)
    assert p["name"] == "My M42" and P.get("deepskyproc", "my m42", CHOICES, f)["finish"] == {"stretch": "gentle"}
    with pytest.raises(ValueError, match="replace"):
        P.save("deepskyproc", "my M42", {"stretch": "strong"}, FIN, CHOICES, f)
    P.save("deepskyproc", "my M42", {"stretch": "strong"}, FIN, CHOICES, f, replace=True)
    assert [x["finish"] for x in P.saved("deepskyproc", f)] == [{"stretch": "strong"}]
    with pytest.raises(ValueError, match="built-in"):
        P.save("deepskyproc", "Stretch-Gentle", {"stretch": "gentle"}, FIN, CHOICES, f)
    with pytest.raises(ValueError, match="name"):
        P.save("deepskyproc", "../x", {"stretch": "gentle"}, FIN, CHOICES, f)
    assert P.saved("cometproc", f) == []                  # one file serves every tool, each sees its own
    assert P.delete("deepskyproc", "MY m42", f) and not P.delete("deepskyproc", "my m42", f)
    assert not P.delete("deepskyproc", "stretch-gentle", f)
    with pytest.raises(ValueError, match="stretch-gentle"):
        P.get("deepskyproc", "gone", CHOICES, f)


def test_overrides_in_order_and_env(tmp_path, monkeypatch):
    f = tmp_path / "p.json"
    monkeypatch.setenv("ASTRO_PRESETS", str(f))
    assert P.default_path() == f
    P.save("deepskyproc", "dark", {"stretch": "gentle", "sky_level": 0.05}, FIN, CHOICES)
    over = P.overrides("deepskyproc", ["dark", "stretch-strong"], CHOICES, {"stack": {"weights": "quality"}})
    assert over == {"stack": {"weights": "quality"}, "finish": {"stretch": "strong", "sky_level": 0.05}}


def test_export_import(tmp_path):
    f, out = tmp_path / "p.json", tmp_path / "share" / "m42.json"
    out.parent.mkdir()
    p = P.save("deepskyproc", "m42", {"stretch": "gentle", "looks": ["natural", "hdr"]}, FIN, CHOICES, f)
    P.export(p, out)
    data = json.loads(out.read_text())
    assert data["format"] == P.EXPORT_FORMAT and data["finish"] == p["finish"] and data["tool"] == "deepskyproc"
    got = P.read_export(out, "deepskyproc")
    assert got["name"] == "m42" and got["finish"] == p["finish"]
    with pytest.raises(ValueError, match="cometproc"):
        P.read_export(out, "cometproc")
    (tmp_path / "other.json").write_text('{"stack": {}}')
    with pytest.raises(ValueError, match="not an AstroProc preset"):
        P.read_export(tmp_path / "other.json", "deepskyproc")


def _report(folder: Path, options: dict) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "report.json").write_text(json.dumps({"options": options, "noise": {}}))
    return layout.at(folder, "report.json")


def test_from_report(tmp_path):
    rp = _report(tmp_path / "run" / "finished", {"stretch": "strong", "sky_level": None, "denoise": None,
                                                  "saturation": 1.3, "looks": ["natural"]})
    (tmp_path / "run" / "stacks").mkdir()
    (tmp_path / "run" / "stacks" / "report.json").write_text('{"frames": []}')   # a stack's report: no options
    opts, where = P.from_report(tmp_path / "run")
    assert where == rp and opts == {"stretch": "strong", "saturation": 1.3, "looks": ["natural"]}
    assert P.from_report(rp)[0] == opts
    with pytest.raises(ValueError, match="no finished run"):
        P.from_report(tmp_path / "run" / "stacks")


def _cmd(argv, tmp_path, capsys):
    import argparse
    p = argparse.ArgumentParser()
    clitools.add_preset_parser(p.add_subparsers(dest="command"))
    args = p.parse_args(["preset", *argv, "--presets-file", str(tmp_path / "p.json")])
    code = clitools.preset_command(args, "deepskyproc", FIN, CHOICES)
    return code, capsys.readouterr()


def test_preset_command(tmp_path, capsys):
    _report(tmp_path / "run", {"stretch": "gentle", "noise_reduction": "strong", "sky_level": None})
    code, o = _cmd(["--save", "M42 soft", "--run", str(tmp_path / "run"), "--option", "finish.saturation=1.2"],
                   tmp_path, capsys)
    assert code == 0 and "saved M42 soft" in o.out
    assert P.get("deepskyproc", "m42 soft", CHOICES, tmp_path / "p.json")["finish"] == \
        {"stretch": "gentle", "noise_reduction": "strong", "saturation": 1.2}
    code, o = _cmd(["--export", "m42 soft", "--to", str(tmp_path / "x.json")], tmp_path, capsys)
    assert code == 0 and (tmp_path / "x.json").is_file()
    code, o = _cmd(["--import", str(tmp_path / "x.json"), "--name", "copy", "--json"], tmp_path, capsys)
    ev = [json.loads(x) for x in o.out.splitlines()]
    assert code == 0 and ev[0]["event"] == "presets" and ev[0]["items"][0]["name"] == "copy"
    assert ev[-1] == {**ev[-1], "event": "run_done", "status": "ok"}
    code, o = _cmd(["--list"], tmp_path, capsys)
    assert code == 0 and "stretch-gentle" in o.out and "copy: " in o.out
    code, o = _cmd(["--save", "bad", "--option", "stack.weights=quality"], tmp_path, capsys)
    assert code == clitools.EXIT_ARGS and "only finish options" in o.err
    code, o = _cmd(["--export", "copy"], tmp_path, capsys)
    assert code == clitools.EXIT_ARGS and "--to" in o.err
    code, o = _cmd(["--delete", "copy"], tmp_path, capsys)
    assert code == 0 and "copy" not in [p["name"] for p in P.saved("deepskyproc", tmp_path / "p.json")]
