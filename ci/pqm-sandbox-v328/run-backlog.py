"""Run the same finite workload under two exact server-container quotas."""
from hashlib import sha256
import json
from math import ceil
import os
from pathlib import Path
import random
import subprocess
import tempfile
import traceback
from collections import Counter
from time import monotonic, sleep

HERE = Path(__file__).resolve().parent
EVIDENCE = Path(os.environ["PQM_EVIDENCE"]) / "backlog"
IMAGE = os.environ["PQM_IMAGE"]
WAVES = (6, 24, 48, 96)
QUOTAS = {"sandbox": (1, 2)}


def docker(*args, timeout=60):
    result = subprocess.run(["docker", *args], capture_output=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError(f"docker {args[0]} exited {result.returncode}: " +
                           result.stderr.decode(errors="replace"))
    if args[0] == "logs":
        return (result.stdout + b"\n" + result.stderr).decode(errors="replace")
    return result.stdout.decode()


def wait_for_server(container, ready):
    for _ in range(100):
        if ready.is_file():
            return json.loads(ready.read_text())
        if docker("inspect", "-f", "{{.State.Running}}", container).strip() != "true":
            raise RuntimeError("Synthetic backlog server exited before listening")
        sleep(0.2)
    raise TimeoutError("Synthetic backlog server readiness")


def verify_limits(data, cpus, gib):
    quota, period = map(int, data["cpu_max"].split())
    assert quota == cpus * period, data["cpu_max"]
    assert data["memory_max"] == gib * 1024**3, data["memory_max"]
    assert data["memory_swap_max"] == 0, data["memory_swap_max"]


def experiment(quota, backlog, row):
    cpus, gib = QUOTAS[quota]
    limit = f"{gib}g"
    state = Path(tempfile.mkdtemp(prefix="pqm-backlog-", dir=os.environ["RUNNER_TEMP"]))
    scratch = str(state)
    container = None
    try:
        (state / "fault").write_text("normal")
        (state / "db").mkdir()
        arguments = [
            "run", "-d", "-i", "--network", "none", f"--cpus={cpus}",
            f"--memory={limit}", f"--memory-swap={limit}", "--entrypoint", "python",
            "-v", f"{HERE}:/gate:ro", "-v", f"{scratch}:/gate-run",
            "-e", "PQM_EDR_IN_MEMORY=0", "-e", "PQM_V32_TEMP_ROOT=/gate-run/db",
        ]
        if backlog is not None:
            arguments += ["-e", f"PQM_TCP_BACKLOG={backlog}"]
        container = docker(*arguments, IMAGE, "-B", "-u", "/gate/sandbox-fixture.py", "/gate-run").strip()
        row["service"] = wait_for_server(container, Path(scratch) / "service.json")
        assert row["service"]["request_queue_size"] == backlog
        for private in ("password", "database", "roster"):
            del row["service"][private]
        row["host_config"] = json.loads(docker("inspect", "-f", "{{json .HostConfig}}", container))
        assert row["service"]["somaxconn"] >= backlog
        assert row["host_config"]["MemorySwap"] == gib * 1024**3
        assert row["host_config"]["NanoCpus"] == cpus * 10**9
        assert row["host_config"]["Memory"] == gib * 1024**3
        assert row["host_config"]["NetworkMode"] == "none"
        row["host_config"] = {key: row["host_config"][key] for key in
                              ("NanoCpus", "Memory", "MemorySwap", "NetworkMode")}

        def snapshot():
            result = json.loads(docker("exec", container, "python", "-B", "/gate/backlog-metrics.py"))
            verify_limits(result, cpus, gib)
            return result

        row["cgroup_limits"] = snapshot()

        def client(count, repeat):
            return json.loads(docker(
                "run", "--rm", "--network", f"container:{container}", "--entrypoint", "python",
                "-v", f"{HERE}:/gate:ro", "-v", f"{scratch}:/gate-run:ro", IMAGE,
                "-B", "/gate/backlog-client.py", str(count), str(repeat),
            ))

        row["warmup"] = client(0, 0)
        assert all(result["status"] == 200 for result in row["warmup"])
        seed = random.Random(328)
        waves = [(count, repeat) for repeat in range(1, 4) for count in WAVES]
        seed.shuffle(waves)
        for count, repeat in waves:
            before = snapshot()
            start = monotonic()
            result = client(count, repeat)
            result["elapsed_ms_including_client_container"] = round((monotonic() - start) * 1000, 3)
            after = snapshot()
            result["cgroup_cpu_usage_usec"] = after["cpu"]["usage_usec"] - before["cpu"]["usage_usec"]
            result["cgroup_throttled_usec"] = after["cpu"]["throttled_usec"] - before["cpu"]["throttled_usec"]
            result["cgroup_nr_throttled"] = after["cpu"]["nr_throttled"] - before["cpu"]["nr_throttled"]
            result["cgroup_nr_periods"] = after["cpu"]["nr_periods"] - before["cpu"]["nr_periods"]
            result["tcp_delta"] = {key: after["tcp"][key] - before["tcp"][key] for key in before["tcp"]}
            result["cgroup_memory_peak_bytes_cumulative"] = after["memory_peak"]
            result["server_rss_high_water_bytes_cumulative"] = after["VmHWM"]
            result["oom_kills_delta"] = after["memory_events"]["oom_kill"] - before["memory_events"]["oom_kill"]
            result["oom_events_delta"] = after["memory_events"]["oom"] - before["memory_events"]["oom"]
            row["waves"].append(result)
            print(json.dumps({k: v for k, v in result.items() if k != "requests"}), flush=True)

        row["test_execution"] = "PASS"
    except Exception:
        row.update(test_execution="FAIL", error=traceback.format_exc())
    finally:
        cleanups = row["cleanup"] = {}
        if container:
            try:
                raw = docker("logs", container)
                (EVIDENCE / f"{quota}-{backlog}-server.log").write_text(raw, encoding="utf-8")
                row["server_timings"] = [json.loads(line) for line in raw.splitlines()
                                         if line.startswith('{"backlog_request":')]
                cleanups["server_log"] = "PASS"
            except Exception:
                cleanups["server_log"] = traceback.format_exc()
            try:
                docker("rm", "-f", container)
                cleanups["container"] = "PASS"
            except Exception:
                cleanups["container"] = traceback.format_exc()
        try:
            # The fixture image owns its private bind-mounted data. Use the
            # same image UID to remove only contents of this dedicated mount.
            assert state.parent.resolve() == Path(os.environ["RUNNER_TEMP"]).resolve()
            assert state.name.startswith("pqm-backlog-") and not state.is_symlink()
            docker("run", "--rm", "--network", "none", "--entrypoint", "python",
                   "-v", f"{scratch}:/gate-run", IMAGE, "-B", "-c",
                   "from pathlib import Path; import shutil; "
                   "root=Path('/gate-run'); "
                   "[(shutil.rmtree(p) if p.is_dir() and not p.is_symlink() else p.unlink()) "
                   "for p in root.iterdir()]")
            state.rmdir()
            cleanups["scratch"] = "PASS"
        except Exception:
            cleanups["scratch"] = traceback.format_exc()


def stats(values):
    data = sorted(x for x in values if x is not None)
    return ({f"p{p}": round(data[ceil(len(data) * p / 100) - 1], 3) for p in (50, 95, 99)}
            | {"max": round(data[-1], 3)}) if data else None


def summarize(row):
    expected = Counter((n, repeat) for n in WAVES for repeat in range(1, 4))
    waves = row["waves"]
    requests = [request for wave in waves for request in wave["requests"]]
    valid = [request for request in requests if
             request["status"] == 200 and request["total_ms"] <= 1500 and
             request["bytes"] == request["content_length"] > 0]
    complete = (Counter((wave["clients"], wave["repeat"]) for wave in waves) == expected and
                all(len(wave["requests"]) == wave["clients"] for wave in waves) and
                len({request["request_id"] for request in requests}) == len(requests) == 522)
    no_oom = all(wave["oom_events_delta"] == wave["oom_kills_delta"] == 0 for wave in waves)
    server = {request["backlog_request"]: request for request in row.get("server_timings", [])}
    endpoints = {}
    for endpoint in sorted({request["endpoint"] for request in requests}):
        entries = [request for request in requests if request["endpoint"] == endpoint]
        completed = [server[request["request_id"]] for request in entries if request["request_id"] in server]
        endpoints[endpoint] = {
            "status": dict(Counter(str(request["status"]) for request in entries)),
            "error_phases": dict(Counter(request["phase"] for request in entries if "phase" in request)),
            "matched_server": len(completed),
            "client_ms": {name: stats(request.get(name) for request in entries)
                          for name in ("connect_ms", "headers_ms", "total_ms", "elapsed_before_error_ms")},
            "server_ms": {name: stats(request.get(name) for request in completed)
                          for name in ("headers_handler_ms", "completion_handler_ms")},
        }
    return {"result": "PASS" if row.get("test_execution") == "PASS" and complete and no_oom and
            len(valid) == 522 else "FAIL", "requests": len(requests), "valid": len(valid),
            "complete": complete, "no_oom": no_oom, "endpoints": endpoints,
            "cleanup": row.get("cleanup", {})}


def main():
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    outcomes = []
    identity = {
        "candidate": (EVIDENCE.parent / "tested-sha.txt").read_text().strip(),
        "tree": (EVIDENCE.parent / "tested-tree.txt").read_text().strip(),
        "image": docker("image", "inspect", "-f", "{{.Id}}", IMAGE).strip(),
        "workload_sha256": sha256((HERE / "backlog-client.py").read_bytes()).hexdigest(),
    }
    configs = [("sandbox", 64)]
    for quota, backlog in configs:
        row = {"quota": quota, "PQM_TCP_BACKLOG": backlog, "waves": []}
        outcomes.append(row)
        try:
            experiment(quota, backlog, row)
        except Exception:
            row.update(test_execution="FAIL", error=traceback.format_exc())
        finally:
            (EVIDENCE / "measurements.json").write_text(
                json.dumps({"identity": identity, "outcomes": outcomes}, indent=2) + "\n", encoding="utf-8"
            )
    summary = {f"{row['quota']}/{row['PQM_TCP_BACKLOG']}": summarize(row) for row in outcomes}
    (EVIDENCE / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    [result] = summary.values()
    [row] = outcomes
    if row.get("error"):
        print(row["error"], flush=True)
    for name, status in result["cleanup"].items():
        if status != "PASS":
            print(f"CLEANUP_FAIL {name}: {status}", flush=True)
    print(f"BACKLOG_LINUX_QUOTAS={result['result']} {result['valid']}/522 at 64", flush=True)
    assert result["result"] == "PASS"
    assert result["cleanup"] == {"server_log": "PASS", "container": "PASS", "scratch": "PASS"}


if __name__ == "__main__":
    main()
