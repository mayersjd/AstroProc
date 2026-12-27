"""The update notice's rules (#1231): the comparison, the once-a-day rule and GitHub's answer, with a stand-in
server, never GitHub.

    python tests/updatecheck_check.py
"""
import http.server
import json
import os
import re
import sys
import threading
import time
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from astrogui.core import updatecheck as U  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


# ---------------------------------------------------------------- versions
check(U.parse("1.5.0") == (1, 5, 0) and U.parse("v1.10.2") == (1, 10, 2) and U.parse("1.5.0+dev") == (1, 5, 0)
      and U.parse("1.5") is None and U.parse("") is None, "versions read: 1.5.0, v1.10.2, 1.5.0+dev")
check(not U.newer("1.4.0", "1.5.0"), "older: not newer")
check(not U.newer("1.5.0", "1.5.0"), "the same: not newer")
check(U.newer("1.5.1", "1.5.0") and U.newer("1.10.0", "1.9.9") and U.newer("2.0.0", "1.99.0"), "newer, by number")
check(not U.newer("1.5.0", "1.5.0+dev") and U.newer("1.6.0", "1.5.0+dev"),
      "a clone of main (+dev) isn't told to go back to the release it builds on")
check(not U.newer("garbage", "1.5.0") and not U.newer("1.6.0", ""), "a version that can't be read: no notice")

# ---------------------------------------------------------------- once a day
now = datetime(2026, 12, 25, 12, 0)
check(U.due(None, now) and U.due("", now) and U.due("not a time", now), "never checked: due")
check(not U.due((now - timedelta(hours=23)).isoformat(), now) and U.due((now - timedelta(hours=24)).isoformat(), now),
      "at most once a day")
check(U.due((now + timedelta(days=2)).isoformat(), now), "a check from the future (the clock was put back): due")

# ---------------------------------------------------------------- the notice
rel = {"version": "1.6.0", "url": "https://github.com/mayersjd/AstroProc/releases/tag/v1.6.0"}
n = U.notice(rel, "1.5.0")
check(n and n["version"] == "1.6.0" and "1.6.0 is out" in n["text"] and "you have 1.5.0" in n["text"]
      and n["whats_new"] == rel["url"] and n["how_to_update"].startswith(U.INSTALL + "#updating-the-"),
      f"newer: a line with what's new and how to update ({n})")

# How to update opens a part of the guide that exists (#1277): the file and the heading, in this repository
repo = Path(__file__).resolve().parents[3]
guide = repo / U.INSTALL_DOC
check(guide.is_file() and U.INSTALL.endswith("/blob/main/" + U.INSTALL_DOC),
      f"the guide is where the link says: {U.INSTALL_DOC}")
headings = {U.anchor(h) for h in re.findall(r"^#+ (.+)$", guide.read_text(encoding="utf-8"), re.M)}
for download in (True, False):
    url = U.notice(rel, "1.5.0", download=download)["how_to_update"]
    part = url.split("#", 1)[1]
    check(part in headings, f"download={download}: {part} is a heading of the guide")
check(U.notice(rel, "1.5.0", download=True)["how_to_update"].endswith("#updating-the-download")
      and U.notice(rel, "1.5.0", download=False)["how_to_update"].endswith("#updating-the-source"),
      "a download is sent to Updating the download, a clone to Updating the source")
check(U.anchor("What is in the AstroProc folder") == "what-is-in-the-astroproc-folder"
      and U.anchor("Setup options (advanced)") == "setup-options-advanced", "GitHub's anchors")
check(U.notice(rel, "1.5.0", skipped="1.6.0") is None, "skipped: hidden ...")
check(U.notice({**rel, "version": "1.6.1"}, "1.5.0", skipped="1.6.0") is not None, "... until the next one")
check(U.notice(rel, "1.6.0") is None and U.notice(None, "1.5.0") is None, "the same, or no answer: nothing")


# ---------------------------------------------------------------- what the settings keep
class Settings(dict):
    def set(self, k, v):
        self[k] = v


