"""dev/release_notes.py: the suite's version and its rule, and a release's notes, which hold the changes of every
tool whose version moved since the previous v* tag; checked in a small git repository made here."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import release_notes as rn  # noqa: E402


def write_tool(tools: Path, name: str, version: str, log: str) -> None:
    (tools / name / name).mkdir(parents=True, exist_ok=True)
    (tools / name / name / "__init__.py").write_text(f'"""{name}"""\n__version__ = "{version}"\n', encoding="utf-8")
    (tools / name / "CHANGELOG.md").write_text(f"# Changelog\n\n{log}", encoding="utf-8")


def suite(tools: Path, version: str) -> None:
    (tools / "VERSION").write_text(version + "\n", encoding="utf-8")


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=repo, check=True,
                   capture_output=True)


@pytest.fixture()
def repo(tmp_path):
    tools = tmp_path / "_tools"
    write_tool(tools, "astrogui", "1.0.0", "## 1.0.0\n\n- first window\n")
    write_tool(tools, "aproc", "0.9.0", "## 0.9.0 (2026-01-01)\n\n- a\n")
    write_tool(tools, "bproc", "2.0.0", "## 2.0.0\n\n- b\n")
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "1.0.0")
    git(tmp_path, "tag", "v1.0.0")
    # since then (no VERSION file at v1.0.0, as before #898): the window and aproc move (aproc by two versions), bproc doesn't, cproc is new
    write_tool(tools, "astrogui", "1.1.0", "## 1.1.0\n\n- second window\n\n## 1.0.0\n\n- first window\n")
    write_tool(tools, "aproc", "0.10.0", "## 0.11.0\n\n- not released yet\n\n## 0.10.0\n\n- ten\n\n"
                                          "## 0.9.1\n\n- nine one\n\n## 0.9.0 (2026-01-01)\n\n- a\n")
    write_tool(tools, "cproc", "0.1.0", "## 0.1.0\n\n- new tool\n")
    suite(tools, "1.0.0+dev")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "1.1.0")
    return tmp_path


def test_versions_sort_as_numbers():
    assert rn.version_key("0.10.0") > rn.version_key("0.9.34")
    assert rn.version_key("1.0.0") > rn.version_key("0.25.7")


def test_sections_read_headings_with_dates():
    secs = rn.sections("# Changelog\n\n## 0.2.4 (2026-12-01)\n\n- x\n\n## 0.2.3\n\n- y\n")
    assert secs == [("0.2.4", "- x"), ("0.2.3", "- y")]


def test_previous_tag_is_the_newest_older_suite_tag(repo):
    git(repo, "tag", "planetproc-v9.9.9")
    assert rn.previous_tag("1.1.0", repo=repo) == "v1.0.0"
    git(repo, "tag", "v1.1.0")
    assert rn.previous_tag("1.1.0", repo=repo) == "v1.0.0", "this release's own tag is never the previous one"
    assert rn.previous_tag("1.0.0", repo=repo) is None
    assert rn.previous_tag("1.0.0+dev", repo=repo) == "v1.0.0", "between releases, the last release's tag"


def test_the_suite_version_is_read_however_it_was_saved(tmp_path):
    f = tmp_path / "VERSION"
    for raw, want in ((b"1.5.0\n", "1.5.0"), (b"1.5.0+dev\r\n", "1.5.0+dev"), (b"\xef\xbb\xbf1.5.0\r\n", "1.5.0"),
                      (b"1.5\n", None), (b"v1.5.0\n", None), (b"1.5.0-dev\n", None), (b"", None)):
        f.write_bytes(raw)
        assert rn.suite_version(tmp_path) == want, raw
    f.unlink()
    assert rn.suite_version(tmp_path) is None
    assert rn.suite_version(), "the repository's own"
    assert rn.version_key("1.5.0") < rn.version_key("1.5.0+dev") < rn.version_key("1.5.1")


def test_every_change_since_the_previous_release(repo):
    text = rn.all_changes("v1.0.0", root=repo / "_tools", repo=repo)
    assert text.startswith("## What changed since v1.0.0\n")
    assert "### astrogui 1.0.0 → 1.1.0\n\n- second window" in text, "the window is a tool like the others"
    assert "first window" not in text, "only what is newer than the previous release"
    assert "### aproc 0.9.0 → 0.10.0" in text
    assert "**0.10.0**\n\n- ten" in text and "**0.9.1**\n\n- nine one" in text, "every version in between"
    assert "not released yet" not in text and "- a\n" not in text
    assert "### cproc 0.1.0 (new)" in text and "new tool" in text
    assert "Unchanged: bproc 2.0.0." in text
    assert text.index("### astrogui") < text.index("### aproc") < text.index("### cproc")


def test_every_change_without_an_earlier_release(repo):
    text = rn.all_changes(None, root=repo / "_tools", repo=repo)
    assert "- second window" in text and "first window" not in text
    assert "### aproc 0.10.0" in text and "- ten" in text and "nine one" not in text, "only the newest section"
    assert "Unchanged" not in text


def test_steps():
    assert rn.step("1.2.0", "1.2.1") == "patch"
    assert rn.step("1.2.3", "1.3.0") == "minor"
    assert rn.step("1.2.3", "2.0.0") == "major"
    assert rn.step("0.25.7", "0.26.0") == "minor"
    assert rn.step("0.25.7", "1.0.0") == "minor", "0.x to 1.0 is tested on real data, not a break"
    assert rn.step(None, "0.1.0") == "minor", "a new tool"
    assert rn.step("1.0.0", "1.0.0") == "none"


def test_a_minor_step_anywhere_makes_the_release_minor(repo):
    tools = repo / "_tools"
    ok, lines = rn.check("v1.0.0", tools, repo, current="1.1.0")
    assert ok, lines
    assert "aproc 0.9.0 -> 0.10.0: minor" in lines and "cproc (new) -> 0.1.0: minor" in lines
    assert "astrogui 1.0.0 -> 1.1.0: minor" in lines
    ok, lines = rn.check("v1.0.0", tools, repo, current="1.0.1")
    assert not ok and "must be 1.1.0 or higher" in lines[-1]
    assert rn.check("v1.0.0", tools, repo, current="2.0.0")[0], "a major step is the maintainer's choice"


def test_patches_alone_make_a_patch_release(repo):
    tools = repo / "_tools"
    write_tool(tools, "astrogui", "1.0.0", "## 1.0.0\n\n- first window\n")
    write_tool(tools, "aproc", "0.9.1", "## 0.9.1\n\n- fix\n\n## 0.9.0\n\n- a\n")
    shutil.rmtree(tools / "cproc")
    assert rn.check("v1.0.0", tools, repo, current="1.0.1")[0]
    ok, lines = rn.check("v1.0.0", tools, repo, current="1.0.0")
    assert not ok and "must be 1.0.1 or higher" in lines[-1], "a release needs a new version"


def test_a_tools_major_step_is_named_but_not_forced_on_the_suite(repo):
    tools = repo / "_tools"
    write_tool(tools, "bproc", "3.0.0", "## 3.0.0\n\n- breaking\n\n## 2.0.0\n\n- b\n")
    ok, lines = rn.check("v1.0.0", tools, repo, current="1.1.0")
    assert ok and "bproc 2.0.0 -> 3.0.0: major" in lines
    assert any(ln.startswith("Breaking changes in bproc") for ln in lines)


def test_check_between_releases_and_on_a_tag(repo):
    tools = repo / "_tools"
    ok, lines = rn.check("v1.0.0", tools, repo)
    assert ok and "The next release is 1.1.0 or higher" in lines[-1]
    ok, lines = rn.check("v1.0.0", tools, repo, tag="v1.1.0")
    assert not ok and "The tag is v1.1.0" in lines[-1] and "1.0.0+dev" in lines[-1]
    suite(tools, "1.1.0")
    assert rn.check("v1.0.0", tools, repo, tag="v1.1.0")[0]
    suite(tools, "1.1.0+dev")
    ok, lines = rn.check("v1.0.0", tools, repo)
    assert not ok and "fetch the tags" in lines[-1], "v1.1.0 isn't here"
    (tools / "VERSION").unlink()
    assert not rn.check("v1.0.0", tools, repo)[0]
    ok, _ = rn.check(None, tools, repo, current="1.0.0")
    assert ok, "no earlier release: nothing to check"


@pytest.mark.parametrize("args", [["--check"], []])
def test_prints_on_a_windows_console(args):
    """In cp1252, which has no "→" (#899)."""
    env = {**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"}
    r = subprocess.run([sys.executable, str(Path(rn.__file__)), *args], capture_output=True, env=env)
    assert r.returncode in (0, 1) and b"Traceback" not in r.stderr, r.stderr.decode("cp1252", "replace")
    assert r.stdout.strip()


def test_suite_version_alone():
    r = subprocess.run([sys.executable, str(Path(rn.__file__)), "--suite-version"], capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout.strip() == rn.suite_version()


# the release's text, and GitHub's limit on it (#896)

PULLS = ("## What's Changed\n"
         + "\n".join(f"* astrocore: change number {i} by @someone in https://github.com/mayersjd/AstroProc/pull/{i}"
                     for i in range(1, 4))
         + "\n\n## New Contributors\n* @someone made their first contribution in "
           "https://github.com/mayersjd/AstroProc/pull/2\n\n"
           "**Full Changelog**: https://github.com/mayersjd/AstroProc/compare/v1.0.0...v1.1.0")


def test_the_notes_have_the_highlights_and_a_version_table(repo):
    tools = repo / "_tools"
    assert rn.NO_HIGHLIGHTS in rn.notes("v1.0.0", tools, repo), "between releases there is nothing written yet"
    suite(tools, "1.1.0")
    (tools / "CHANGELOG.md").write_text("# Releases\n\n## 1.1.0\n\n- A second window.\n\n## 1.0.0\n\n- Old.\n")
    text = rn.notes("v1.0.0", tools, repo)
    assert text.startswith("## What's new\n\n- A second window.\n\n## Versions") and "Old." not in text
    link = "https://github.com/mayersjd/AstroProc/blob/v1.1.0/_tools/aproc/CHANGELOG.md"
    assert f"| aproc | 0.9.0 | [0.10.0]({link}) |" in text, "linked at the release's tag"
    assert "| bproc | 2.0.0 | 2.0.0 (unchanged) |" in text and "| cproc | new | [0.1.0](" in text
    assert "- ten" not in text, "the changelogs themselves are in the changes file"


def test_a_release_with_very_long_changelogs_still_fits(repo):
    tools = repo / "_tools"
    write_tool(tools, "aproc", "0.10.0", "## 0.10.0\n\n- " + "a long story " * 12_000 + "\n\n## 0.9.0\n\n- a\n")
    assert not rn.fits(rn.all_changes("v1.0.0", tools, repo)), "longer than GitHub takes"
    assert len(rn.notes("v1.0.0", tools, repo)) < 3000


def test_pull_requests_are_folded_below_the_notes():
    body, left = rn.add_pulls("## What's new\n\n- x\n", PULLS.replace("\n", "\r\n"))
    assert not left and body.startswith("## What's new\n\n- x\n\n<details>\n<summary>Merged pull requests (3)</summary>\n\n* ")
    assert body.index("</details>") < body.index("## New Contributors") < body.index("**Full Changelog**")
    assert "What's Changed" not in body and body.count("/pull/") == 4 and "\r" not in body
    assert rn.add_pulls("a\n", "") == ("a\n", "")


def test_a_pull_request_list_that_does_not_fit_goes_to_the_changes_file(tmp_path):
    many = PULLS.replace("## New Contributors", "\n".join(
        f"* tool: {'long title ' * 8}{i} by @someone in https://github.com/mayersjd/AstroProc/pull/{i}"
        for i in range(10, 1500)) + "\n\n## New Contributors")
    assert not rn.fits(many)
    n, c, g = tmp_path / "notes.md", tmp_path / "changes.md", tmp_path / "pulls.md"
    n.write_text("## What's new\n", encoding="utf-8")
    c.write_text("## What changed\n", encoding="utf-8", newline="\n")         # as --changes writes it
    g.write_text(many, encoding="utf-8")
    assert rn.main(["--fits", str(g)]) == 1
    assert rn.main(["--add-pulls", str(g), "--output", str(n), "--changes", str(c)]) == 0
    body, changes = n.read_text(encoding="utf-8"), c.read_text(encoding="utf-8")
    assert rn.main(["--fits", str(n)]) == 0 and "1493 merged pull requests are listed in the" in body
    assert "## New Contributors" in body and "**Full Changelog**" in body, "these stay in the notes"
    assert changes.startswith("## What changed\n\n## Merged pull requests\n\n* ") and changes.count("/pull/") == 1493
    assert b"\r" not in n.read_bytes() + c.read_bytes()


def _anchors(md: str) -> set[str]:
    """The anchors GitHub gives a Markdown page's headings: lower case, spaces to hyphens, other punctuation gone."""
    import re
    return {re.sub(r"[^\w\- ]", "", h.strip().lower()).replace(" ", "-")
            for h in re.findall(r"^#{1,6} +(.+?) *$", md, flags=re.M)}


def test_the_release_notes_link_to_a_page_and_heading_that_exist():
    """#1126: the notes' link for the unsigned-program warnings (written by release.yml, which the docs build
    doesn't check) goes to a page in the repository and one of its headings, at the release's own tag."""
    import re
    root = Path(__file__).resolve().parents[3]
    wf = (root / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    links = re.findall(r"https://github\.com/\$GITHUB_REPOSITORY([^)\s\"]*)", wf)
    assert links, "release.yml writes no link to the repository"
    for link in links:
        if link.startswith("/releases/download/"):
            continue                    # the downloads themselves: checked below
        m = re.fullmatch(r"/blob/\$GITHUB_REF_NAME/([^#]+)#(.+)", link)
        assert m, f"{link}: link to a page at the release's tag ($GITHUB_REF_NAME) and a heading on it"
        page = root / m[1]
        assert page.is_file(), f"{m[1]} doesn't exist"
        assert m[2] in _anchors(page.read_text(encoding="utf-8")), f"{m[1]} has no heading #{m[2]}"



def test_the_release_notes_link_each_download_at_the_top():
    """#1269: the notes open with a link to each system's file, named as the build names it, at the release's tag."""
    import re
    root = Path(__file__).resolve().parents[3]
    wf = (root / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    files = re.search(r'FILES="https://github\.com/\$GITHUB_REPOSITORY/releases/download/\$GITHUB_REF_NAME/'
                      r'AstroProc-\$\{VERSION/\+/-\}"', wf)
    assert files, "the notes build the download links from the release's tag and the suite's version"
    linked = re.findall(r"\]\(\$FILES-(\w+)\.(zip|tar\.gz)\)", wf)
    assert sorted(linked) == [("linux", "tar.gz"), ("macos", "zip"), ("windows", "zip")], linked
    # the build names its files AstroProc-<version>-<os> and packs zip on Windows and macOS, tar.gz on Linux
    assert 'NAME=AstroProc-${VERSION/+/-}-${{ matrix.os }}' in wf
    assert '"$NAME.zip"' in wf and '"$NAME.tar.gz"' in wf
    notes = wf[wf.index("- name: Release notes"):]
    assert notes.index("| Windows |") < notes.index("Unpack the file"), "the table comes first"


def test_the_first_run_check_is_told_that_it_was_called():
    """#1643: github.event_name is the caller's in a called workflow, so a Release downloads run started by hand looked
    like First run on Windows started by hand, and an older download was checked."""
    folder = Path(__file__).resolve().parents[3] / ".github" / "workflows"
    if not folder.is_dir():
        pytest.skip("a release's download has no workflows")
    steps = (folder / "first-run.yml").read_text(encoding="utf-8").split("\njobs:")[1]
    assert "event_name" not in steps and steps.count("inputs.called") == 4
    called = (folder / "release.yml").read_text(encoding="utf-8").split("uses: ./.github/workflows/first-run.yml")
    assert len(called) == 2 and called[1].split()[:3] == ["with:", "called:", "true"]
