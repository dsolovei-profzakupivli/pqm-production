"""Run the candidate's real server class and handler with the shipped synthetic cohort."""
import json
import os
from pathlib import Path
import sys

sys.path[:0] = ["/app/validation", "/app"]
import edr_classification_browser_fixture as fixture


def candidate_server(address, handler):
    import server

    native = server.ExclusiveThreadingHTTPServer(address, handler)
    expected = int(os.environ["PQM_TCP_BACKLOG"]) if "PQM_TCP_BACKLOG" in os.environ else (
        fixture_server.request_queue_size
    )
    assert native.request_queue_size == expected
    maximum = int(Path("/proc/sys/net/core/somaxconn").read_text())
    assert maximum >= expected, (maximum, expected)
    ready = Path("/gate-run/service.json")
    ready.with_suffix(".tmp").write_text(json.dumps({
        "port": native.server_port, "request_queue_size": native.request_queue_size,
        "somaxconn": maximum, "pid": os.getpid(),
    }), encoding="ascii")
    ready.with_suffix(".tmp").rename(ready)
    return native


fixture_server = fixture.ThreadingHTTPServer
fixture.ThreadingHTTPServer = candidate_server
fixture.serve(Path("/tmp/pqm-backlog-data"), "start-work-queue")
