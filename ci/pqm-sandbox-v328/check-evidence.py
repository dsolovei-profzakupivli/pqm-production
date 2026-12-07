"""Require complete, case-level evidence before giving the supplemental job a PASS."""
from collections import Counter
import json
from pathlib import Path
import traceback
import re
import sys

root = None
contract = json.loads((Path(__file__).parent / "contract.json").read_bytes())

def read(name):
    return (root / name).read_text(encoding="utf-8")

def sections(text, prefix):
    return [json.loads(line[len(prefix):]) for line in text.splitlines() if line.startswith(prefix)]

def row(text, prefix):
    rows = sections(text, prefix)
    assert len(rows) == 1, f"{prefix.strip()}: expected one record, got {len(rows)}"
    return rows[0]

def check_transport(label, log):
    client = sections(log, "TCP ")
    assert client, label
    server = set()
    for line in read(f"{label}-server.log").splitlines():
        if line.startswith('{"request":'):
            event = json.loads(line)
            server.add((event["method"], event["request"], int(event["status"])))
    positive = Counter()
    for group in client:
        for event in group:
            if 200 <= event["status"] < 300:
                assert event["addr"]["ipAddress"] == "127.0.0.1"
                assert (event["method"], event["path"], event["status"]) in server, event
                positive[event["path"]] += 1
    assert positive["/"] and positive["/api/auth/me"], label
    return positive

def identity():
    assert read("tested-sha.txt").strip() == contract["candidate_sha"]
    assert read("tested-tree.txt").strip() == contract["candidate_tree"]
    stock = json.loads(read("stock-gate.json"))
    assert stock == {"run_id": contract["stock"]["run_id"], "run_attempt": contract["stock"]["attempt"],
                     "job_id": contract["stock"]["job_id"], "conclusion": "success",
                     "candidate_sha": contract["candidate_sha"], "candidate_tree": contract["candidate_tree"]}
    for name in ("tested-sha", "ci-harness-sha", "ci-harness-tree"):
        assert re.fullmatch("[a-f0-9]{40}", read(name + ".txt").strip())
    for name in ("assets-archive.log", "assets-image.log"):
        assert f"PUBLIC_ASSETS_PASS={contract['public_assets']}" in read(name)


def core():
    core = read("core.log")
    results = json.loads(read("core-contract.json"))
    expected = {"role-admin","role-officer","role-viewer","history","static","protocol-drilldown",
                "protocol-reassignment","edr-types","suppliers","columns"}
    assert set(results) == expected, set(results)
    failed = {key: value for key, value in results.items() if value["status"] != "PASS"}
    assert not failed, failed
    assert row(core, "PROTOCOL_DRILLDOWN ") == {"groups": 7, "links": 14}
    assert len(row(core, "PROTOCOL_REASSIGNMENT ")["cases"]) == 3
    assert row(core, "EDR_TYPES ") == {"groups": 4, "draftRestore": True, "listKpiCsvAndGet": True}
    assert set(row(core, "HISTORY ")["returns"]) == {"app", "browser"}
    assert row(core, "LEGACY_HISTORY_COLUMNS ")["restoredAfterReload"]
    assert row(core, "SUPPLIERS_HOME_END ")["exactSearch"]
    assert all(row(core, "STATIC ").values())
    roles = sections(core, "ROLE ")
    assert len(roles) == 3 and {role["role"] for role in roles} == {"admin", "officer", "viewer"}
    assert all(role["themes"] == ["light", "dark"] for role in roles)
    core_tcp = check_transport("core", core)
    assert all(core_tcp[path] > 0 for path in ("/api/applications", "/api/application-history", "/api/uo-work-queue", "/api/suppliers-registry"))


