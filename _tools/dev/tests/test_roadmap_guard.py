"""dev/roadmap_guard.py: a pull request that closes an issue the roadmap still lists is refused; checked on
made-up roadmap and description text."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import roadmap_guard as rc  # noqa: E402

ROADMAP = """# Roadmap

- **a thing** (#12). Des étoiles → more.
- **another** (#120).
- background: [the first try](https://github.com/mayersjd/AstroProc/issues/34)
"""


@pytest.mark.parametrize("keyword", ["close", "Closes", "CLOSED", "fix", "Fixes", "fixed", "resolve",
                                     "Resolves:", "resolved"])
def test_every_closing_keyword(keyword):
    assert rc.closed_issues(f"{keyword} #12") == [12]


def test_the_forms_of_an_issue():
    body = ("Closes mayersjd/AstroProc#1, fixes https://github.com/mayersjd/AstroProc/issues/2\n"
            "Closes #3, #4\nPart of #5\nprefixes #6\nCloses other/repo#7\n")
    assert rc.closed_issues(body) == [1, 2, 3]


def test_code_and_comments_close_nothing():
    body = "`Closes #1`\n<!-- Closes #2 -->\n```\nCloses #3\n```\n~~~text\nfixes #4\n~~~\nCloses #5\n"
    assert rc.closed_issues(body) == [5]


def test_a_listed_issue_is_refused():
    problems = rc.check("Closes #12", ROADMAP)
    assert len(problems) == 1 and "line 3 still lists #12" in problems[0]
    assert rc.check("Closes #34", ROADMAP)          # named by its address


def test_an_unlisted_issue_passes():
    assert rc.check("Closes #1", ROADMAP) == []     # not #12 or #120
    assert rc.check("Part of #12", ROADMAP) == []


def test_opting_out():
    assert rc.check("Closes #12\nRoadmap: keeps #12", ROADMAP) == []
    assert rc.check("Closes #12, closes #120\n- Roadmap: keeps #12 and #120", ROADMAP) == []
    assert rc.check("Closes #12\nRoadmap: keeps #120", ROADMAP)


def test_windows_line_endings_and_other_alphabets(tmp_path, capsys):
    roadmap, body = tmp_path / "ROADMAP.md", tmp_path / "body.md"
    roadmap.write_bytes(ROADMAP.replace("\n", "\r\n").encode("utf-8"))
    body.write_bytes("\ufeffCloses #12\r\nRoadmap: keeps #99\r\n".encode("utf-8"))
    assert rc.main(["--body-file", str(body), "--roadmap", str(roadmap)]) == 1
    assert "line 3 still lists #12" in capsys.readouterr().out


@pytest.mark.parametrize("body,code", [("Closes #12", 1), ("Closes #1", 0), (None, 0)])
def test_reads_the_event(tmp_path, monkeypatch, body, code):
    roadmap, event = tmp_path / "ROADMAP.md", tmp_path / "event.json"
    roadmap.write_text(ROADMAP, encoding="utf-8")
    event.write_text(json.dumps({"pull_request": {"body": body}}), encoding="utf-8")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event))
    assert rc.main(["--roadmap", str(roadmap)]) == code


def test_no_pull_request(monkeypatch):
    monkeypatch.delenv("GITHUB_EVENT_PATH", raising=False)
    assert rc.main([]) == 2
