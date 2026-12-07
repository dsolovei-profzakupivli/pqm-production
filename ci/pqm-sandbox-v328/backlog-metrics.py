"""Read the server container's cgroup and process counters at a wave boundary."""
import json
from pathlib import Path

root = Path("/sys/fs/cgroup")


def values(path):
    return {key: int(value) for key, value in
            (line.split() for line in (root / path).read_text().splitlines())}


def integer(path):
    return int((root / path).read_text())


status = Path("/proc/1/status").read_text().splitlines()
rss = {key.partition(":")[0]: int(key.split()[1]) * 1024 for key in status
       if key.startswith(("VmRSS:", "VmHWM:"))}
print(json.dumps({
    "cpu_max": (root / "cpu.max").read_text().strip(),
    "cpu": values("cpu.stat"), "memory_max": integer("memory.max"),
    "memory_swap_max": integer("memory.swap.max"), "memory_current": integer("memory.current"), "memory_peak": integer("memory.peak"),
    "memory_events": values("memory.events"), **rss,
}))
