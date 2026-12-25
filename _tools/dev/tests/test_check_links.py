"""dev/check_links.py (#1233): the docs' outside addresses collected, and each of the report's groups from a
stand-in server (never the real websites)."""
import http.server
import sys
import threading
import time
import urllib.request
from pathlib import Path

import pytest

DEV = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DEV))
import check_links as L  # noqa: E402


class _Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _go(self, body: bool):
        p = self.path
        moves = {"/moved": (301, "/ok"), "/moved308": (308, "/ok"), "/temp": (302, "/ok"), "/doi/x": (301, "/ok"),
                 "/loop": (302, "/loop")}
        if p in moves:
            code, to = moves[p]
            self.send_response(code)
            self.send_header("Location", to)
            self.end_headers()
            return
        if p == "/slow":
            time.sleep(1.5)
        if p == "/get-only" and self.command == "HEAD":
            self.send_response(405)
            self.end_headers()
            return
        code = {"/ok": 200, "/gone": 404, "/gone410": 410, "/forbidden": 403, "/busy": 429, "/broken": 503,
                "/slow": 200, "/get-only": 200}.get(p, 404)
        self.send_response(code)
        self.end_headers()
        if body and code == 200:
            self.wfile.write(b"ok")

    def do_HEAD(self):  # noqa: N802
        self._go(False)

    def do_GET(self):  # noqa: N802
        self._go(True)


@pytest.fixture(scope="module")
def server():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv.server_address[1]
    srv.shutdown()


@pytest.fixture(autouse=True)
def no_proxy(monkeypatch):
    """Straight to the stand-in, never through this computer's proxy."""
    monkeypatch.setattr(L, "_OPENER", urllib.request.build_opener(urllib.request.ProxyHandler({}), L._NoRedirect))
    monkeypatch.setattr(L, "TIMEOUT_S", 1)


@pytest.mark.parametrize("path,result,status", [
    ("/ok", L.OK, "200"), ("/temp", L.OK, "200"), ("/get-only", L.OK, "200"),
    ("/gone", L.GONE, "404"), ("/gone410", L.GONE, "410"),
    ("/moved", L.MOVED, "301"), ("/moved308", L.MOVED, "301"),
    ("/forbidden", L.UNCHECKED, "403"), ("/busy", L.UNCHECKED, "429"), ("/broken", L.UNCHECKED, "503"),
    ("/slow", L.UNCHECKED, "time-out"), ("/loop", L.UNCHECKED, "too many redirects"),
])
def test_each_group(server, path, result, status):
    got = L.check_once(f"http://127.0.0.1:{server}{path}")
    assert got[:2] == (result, status), got
    if result == L.MOVED:
        assert got[2] == f"http://127.0.0.1:{server}/ok"


def test_no_such_host():
    assert L.check_once("http://no-such-host.invalid/page")[:2] == (L.GONE, "no such host")


def test_a_doi_redirect_is_not_a_move(server, monkeypatch):
    monkeypatch.setattr(L, "DOI_HOSTS", {"localhost"})
    assert L.check_once(f"http://localhost:{server}/doi/x")[0] == L.OK


def test_a_second_try_and_a_pause_between_requests(server):
    links = {u: L.Link(u, ["a.md:1"]) for u in (f"http://127.0.0.1:{server}/ok", f"http://127.0.0.1:{server}/gone",
                                                 f"http://127.0.0.1:{server}/moved")}
    t = time.monotonic()
    L.check(links, pause=0.3, retry_pause=0.1, say=None)
    took = time.monotonic() - t
    assert [ln.result for ln in links.values()] == [L.OK, L.GONE, L.MOVED]
    assert took >= 0.3 * 3                    # three requests and the second try to one website, each 0.3 s apart
    text = L.report(links)
    assert "3 addresses: 1 answered, 1 gone, 1 moved for good, 0 couldn't be checked" in text
    assert "## Gone (1)" in text and f"now http://127.0.0.1:{server}/ok" in text and "a.md:1" in text
    assert "Couldn't check" not in text


def test_collecting(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "references").mkdir()
    md = tmp_path / "docs" / "guide.md"
    md.write_text("See [the paper](https://journal.org/a/1). Also https://www.site.org/x/(y).\n"
                  "Our code: https://github.com/mayersjd/AstroProc/blob/abc/x.py#L3 and http://localhost:8000/\n"
                  "An example: https://example.com/foo, a template https://host.org/{id}, and "
                  "(https://journal.org/a/1).\n", encoding="utf-8")
    bib = tmp_path / "docs" / "references" / "lit.bib"
    bib.write_text("@article{x,\n  doi = {10.1000/xyz},\n  adsurl = {https://ui.adsabs.harvard.edu/abs/1}\n}\n",
                   encoding="utf-8")
    links = L.collect([md, bib], tmp_path)
    assert sorted(links) == ["https://doi.org/10.1000/xyz", "https://journal.org/a/1",
                             "https://ui.adsabs.harvard.edu/abs/1", "https://www.site.org/x/(y)"]
    assert links["https://journal.org/a/1"].where == ["docs/guide.md:1", "docs/guide.md:3"]
    assert links["https://doi.org/10.1000/xyz"].where == ["docs/references/lit.bib:2"]


def test_the_repository_has_outside_links():
    found = L.collect(L.files())
    assert len(found) > 50 and not any("github.com/mayersjd/AstroProc" in u for u in found)
