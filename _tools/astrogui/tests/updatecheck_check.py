"""The update notice's rules (#1231): the comparison, the once-a-day rule and GitHub's answer, with a stand-in
server, never GitHub.

    python tests/updatecheck_check.py
"""
import http.server
import json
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
      and n["whats_new"] == rel["url"] and n["how_to_update"].endswith("INSTALL.md"),
      f"newer: a line with what's new and how to update ({n})")
check(U.notice(rel, "1.5.0", skipped="1.6.0") is None, "skipped: hidden ...")
check(U.notice({**rel, "version": "1.6.1"}, "1.5.0", skipped="1.6.0") is not None, "... until the next one")
check(U.notice(rel, "1.6.0") is None and U.notice(None, "1.5.0") is None, "the same, or no answer: nothing")

# ---------------------------------------------------------------- GitHub's answer, from a stand-in
ANSWERS = {
    "/newer": (200, {"tag_name": "v1.6.0", "html_url": rel["url"], "draft": False, "prerelease": False}),
    "/draft": (200, {"tag_name": "v1.7.0", "html_url": rel["url"], "draft": True}),
    "/pre": (200, {"tag_name": "v1.7.0-rc1", "html_url": rel["url"], "prerelease": True}),
    "/garbled": (200, "not json at all"),
    "/no-url": (200, {"tag_name": "v1.6.0", "html_url": "javascript:alert(1)"}),
    "/limit": (403, {"message": "API rate limit exceeded"}),
}


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):  # noqa: N802
        if self.path == "/slow":
            time.sleep(2)
        code, body = ANSWERS.get(self.path, (200, {"tag_name": "v1.6.0", "html_url": rel["url"]}))
        data = body.encode() if isinstance(body, str) else json.dumps(body).encode()
        self.send_response(code)
        self.end_headers()
        self.wfile.write(data)


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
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
srv.shutdown()
srv.server_close()
check(U.fetch(base + "/newer", timeout=1, opener=direct) is None, "no server (no internet): no release, no error")

print(f"\n{'ALL PASSED' if not fails else str(len(fails)) + ' FAILED'}")
sys.exit(1 if fails else 0)