def queue_faults():
    queue = read("queue-faults.log")
    checks = sections(queue, "CHECK ")
    assert {case["number"] for case in checks} == set(range(1, 12))
    assert all(case["issued"] == 1 for case in checks if case["number"] == 10)
    assert {case["component"] for case in checks if case["number"] == 10} == {"operations", "stats", "progress"}
    assert {(case["component"], case["lateStatus"]) for case in checks if case["number"] == 9} == {
        (part, status) for part in ("operations", "stats", "progress") for status in (200, 503)
    }
    assert "QUEUE_RESILIENCE=PASS faults" in queue
    assert check_transport("queue-faults", queue)["/api/uo-work-queue"]

def queue_geometry():
    assert "QUEUE_RESILIENCE=PASS geometry" in read("queue-geometry.log")
    assert check_transport("queue-geometry", read("queue-geometry.log"))["/api/uo-work-queue"]
    assert len(json.loads(read("geometry.json"))) == 4

def officer():
    assert re.search(r"Ran 6 tests?\b", read("officer.log")) and re.search(r"^OK\r?$", read("officer.log"), re.M)


def browser():
    browser = json.loads(read("browser-contract.json"))
    fixed = ("protected-cache-and-guards", "manual-classification-sandbox", "real-browser-cache",
             "reload-runtime-winter", "halloween-cache", "missing-static")
    keys = set(fixed) | {f"keyboard-{i}-{r}" for i in (1, 2, 3) for r in ("admin", "officer", "viewer")}
    assert set(browser) == keys and all(case["status"] == "PASS" for case in browser.values())
    assert all([theme["theme"] for theme in browser[key]["observation"]] == ["light","dark"]
               for key in keys if key.startswith("keyboard-"))
    presses = [case for key in keys if key.startswith("keyboard-") for case in browser[key]["observation"]]
    assert len(presses) == 18
    assert all(case["events"] == [["End", True, True], ["Home", True, True]] and
               case["bottom"]["visible"] and case["focus"]["visible"] and case["settled"] for case in presses)
    assert all(browser[key]["pages"] == [100,75] and browser[key]["restore"] for key in keys if key.startswith("keyboard-"))
    reloads = browser["reload-runtime-winter"]["cases"]
    assert len(reloads) == 4 and {(case["theme"],case["hard"]) for case in reloads} == {
        (theme, hard) for theme in ("light", "dark") for hard in (False, True)
    }
    assert all(case["status"] == 200 and case["jobs"] for case in reloads)
    assert check_transport("browser", read("browser.log"))["/api/runtime-features"]


