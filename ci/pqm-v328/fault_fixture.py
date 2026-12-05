from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import sys
import time
from urllib.parse import parse_qs, urlsplit

source = Path.cwd()
sys.path[:0] = [str(source / "validation"), str(source)]
import edr_classification_browser_fixture as fixture

data = Path(sys.argv[1])
control = data / "fault"
release = data / "release"


def injected_server(address, handler):
    class InjectionHandler(handler):
        def do_GET(self):
            url = urlsplit(self.path)
            if url.path != "/api/uo-work-queue":
                return super().do_GET()
            kind = parse_qs(url.query).get("summary", ["operations"])[0]
            mode = control.read_text(encoding="ascii").strip()
            if mode == "hold503" and kind == "operations":
                deadline = time.monotonic() + 14
                while not release.exists() and time.monotonic() < deadline:
                    time.sleep(.02)
            if kind in mode.removeprefix("503:").split(",") and mode.startswith("503:"):
                print(json.dumps({"tcp_fault": 503, "kind": kind}), file=sys.stderr, flush=True)
                return self.send_json({"error": "CONTROLLED_TCP_503"}, 503)
            return super().do_GET()

    return ThreadingHTTPServer(address, InjectionHandler)


fixture.ThreadingHTTPServer = injected_server
from datetime import date
from unittest.mock import patch
import uo_work_queue


class FixtureDate(date):
    @classmethod
    def today(cls):
        return cls(2026, 12, 5)  # Same calendar day as the browser in Europe/Kyiv.


with patch.object(uo_work_queue, 'date', FixtureDate):
    fixture.serve(data, "start-work-queue")