off_env = os.environ.pop(U.OFF_ENV, None)
st = Settings()
check(U.on(st), "the check is on from the start")
st[U.ON_KEY] = False
check(not U.on(st), "the setting turns it off")
st[U.ON_KEY] = True
os.environ[U.OFF_ENV] = "1"
check(not U.on(st), "never in the test suite (nothing asked of GitHub)")
os.environ.pop(U.OFF_ENV)
if off_env is not None:
    os.environ[U.OFF_ENV] = off_env
check(U.shown(st, "1.5.0") is None, "no check yet: no notice")
U.remember(st, {"version": "1.6.0", "url": rel["url"]}, now)
check(st[U.LAST_KEY] == now.isoformat(timespec="seconds") and not U.due(st[U.LAST_KEY], now + timedelta(hours=1)),
      "a check is remembered, and the next is a day later")
n = U.shown(st, "1.5.0")
check(n is not None and n["version"] == "1.6.0" and n["whats_new"] == rel["url"], "the release found is shown")
U.remember(st, None, now + timedelta(days=1))
check(U.shown(st, "1.5.0") is not None, "a failed check keeps the release found before")
check(U.shown(st, "1.6.0") is None and U.shown(st, "1.6.0+dev") is None, "after updating: no notice")
U.skip(st, "1.6.0")
check(U.shown(st, "1.5.0") is None, "Skip this version hides it")
U.remember(st, {"version": "1.7.0", "url": rel["url"]}, now + timedelta(days=2))
check((U.shown(st, "1.5.0") or {}).get("version") == "1.7.0", "the next version is shown again")
st[U.ON_KEY] = False
check(U.shown(st, "1.5.0") is None, "the check turned off: no notice")
st[U.ON_KEY] = True
st[U.SEEN_KEY] = {"version": "nonsense", "url": "javascript:alert(1)"}
check(U.shown(st, "1.5.0") is None, "a release in the settings that doesn't read as one: no notice")

# ---------------------------------------------------------------- GitHub's answer, from a stand-in
ANSWERS = {
    "/newer": (200, {"tag_name": "v1.6.0", "html_url": rel["url"], "draft": False, "prerelease": False}),
    "/draft": (200, {"tag_name": "v1.7.0", "html_url": rel["url"], "draft": True}),
    "/pre": (200, {"tag_name": "v1.7.0-rc1", "html_url": rel["url"], "prerelease": True}),
    "/garbled": (200, "not json at all"),
    "/no-url": (200, {"tag_name": "v1.6.0", "html_url": "javascript:alert(1)"}),
    "/limit": (403, {"message": "API rate limit exceeded"}),
}


given_up = threading.Event()               # set once the check has stopped waiting for the slow answer


class Server(http.server.ThreadingHTTPServer):
    """Its threads end before the script does: one that is still writing as Python exits aborts it (#1356)."""

    daemon_threads = False                 # server_close() then waits for them


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):  # noqa: N802
        if self.path == "/slow":
            given_up.wait(10)
            return                         # nobody is listening any more
        code, body = ANSWERS.get(self.path, (200, {"tag_name": "v1.6.0", "html_url": rel["url"]}))
        data = body.encode() if isinstance(body, str) else json.dumps(body).encode()
        self.send_response(code)
        self.end_headers()
        self.wfile.write(data)


srv = Server(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"
direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))      # not through this computer's proxy
check(U.fetch(base + "/newer", opener=direct) == {"version": "1.6.0", "url": rel["url"]}, "a release is read")
for path, what in (("/draft", "a draft"), ("/pre", "a pre-release"), ("/garbled", "an answer that can't be read"),
                   ("/no-url", "an answer without a web page"), ("/limit", "GitHub's rate limit")):
    check(U.fetch(base + path, opener=direct) is None, f"{what}: no release, no error")
t = time.monotonic()
check(U.fetch(base + "/slow", timeout=0.5, opener=direct) is None and time.monotonic() - t < 1.8,
      "a slow answer: given up after the time limit")
given_up.set()
srv.shutdown()
srv.server_close()
check(not [t for t in threading.enumerate() if t is not threading.main_thread() and not t.daemon], "the server's threads have ended")
check(U.fetch(base + "/newer", timeout=1, opener=direct) is None, "no server (no internet): no release, no error")

print(f"\n{'ALL PASSED' if not fails else str(len(fails)) + ' FAILED'}")
sys.exit(1 if fails else 0)