def backlog():
    payload = json.loads(read("backlog/measurements.json"))
    identity = payload["identity"]
    assert identity["candidate"] == read("tested-sha.txt").strip()
    assert identity["tree"] == read("tested-tree.txt").strip()
    assert identity["image"] == read("image-id.txt").strip()
    assert identity["workload_sha256"] == contract["ci_file_sha256"]["ci/pqm-sandbox-v328/backlog-client.py"]
    [outcome] = payload["outcomes"]
    assert outcome["PQM_TCP_BACKLOG"] == outcome["service"]["request_queue_size"] == 64
    assert outcome["service"]["somaxconn"] >= 64 and outcome["test_execution"] == "PASS"
    assert outcome["host_config"]["Memory"] == outcome["host_config"]["MemorySwap"] == 2**31
    assert outcome["host_config"]["NanoCpus"] == 10**9
    assert outcome["host_config"]["NetworkMode"] == "none"
    quota, period = map(int, outcome["cgroup_limits"]["cpu_max"].split())
    assert quota == period and outcome["cgroup_limits"]["memory_max"] == 2**31
    assert outcome["cgroup_limits"]["memory_swap_max"] == 0
    waves = outcome["waves"]
    assert Counter((w["clients"], w["repeat"]) for w in waves) == Counter(
        (n, r) for n in (6,24,48,96) for r in (1,2,3)
    )
    assert all(len(w["requests"]) == w["clients"] and w["oom_events_delta"] == w["oom_kills_delta"] == 0 for w in waves)
    endpoints = {"/styles.css", "/app.js", "/assets/winter/day.jpg", "/assets/winter/night.jpg",
                 "/api/uo-work-queue:operations", "/api/uo-work-queue:application-statistics"}
    for wave in waves:
        assert Counter(r["endpoint"] for r in wave["requests"]) == {
            endpoint: wave["clients"] // len(endpoints) for endpoint in endpoints
        }
        assert set(wave["tcp_delta"]) == {"ListenOverflows", "ListenDrops"}
        assert all(isinstance(delta,int) and delta >= 0 for delta in wave["tcp_delta"].values())
        assert wave["cgroup_throttled_usec"] >= 0
        assert wave["cgroup_nr_throttled"] >= 0 and wave["cgroup_nr_periods"] >= 0
        assert {r["request_id"] for r in wave["requests"]} == {
            f"{wave['clients']}-{wave['repeat']}-{i}" for i in range(wave["clients"])
        }
    results = [r for w in waves for r in w["requests"]]
    assert len(results) == 522
    valid = [r for r in results if r["status"] == r.get("http_status") == 200
             and 0 < r["bytes"] == r["content_length"]
             and 0 <= r["connect_ms"] <= r["headers_ms"] <= r["total_ms"] <= 1500]
    assert len(valid) == 522, f"complete requests within 1500 ms: {len(valid)}/522"
    server = {r["backlog_request"]: r for r in outcome["server_timings"]}
    assert len(server) == len(outcome["server_timings"]) and set(server) == {r["request_id"] for r in results}
    assert all(server[r["request_id"]]["endpoint"] == r["endpoint"] for r in results)
    assert all(r["handler_returned"] and r["status"] == 200 and
               0 <= r["headers_handler_ms"] <= r["completion_handler_ms"] for r in server.values())
    totals = json.loads(read("backlog/summary.json"))["sandbox/64"]
    assert (totals["result"], totals["requests"], totals["valid"], totals["no_oom"]) == ("PASS",522,522,True)
    assert set(totals["endpoints"]) == endpoints
    assert all(item["status"] == {"200":87} and item["matched_server"] == 87 and
               all(item["client_ms"][key] is not None for key in ("connect_ms","headers_ms","total_ms")) and
               all(item["server_ms"].values()) for item in totals["endpoints"].values())
    assert "BACKLOG_LINUX_QUOTAS=PASS 522/522 at 64" in read("backlog.log")

def backlog_cleanup():
    [outcome] = json.loads(read("backlog/measurements.json"))["outcomes"]
    assert outcome["cleanup"] == {"server_log":"PASS", "container":"PASS", "scratch":"PASS"}, outcome["cleanup"]


def phase_execution():
    required = {"core","core-cleanup","queue-faults","queue-faults-cleanup","queue-geometry",
                "queue-geometry-cleanup","browser","browser-cleanup","officer","backlog"}
    phases = [line.split("\t") for line in read("phases.tsv").splitlines()]
    assert len(phases) == len(required) and {name for name, _ in phases} == required
    assert all(value == "PASS" for _, value in phases), phases


def main(evidence):
    global root
    root = Path(evidence)
    results = {}
    for check in (identity,core,queue_faults,queue_geometry,officer,browser,backlog,backlog_cleanup,phase_execution):
        try:
            check()
            results[check.__name__] = {"status":"PASS"}
        except (FileNotFoundError, KeyError):
            results[check.__name__] = {"status":"BLOCKED", "diagnostic":traceback.format_exc()}
        except Exception:
            results[check.__name__] = {"status":"FAIL", "diagnostic":traceback.format_exc()}
        print(check.__name__, results[check.__name__], flush=True)
    (root / "verification.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    if any(result["status"] != "PASS" for result in results.values()):
        return 1
    print("SANDBOX_V328_SUPPLEMENTAL=PASS protocol=14 queue=11 runtime=4 keyboard=18 backlog=522")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
