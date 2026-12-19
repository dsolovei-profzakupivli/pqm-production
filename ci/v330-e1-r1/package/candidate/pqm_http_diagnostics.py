"""Opt-in, structured HTTP write diagnostics for the isolated server."""

import json
import os
import re
import sys
import threading
import time

TRACE = os.getenv("PQM_HTTP_TRACE") == "1"
RENDER_ID = re.compile(r"(?:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}(?:-[0-9a-f]{4}-[0-9a-f]{12})?)\Z", re.I)
SAFE_ROUTES = {"/api/health": "health", "/api/uo-work-queue": "work_queue"}
TRACE_LOCK = threading.Lock()


class MeasuredOutput:
    def __init__(self, output, trace):
        self.output = output
        self.trace = trace

    def __getattr__(self, name):
        return getattr(self.output, name)

    def write(self, data):
        try:
            count = self.output.write(data)
        except OSError as error:
            self.trace["write_error"] = type(error).__name__
            raise
        if self.trace["headers_ms"] is not None:
            self.trace["body_written"] += count
        return count


class HttpExperiment:
    def handle_one_request(self):
        if not TRACE:
            return super().handle_one_request()
        self._pqm_started = time.perf_counter()
        trace = self._pqm_trace = {
            "status": None, "headers_ms": None, "body_expected": None, "body_written": 0, "write_error": None,
        }
        self.headers = None
        original = self.wfile
        self.wfile = MeasuredOutput(original, trace)
        try:
            return super().handle_one_request()
        except OSError as error:
            self.note_pqm_disconnect(error)
            raise
        finally:
            self.wfile = original
            if trace["status"] is not None or trace["write_error"]:
                identifier = self.headers.get("Rndr-Id", "") if self.headers is not None else ""
                path = getattr(self, "path", "").partition("?")[0]
                route = SAFE_ROUTES.get(path) or ("static" if path.endswith((".css", ".js", ".png", ".webp", ".jpg", ".svg")) else "other")
                method = getattr(self, "command", None)
                outcome = "complete_local_write" if (
                    trace["headers_ms"] is not None and not trace["write_error"] and
                    (method == "HEAD" or trace["body_expected"] == trace["body_written"])
                ) else "incomplete_local_write"
                line = "PQM_HTTP " + json.dumps({
                    **trace, "rndr_id": identifier if RENDER_ID.fullmatch(identifier) else None,
                    "route": route, "elapsed_ms": self._pqm_ms(), "outcome": outcome,
                }, separators=(",", ":")) + "\n"
                with TRACE_LOCK:
                    sys.stderr.write(line)
                    sys.stderr.flush()

    def _pqm_ms(self):
        return round((time.perf_counter() - self._pqm_started) * 1000, 3)

    def note_pqm_disconnect(self, error):
        if TRACE:
            self._pqm_trace["write_error"] = type(error).__name__

    def log_request(self, code="-", size="-"):
        if TRACE:
            self._pqm_trace["status"] = code
        else:
            super().log_request(code, size)

    def log_error(self, fmt, *args):
        if not TRACE:
            super().log_error(fmt, *args)

    def send_header(self, keyword, value):
        if TRACE and keyword.lower() == "content-length":
            self._pqm_trace["body_expected"] = int(value)
        super().send_header(keyword, value)

    def end_headers(self):
        super().end_headers()
        if TRACE:
            self._pqm_trace["headers_ms"] = self._pqm_ms()
