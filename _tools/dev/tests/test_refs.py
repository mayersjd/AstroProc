"""dev/refs.py, the reference library: BibTeX in, numbered citations and References lists out."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import refs as R  # noqa: E402

BIB = r"""
% a comment with an example that is not an entry: @misc{nothing, text = {x}}
@string{pin = {0123456789abcdef0123456789abcdef01234567}}

@article{fried1978,
  author = {Fried, D. L.},
  title = {Probability of getting a lucky short-exposure image through turbulence},
  journal = josa, volume = {68}, number = {12}, pages = {1651--1658}, year = {1978},
  doi = {10.1364/JOSA.68.001651},
}

@book{meeus1998,
  author = {Meeus, J.}, title = {Astronomical Algorithms},
  edition = {2nd}, publisher = {Willmann-Bell}, year = {1998},
}

@misc{meeus1998-ch41, crossref = {meeus1998}, note = {chapter 41, the planets' magnitudes}}

@article{gaia2023,
  author = {{Gaia Collaboration} and Vallenari, A. and others},
  title = {Gaia Data Release 3}, journal = {Astronomy \& Astrophysics}, volume = {674}, pages = {A1}, year = {2023},
  eprint = {2208.00211}, archiveprefix = {arXiv},
}

@article{druckmuller2009,
  author = {Druckm{\"u}ller, M. and Ru{\v{s}}in, V. and Minarovjech, M.},
  title = {Phase correlation}, journal = apj, volume = {706}, pages = {1605--1608}, year = {2009},
  adsurl = {https://ui.adsabs.harvard.edu/abs/2009ApJ...706.1605D},
}

@online{usno,
  author = {{U.S. Naval Observatory}}, title = {Rise, set, and twilight definitions},
  url = {https://aa.usno.navy.mil/faq/RST_defs},
  addendum = {Credited in [`DATA-CREDITS.md`](DATA-CREDITS.md).},
}

@misc{free, text = {Written as it is, with a [link](https://example.org).}}
"""


@pytest.fixture
def lib(tmp_path):
    folder = tmp_path / "references"
    folder.mkdir()
    (folder / "lit.bib").write_text(BIB, encoding="utf-8")
    return R.load_library(folder)


def test_house_style(lib):
    entries, strings = lib
    assert strings["pin"].startswith("0123")
    assert R.render(entries["fried1978"]) == (
        'D. L. Fried (1978), "Probability of getting a lucky short-exposure image through turbulence", '
        "*Journal of the Optical Society of America* 68(12), 1651-1658, "
        "[doi:10.1364/JOSA.68.001651](https://doi.org/10.1364/JOSA.68.001651).")
    assert R.render(entries["meeus1998-ch41"]) == (
        "J. Meeus (1998), *Astronomical Algorithms*, 2nd edition, Willmann-Bell: chapter 41, the planets' magnitudes.")
    assert R.render(entries["gaia2023"]).startswith("Gaia Collaboration, A. Vallenari et al. (2023), ")
    assert "*Astronomy & Astrophysics* 674, A1, [arXiv:2208.00211](https://arxiv.org/abs/2208.00211)." \
        in R.render(entries["gaia2023"])
    d = R.render(entries["druckmuller2009"])
    assert d.startswith("M. Druckmüller, V. Rušin and M. Minarovjech (2009)") and "*The Astrophysical Journal* 706" in d
    assert "[2009ApJ...706.1605D](https://ui.adsabs.harvard.edu/abs/2009ApJ...706.1605D)" in d
    assert R.render(entries["usno"]) == (
        'U.S. Naval Observatory, "Rise, set, and twilight definitions", '
        "[aa.usno.navy.mil/faq/RST_defs](https://aa.usno.navy.mil/faq/RST_defs). "
        "Credited in [`DATA-CREDITS.md`](DATA-CREDITS.md).")
    assert R.render(entries["free"]) == "Written as it is, with a [link](https://example.org)."


def test_library_errors(tmp_path):
    folder = tmp_path / "references"
    folder.mkdir()
    (folder / "a.bib").write_text("@misc{same, text = {a}}\n@misc{same, text = {b}}\n")
    with pytest.raises(R.RefError, match="already used"):
        R.load_library(folder)
    (folder / "a.bib").write_text("@misc{child, crossref = {nobody}}\n")
    with pytest.raises(R.RefError, match="isn't in the library"):
        R.load_library(folder)


PAGE = """# A page

Seeing sets the share of sharp frames [@fried1978], as the book says [@meeus1998-ch41; @fried1978].
Code examples don't cite: `[@nowhere]`, and neither does a list [10, 25, 50] or a link [1](x.md).

```
[@nothing] in a code block
```

The book again [@meeus1998-ch41].

## References

These are the sources.

1. Old text, rewritten.

## After

Kept as it was.
"""


def test_numbers_follow_first_use_and_round_trip(tmp_path, lib):
    entries, strings = lib
    page = tmp_path / "page.md"
    page.write_text(PAGE, encoding="utf-8", newline="\n")
    p = R.build(page, entries, strings)
    assert p.problems == [] and p.keys == ["fried1978", "meeus1998-ch41"]
    assert "frames [[1](#ref-fried1978)], as the book says [[1](#ref-fried1978), [2](#ref-meeus1998-ch41)]." in p.new
    assert "The book again [[2](#ref-meeus1998-ch41)]." in p.new
    assert "`[@nowhere]`" in p.new and "[@nothing] in a code block" in p.new and "[10, 25, 50]" in p.new
    assert "## References\n\nThese are the sources.\n\n1. <a id=\"ref-fried1978\"></a>D. L. Fried (1978)" in p.new
    assert "\n2. <a id=\"ref-meeus1998-ch41\"></a>J. Meeus (1998)" in p.new
    assert p.new.endswith("## After\n\nKept as it was.\n")
    page.write_text(p.new, encoding="utf-8", newline="\n")
    again = R.build(page, entries, strings)                    # the output is its own source
    assert again.problems == [] and again.new == p.new
    # a new citation before the others renumbers the page
    page.write_text(p.new.replace("# A page\n", "# A page\n\nFirst [@usno].\n"), encoding="utf-8", newline="\n")
    third = R.build(page, entries, strings)
    assert "First [[1](#ref-usno)]" in third.new and "frames [[2](#ref-fried1978)]" in third.new
    assert "\n1. <a id=\"ref-usno\"></a>U.S. Naval Observatory" in third.new
    assert "[`DATA-CREDITS.md`](../DATA-CREDITS.md)" not in third.new         # the page is outside the repository


def test_problems_are_reported(tmp_path, lib):
    entries, strings = lib
    page = tmp_path / "page.md"
    page.write_text("A claim [3] and [@nobody].\n[1]: https://example.org\n\n## References\n\n1. x\n")
    probs = R.build(page, entries, strings).problems
    assert any("[3] is a number, not a key" in p for p in probs)
    assert any("[@nobody] isn't in the library" in p for p in probs)
    page.write_text("A misspelt key [@druckmüller2009] and a comma list [@a, @b].\n")
    assert sum("can't read the citation" in p for p in R.build(page, entries, strings).problems) == 2
    assert not any("[1]" in p for p in probs)                  # [1]: url is a link definition
    page.write_text("Wrapped at the end of a line\n[22]:\n\n- a list\n")
    assert any("[22] is a number" in p for p in R.build(page, entries, strings).problems)
    page.write_text("Nothing cited.\n\n## References\n\n1. x\n")
    assert any("cites nothing" in p for p in R.build(page, entries, strings).problems)


def test_windows_line_endings_stay(tmp_path, lib):
    """A checkout with CRLF line endings (Git's autocrlf on Windows) is read and written back with them."""
    entries, strings = lib
    page = tmp_path / "page.md"
    page.write_bytes(PAGE.replace("\n", "\r\n").encode("utf-8"))
    p = R.build(page, entries, strings)
    assert p.problems == [] and "\r\n" in p.new and "\n" not in p.new.replace("\r\n", "")
    page.write_bytes(p.new.encode("utf-8"))
    assert R.build(page, entries, strings).new == p.new


CODE = """import os


class Stack:
    def run(self):
        return 1


def classify_single(frame):
    limit = 12   # stars for a light
    return frame


KEEP = 0.5
""".splitlines()


def test_anchors():
    assert R.locate(CODE, "classify_single") == (9, 9)
    assert R.locate(CODE, "classify_single+3") == (9, 11)
    assert R.locate(CODE, "Stack.run") == (5, 5)
    assert R.locate(CODE, "KEEP") == (14, 14)
    assert R.locate(CODE, '"stars for  a light"') == (10, 10)          # spaces count as one
    assert R.locate(CODE, "'return'^2") == (11, 11)
    assert R.locate(CODE, "L4+2") == (4, 5)
    for bad in ("nothing", '"no such text"', "L99", "KEEP+5"):
        with pytest.raises(R.RefError):
            R.locate(CODE, bad)


def test_code_keys_and_pins(monkeypatch):
    sha = "f" * 40
    monkeypatch.setitem(R._SHOW, (sha, "_tools/astrocore/astrocore/inventory.py"), CODE)
    monkeypatch.setattr(R, "git_show", lambda c, p: R._SHOW.get((c, p)))
    assert R.find_path(sha, "astrocore/inventory.py") == "_tools/astrocore/astrocore/inventory.py"
    assert R.code_entry("code:astrocore/inventory.py#classify_single", sha) == (
        f"Code: [`astrocore/inventory.py, classify_single`]({R.BLOB}{sha}/_tools/astrocore/astrocore/inventory.py#L9).")
    text = "Code: [`inventory`](pin:astrocore/inventory.py#classify_single+3) and [x](<pin:astrocore/inventory.py#\"for a light\">)."
    out = R.resolve_pins(text, sha, "here")
    assert "inventory.py#L9-L11)" in out and "inventory.py#L10)" in out
    with pytest.raises(R.RefError, match="isn't in the repository"):
        R.resolve_pins("[x](pin:nowhere.py)", sha, "here")
    assert R.key_of(R.anchor_id("code:astrocore/inventory.py#classify_single")) == \
        "code:astrocore/inventory.py#classify_single"
    assert R.key_of(R.anchor_id("fried1978")) == "fried1978"


def test_links_from_the_library_follow_the_page():
    entry = "Credited in [`DATA-CREDITS.md`](DATA-CREDITS.md); [web](https://x.org), [here](#a)."
    assert R.relink(entry, "_tools/planetproc/HOW-IT-WORKS.md") == \
        "Credited in [`DATA-CREDITS.md`](../../DATA-CREDITS.md); [web](https://x.org), [here](#a)."
    assert R.relink(entry, "README.md") == entry


def test_the_library_is_kept_in_key_order(tmp_path, monkeypatch, capsys):
    bib = tmp_path / "a.bib"
    monkeypatch.setattr(R, "LIBRARY", tmp_path)
    bib.write_text("% kept on top\n\n@string{pin = {abc}}\n\n@misc{b2,\n  text = {B, a@x},\n}\n@misc{a1,\n  text = {A},\n}\n",
                   encoding="utf-8")
    assert "'a1'" in R.out_of_order()[0]
    assert R.main(["--sort"]) == 0
    text = bib.read_text(encoding="utf-8")
    assert text.startswith("% kept on top") and text.index("@string") < text.index("{a1,") < text.index("{b2,")
    assert not R.out_of_order() and set(R.load_library(tmp_path)[0]) == {"a1", "b2"}


def test_an_entry_that_no_page_cites_fails_the_check(monkeypatch, capsys):
    entry = type("Entry", (), {"where": "made-up.bib:1", "fields": {"title": "A source"}, "text": ""})
    monkeypatch.setattr(R, "_number_pages", lambda *a: ([], [], {"used"}))
    monkeypatch.setattr(R, "_load_checked", lambda: ({"used": entry, "spare": entry}, {}))
    assert R.main(["--check"]) == 0
    assert R.main(["--unused"]) == 0                                         # on its own it only lists them
    assert R.main(["--check", "--unused"]) == 1 and "spare  (made-up.bib:1)" in capsys.readouterr().out


def test_every_page_cites_keys_in_the_library():
    """Every key the repository's pages cite is in the library. (CI's lint job runs the full
    `refs.py --check`, which also resolves the pins: that needs the pinned commits, which a shallow
    clone doesn't have.)"""
    library, _ = R.load_library()
    missing = []
    for page in R.pages():
        body = R.split_refs(page.read_text(encoding="utf-8"))[0]
        for _, _, keys in R._cites(body):
            missing += [f"{page.name}: {k}" for k in keys if not k.startswith(("code:", "test:")) and k not in library]
    assert missing == []


def test_repin_moves_only_the_chosen_entries(tmp_path, monkeypatch):
    """--repin --key re-pins those entries after finding their anchors at the new commit; the rest stay."""
    import subprocess
    head = subprocess.run(["git", "-C", str(R.REPO), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    if not head:
        pytest.skip("SKIP: not a git clone")
    old = "a" * 40
    folder = tmp_path / "references"
    folder.mkdir()
    (folder / "own.bib").write_text(
        f"@misc{{one, text = {{[x](pin:dev/refs.py#repin)}}, commit = {{{old}}}}}\n"
        f"@misc{{two, text = {{[y](pin:dev/refs.py#main)}}, commit = {{{old}}}}}\n", encoding="utf-8")
    monkeypatch.setattr(R, "LIBRARY", folder)
    assert R.repin("HEAD", ["one"]) == 0
    text = (folder / "own.bib").read_text(encoding="utf-8")
    assert f"commit = {{{head}}}" in text.split("@misc{two")[0] and f"commit = {{{old}}}" in text.split("@misc{two")[1]
    (folder / "own.bib").write_text("@misc{bad, text = {[z](pin:dev/refs.py#no_such_function)}}\n", encoding="utf-8")
    assert R.repin("HEAD") == 1
