"""Finite synchronized requests over the isolated server namespace."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection, IncompleteRead
import json
import math
from pathlib import Path
import random
import socket
import sys
from threading import Barrier
from time import perf_counter

sys.path[:0] = ["/app/validation", "/app"]
from test_production_supplier_classification import PASSWORD

CONFIG = json.loads(Path("/gate-run/service.json").read_text())
ASSETS = json.loads(Path("/app/pqm-public-assets.json").read_text())
TIMEOUT = 1.5
PATHS = [
    f"/{name}?sha256={ASSETS[name]}"
    for name in ("styles.css", "app.js", "assets/winter/day.jpg", "assets/winter/night.jpg")
] + [
    "/api/uo-work-queue?protocol_from=2026-12-04&protocol_to=2026-12-04",
    "/api/uo-work-queue?summary=application-statistics&date_from=2026-12-04&date_to=2026-12-06",
]


def connect(timeout=TIMEOUT):
    return HTTPConnection("127.0.0.1", CONFIG["port"], timeout=timeout)


def authorize():
    with_response = connect(10)
    try:
        with_response.request("GET", "/api/health")
        response = with_response.getresponse()
        response.read()
        assert response.status == 200, response.status
        with_response.request("POST", "/api/login",
                              json.dumps({"username": "fixture-admin", "password": PASSWORD}),
                              {"Content-Type": "application/json"})
        response = with_response.getresponse()
        response.read()
        assert response.status == 200, response.status
        return response.getheader("Set-Cookie").split(";", 1)[0]
    finally:
        with_response.close()


def request(path, cookie, start=None):
    conn = connect()
    if start:
        start.wait(30)
    started = perf_counter()
    phase = "connect"
    result = {"path": path.partition("?")[0]}
    try:
        conn.connect()
        deadline = started + TIMEOUT
        result["connect_ms"] = (perf_counter() - started) * 1000
        phase = "headers"
        conn.sock.settimeout(max(deadline - perf_counter(), 0.001))
        conn.request("GET", path, headers={"Cookie": cookie, "Connection": "close"})
        response = conn.getresponse()
        result["status"] = response.status
        result["headers_ms"] = (perf_counter() - started) * 1000
        phase = "body"
        # Content-Length is carried by the exact response; reject truncated transfers.
        body = response.read()
        if response.getheader("Content-Length") is not None:
            assert len(body) == int(response.getheader("Content-Length"))
        result["bytes"] = len(body)
        result["total_ms"] = (perf_counter() - started) * 1000
        if result["total_ms"] > TIMEOUT * 1000:
            result.update(status="deadline", phase=phase)
    except (socket.timeout, OSError) as error:
        result.update(status=type(error).__name__, phase=phase)
    except (AssertionError, IncompleteRead):
        result.update(status="truncated-body", phase=phase)
    finally:
        conn.close()
    return result


def main():
    cookie = authorize()
    count, repetition = map(int, sys.argv[1:])
    if not count:
        warm = [request(path, cookie) for path in PATHS]
        print(json.dumps(warm), flush=True)
        assert all(item["status"] == 200 for item in warm), warm
        return
    paths = [PATHS[index % len(PATHS)] for index in range(count)]
    random.Random(328 + repetition).shuffle(paths)
    start = Barrier(count)
    with ThreadPoolExecutor(max_workers=count) as pool:
        rows = list(pool.map(lambda path: request(path, cookie, start), paths))
    good = [row for row in rows if row["status"] == 200]
    pct = {}
    for name in ("connect_ms", "headers_ms", "total_ms"):
        values = sorted(row[name] for row in good)
        pct[name] = {f"p{k}": round(values[math.ceil(len(values) * k / 100) - 1], 3)
                     if values else None for k in (50, 95, 99)}
    print(json.dumps({
        "clients": count, "repeat": repetition, "http_200": len(good),
        "status_counts": dict(Counter(str(row["status"]) for row in rows)),
        "percentiles": pct, "requests": rows,
    }), flush=True)


if __name__ == "__main__":
    main()
