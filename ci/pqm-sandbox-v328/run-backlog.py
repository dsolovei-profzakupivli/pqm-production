"""Run the same finite workload under two exact server-container quotas."""
from hashlib import sha256
import json
from math import ceil
import os
from pathlib import Path
import random
import subprocess
import tempfile
from time import monotonic, sleep

HERE = Path(__file__).resolve().parent
EVIDENCE = Path(os.environ["PQM_EVIDENCE"]) / "backlog"
IMAGE = os.environ["PQM_IMAGE"]
WAVES = (6, 24, 48, 96)
QUOTAS = {"sandbox": (1, 2)}


def docker(*args, check=True, timeout=60):
    result = subprocess.run(["docker", *args], check=check, capture_output=True, timeout=timeout)
    if result.returncode and not check:
        print(result.stderr.decode(errors="replace"), flush=True)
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
    with tempfile.TemporaryDirectory(prefix="pqm-backlog-", dir=os.environ["RUNNER_TEMP"]) as scratch:
        state = Path(scratch)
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
        try:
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
                result["cgroup_memory_peak_bytes_cumulative"] = after["memory_peak"]
                result["server_rss_high_water_bytes_cumulative"] = after["VmHWM"]
                result["oom_kills_delta"] = after["memory_events"]["oom_kill"] - before["memory_events"]["oom_kill"]
                result["oom_events_delta"] = after["memory_events"]["oom"] - before["memory_events"]["oom"]
                row["waves"].append(result)
                print(json.dumps({k: v for k, v in result.items() if k != "requests"}), flush=True)
                assert result["oom_kills_delta"] == result["oom_events_delta"] == 0, result
        finally:
            try:
                (EVIDENCE / f"{quota}-{backlog}-server.log").write_text(
                    docker("logs", container, check=False), encoding="utf-8"
                )
            finally:
                docker("rm", "-f", container)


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
            row["test_execution"] = "PASS"
        except Exception as error:
            row.update(test_execution="FAIL", error=repr(error))
            print(f"BACKLOG_MODE_FAIL={quota}/{backlog} {error!r}", flush=True)
        finally:
            (EVIDENCE / "measurements.json").write_text(
                json.dumps({"identity": identity, "outcomes": outcomes}, indent=2) + "\n", encoding="utf-8"
            )
    assert all(item["test_execution"] == "PASS" and len(item["waves"]) == 12 for item in outcomes)
    summary = {}
    for row in outcomes:
        by_load = {}
        for num_clients in WAVES:
            waves = [w for w in row["waves"] if w["clients"] == num_clients]
            attempts = [item for wave in waves for item in wave["requests"]]
            ok = [item for item in attempts if item["status"] == 200]

            def percentiles(metric):
                sequence = sorted(x[metric] for x in ok)
                return {f"p{p}": round(sequence[ceil(len(sequence) * p / 100) - 1], 3)
                        if sequence else None for p in (50, 95, 99)} | {"max": round(max(sequence), 3) if sequence else None}

            by_load[num_clients] = {
                "requests": len(attempts), "http_200": len(ok),
                "success_percent": round(100 * len(ok) / len(attempts), 2),
                "latency_ms": {metric: percentiles(metric) for metric in ("connect_ms", "headers_ms", "total_ms")},
                "server_cpu_usec_total": sum(w["cgroup_cpu_usage_usec"] for w in waves),
                "server_throttled_usec_total": sum(w["cgroup_throttled_usec"] for w in waves),
                "server_memory_peak_bytes": max(w["cgroup_memory_peak_bytes_cumulative"] for w in waves),
                "server_rss_hwm_bytes": max(w["server_rss_high_water_bytes_cumulative"] for w in waves),
            }
        summary[f"{row['quota']}/{row['PQM_TCP_BACKLOG'] or 'default'}"] = by_load
    (EVIDENCE / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    rows = [item for wave in outcomes[0]["waves"] for item in wave["requests"]]
    assert len(rows) == 522
    good = [row for row in rows if row["status"] == 200 and row["total_ms"] <= 1500 and row["bytes"] > 0]
    assert len(good) == 522, f"BACKLOG_LINUX_QUOTAS=FAIL {len(good)}/522"
    print("BACKLOG_LINUX_QUOTAS=PASS 522/522 at 64", flush=True)


if __name__ == "__main__":
    main()
