"""A tool's live command: one process that stays running and answers a window's requests, one JSON object per line on
stdin, one per line on stdout (astro-pipeline-interface.md, *Live view*).

On start it prints  {"event": "ready", "protocol": "...", "version": "..."}.
Requests:           {"id": 7, "op": "...", ...}      answers: {"id": 7, "ok": true, "op": "...", "result": {...},
                                                               "messages": [...]}  or  {"id": 7, "ok": false, "error": "..."}
{"op": "quit"} ends it, and so does the end of stdin. A subclass answers the operation `x` in its method op_x(request,
reporter) -> dict; {"_error": "..."} there is an answer that failed. Pictures go to a temporary folder, and only the
last few answers' are kept."""
from __future__ import annotations

import datetime as dt
import json
import shutil
import sys
import tempfile
import threading
import traceback
from pathlib import Path


class Collector:
    """A Reporter stand-in that keeps messages for the answer instead of printing them."""

    def __init__(self):
        self.messages: list[dict] = []

    def info(self, text):
        self.messages.append({"level": "info", "message": str(text)})

    def warning(self, text, items=None):
        msg = {"level": "warning", "message": str(text)}
        if items:
            msg["items"] = [str(i) for i in items]
        self.messages.append(msg)

    def say(self, text=""):
        pass

    error = warning


class Server:
    PROTOCOL = ""
    KEEP = 6                       # answers whose pictures are kept
    ASIDE: tuple[str, ...] = ()    # operations that may be slow and that nothing else waits for

    def __init__(self, version: str, out=None, prefix: str = "astroproc-live-"):
        self.version = version
        self.out = out or sys.stdout
        self.tmp = Path(tempfile.mkdtemp(prefix=prefix))
        self.answers: list[Path] = []
        self.lock = threading.Lock()

    def send(self, obj: dict) -> None:
        from .events import clean
        line = json.dumps(clean(obj), default=str) + "\n"
        with self.lock:
            self.out.write(line)
            self.out.flush()

    def folder(self, rid) -> Path:
        """A new folder for an answer's pictures; the oldest one goes."""
        p = self.tmp / f"answer-{rid}-{dt.datetime.now():%H%M%S%f}"
        p.mkdir(parents=True, exist_ok=True)
        self.answers.append(p)
        while len(self.answers) > self.KEEP:
            shutil.rmtree(self.answers.pop(0), ignore_errors=True)
        return p

    def run(self, stdin=None) -> int:
        stdin = stdin or sys.stdin
        self.send({"event": "ready", "protocol": self.PROTOCOL, "version": self.version})
        try:
            for line in stdin:
                line = line.strip()
                if not line:
                    continue
                try:
                    req = json.loads(line)
                except ValueError:
                    self.send({"id": None, "ok": False, "error": "not JSON"})
                    continue
                if req.get("op") == "quit":
                    self.send({"id": req.get("id"), "ok": True, "result": {}})
                    break
                if req.get("op") in self.ASIDE:
                    threading.Thread(target=lambda r=req: self.send(self.handle(r)), daemon=True).start()
                    continue
                self.send(self.handle(req))
        finally:
            shutil.rmtree(self.tmp, ignore_errors=True)
        return 0

    def handle(self, req: dict) -> dict:
        rid, op = req.get("id"), req.get("op")
        rep = Collector()
        fn = getattr(self, f"op_{op}", None)
        if fn is None:
            return {"id": rid, "ok": False, "error": f"unknown op '{op}'"}
        try:
            res = fn(req, rep)
        except Exception as e:  # noqa: BLE001 - every failure goes back to the window
            return {"id": rid, "ok": False, "error": f"{type(e).__name__}: {e}",
                    "trace": traceback.format_exc(limit=4), "messages": rep.messages}
        if isinstance(res, dict) and res.get("_error"):
            return {"id": rid, "ok": False, "error": res["_error"], "messages": rep.messages}
        return {"id": rid, "ok": True, "op": op, "result": res, "messages": rep.messages}
