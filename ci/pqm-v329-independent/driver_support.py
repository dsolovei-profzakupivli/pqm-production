"""CI transport/lifecycle only. Does not define measurements or acceptance limits."""
import json
import math
import os
from pathlib import Path
import selectors
import subprocess
import time
from urllib.parse import urlsplit


def bind_mount(source, target, readonly=False):
    source = Path(source).resolve(strict=True)
    if not source.is_dir():
        raise ValueError('Bind source must be an existing directory: ' + str(source))
    # Docker --mount uses CSV; reject ambiguous spellings rather than misparse.
    if any(c in str(source) for c in ',\n\r"'):
        raise ValueError('Unsupported character in Docker bind source: ' + str(source))
    return 'type=bind,src=' + str(source) + ',dst=' + target + (',readonly' if readonly else '')


def read_control(process, timeout=60):
    """Read one complete bounded JSON line, including split/coalesced pipe writes.

    TextIOWrapper.readline can block past select's deadline on partial lines,
    and its read-ahead can hide a second reply from the selector.
    """
    pending = getattr(process, '_pqm_control_pending', b'')
    deadline = time.monotonic() + timeout
    sel = selectors.DefaultSelector()
    sel.register(process.stdout, selectors.EVENT_READ)
    try:
        while b'\n' not in pending:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not sel.select(remaining):
                raise TimeoutError('Backend control timeout; partialBytes=' + str(len(pending)))
            chunk = os.read(process.stdout.fileno(), 65536)
            if not chunk:
                raise RuntimeError('Backend exited before control reply; dockerExit=' + str(process.poll()))
            pending += chunk
            if len(pending) > 1024 * 1024:
                raise RuntimeError('Backend control reply exceeds transport bound')
        line, process._pqm_control_pending = pending.split(b'\n', 1)
        value = json.loads(line)
        if not isinstance(value, dict):
            raise RuntimeError('Backend control reply must be a JSON object')
        return value
    finally:
        sel.close()


def validate_setup(value):
    origin = value.get('origin', '')
    try:
        url = urlsplit(origin)
        valid = (url.scheme == 'http' and url.hostname == '127.0.0.1'
                 and url.port and not url.username and not url.password
                 and not url.path and not url.query and not url.fragment)
    except (ValueError, TypeError):
        valid = False
    if not valid or not isinstance(value.get('password'), str) or not value['password']:
        raise RuntimeError('Invalid backend startup control reply')
    return value


def validate_cpu(value):
    cpu = value.get('cpu')
    if isinstance(cpu, bool) or not isinstance(cpu, (int, float)) or not math.isfinite(cpu) or cpu < 0:
        raise RuntimeError('Missing/invalid native backend CPU sample')
    return cpu


def finish_profile(process, name, log, out, row, primary=None):
    """Always attempt bounded cleanup; retain the original exception and traceback."""
    failures = []
    rc = None
    def problem(stage, ex):
        failures.append(stage + ': ' + repr(ex))
    if process is not None:
        try:
            process.stdin.close()
        except Exception as ex:
            problem('stdin.close', ex)
        try:
            rc = process.wait(timeout=45)
        except Exception as ex:
            problem('wait', ex)
            try:
                stop = subprocess.run(['docker', 'stop', '--time', '10', name], capture_output=True, text=True, timeout=20)
                row['dockerStop'] = dict(exit=stop.returncode, stderr=stop.stderr[-4000:])
                rc = process.wait(timeout=20)
            except Exception as ex:
                problem('docker.stop/wait', ex)
    # Docker may outlive its client. Reconcile the exact task-owned name only.
    if process is not None:
        try:
            listing = subprocess.run(['docker','container','ls','-a','--filter','name=^/'+name+'$','--format','{{.Names}}'], capture_output=True, text=True, timeout=20)
            if listing.returncode:
                raise RuntimeError('Docker cleanup inventory failed: ' + listing.stderr[-4000:])
            names = listing.stdout.splitlines()
            if names:
                if names != [name]:
                    raise RuntimeError('Unexpected cleanup inventory')
                removal = subprocess.run(['docker','rm','-f',name],capture_output=True,text=True,timeout=20)
                if removal.returncode:
                    raise RuntimeError('Docker forced removal failed: '+removal.stderr[-4000:])
                failures.append('Forced container removal was required')
                # Confirm removal, including asynchronous --rm cleanup.
                verify = subprocess.run(listing.args, capture_output=True, text=True, timeout=20)
                if verify.returncode or verify.stdout.strip():
                    raise RuntimeError('Container absence unconfirmed after removal')
            row['containerAbsent'] = True
        except Exception as ex:
            problem('container.cleanup', ex)
        if rc is None:
            try:
                process.kill()
                rc = process.wait(timeout=10)
            except Exception as ex:
                problem('client.kill/wait', ex)
        for stream in (process.stdout, process.stdin):
            try:
                stream.close()
            except Exception as ex:
                problem('pipe.close', ex)
    try:
        log.close()
        row['backendLogTail'] = (out/'backend.log').read_text(errors='replace')[-8000:]
    except Exception as ex:
        problem('backend.log', ex)
    row['fixtureExit'] = rc
    row['teardown'] = None
    try:
        row['teardown'] = json.loads((out/'fixture-teardown.json').read_bytes())
    except Exception as ex:
        problem('fixture.teardown', ex)
    if rc != 0 or not isinstance(row['teardown'], dict) or row['teardown'].get('status') != 'PASS' or row['teardown'].get('temporaryDirectoryRemoved') is not True:
        failures.append('Fixture cleanup failed; dockerExit=' + str(rc))
    row['cleanupErrors'] = failures
    row['cleanupStatus'] = 'FAIL' if failures else 'PASS'
    if failures:
        row['status'] = 'ERROR'
    if primary is not None:
        row['status'] = 'ERROR'
        row['primaryError'] = repr(primary)
        if hasattr(primary, 'add_note'):
            primary.add_note('Resource diagnostics: ' + str(out/'sample.json') + '; dockerExit=' + str(rc))
            if row.get('backendLogTail'):
                primary.add_note('Backend/Docker stderr: ' + row['backendLogTail'])
            if failures:
                primary.add_note('Secondary cleanup failures: ' + '; '.join(failures))
    try:
        (out/'sample.json').write_text(json.dumps(row, indent=2), encoding='utf-8')
    except Exception as ex:
        if primary is None:
            raise
        primary.add_note('Unable to persist cleanup diagnostics: ' + repr(ex))
    if primary is None and failures:
        raise RuntimeError('; '.join(failures))


def validate_native_pair(before, after):
    """Availability/schema checks on disposable preflight samples, no scoring."""
    def finite(value, label, positive=False):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0 or (positive and value == 0):
            raise RuntimeError('Invalid native ' + label)
    identities = []
    for sample in (before, after):
        finite(sample['monotonic'], 'monotonic clock')
        validate_cpu({'cpu': sample['pythonCPU']})
        for field in ('usedSize', 'totalSize'):
            finite(sample['heap'][field], 'heap ' + field, positive=True)
        for field in ('documents','nodes','jsEventListeners'):
            if isinstance(sample['dom'][field], bool) or not isinstance(sample['dom'][field], int) or sample['dom'][field] < 0:
                raise RuntimeError('Invalid native DOM sample')
        if not sample['chromeProcesses']['processInfo'] or not sample['browserMemory'] or not sample['backend']['cgroup']:
            raise RuntimeError('Missing native process/cgroup metrics')
        processes = {}
        for process in sample['chromeProcesses']['processInfo']:
            pid = process['id']
            if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0 or pid in processes:
                raise RuntimeError('Invalid/duplicate native Chromium PID')
            validate_cpu({'cpu': process.get('cpuTime')})
            processes[pid] = process['cpuTime']
        if {str(pid) for pid in processes} != set(sample['browserMemory']):
            raise RuntimeError('Chromium PID/native memory membership mismatch')
        identities.append(processes)
        performance = {}
        for metric in sample['metrics']['metrics']:
            name = metric['name']
            if not isinstance(name, str) or name in performance:
                raise RuntimeError('Invalid/duplicate native Performance metric name')
            finite(metric['value'], 'Performance metric ' + name)
            performance[name] = metric['value']
        if 'TaskDuration' not in performance:
            raise RuntimeError('Native browser Performance TaskDuration unavailable')
        for value in [sample['backend'], *sample['browserMemory'].values()]:
            if 'VmRSS' not in value['status'] or 'Pss' not in value['smaps']:
                raise RuntimeError('Missing native RSS/PSS metrics')
            for raw in [value['status']['VmRSS'], value['smaps']['Pss']]:
                fields = raw.split()
                if len(fields) != 2 or fields[1] != 'kB' or int(fields[0]) < 0:
                    raise RuntimeError('Invalid native RSS/PSS units/value')
        cgroup = sample['backend']['cgroup']
        for key in ['memory.current','memory.peak','memory.max','memory.swap.max','pids.current','pids.max']:
            if int(cgroup[key]) < 0:
                raise RuntimeError('Invalid native cgroup counter: ' + key)
        for key in ['memory.events','cpu.stat','pids.events']:
            fields = [line.split() for line in cgroup[key].splitlines()]
            counters = dict(fields)
            required = {'memory.events': {'oom', 'oom_kill'}, 'cpu.stat': {'usage_usec'}, 'pids.events': {'max'}}[key]
            if len(counters) != len(fields) or not required <= set(counters) or any(int(x) < 0 for x in counters.values()):
                raise RuntimeError('Missing/invalid cgroup metrics: ' + key)
    if set(identities[0]) != set(identities[1]):
        raise RuntimeError('Chromium PID churn in native preflight pair')
    if any(identities[1][pid] < value for pid, value in identities[0].items()):
        raise RuntimeError('Native Chromium CPU counter went backwards')
    if after['monotonic'] <= before['monotonic'] or after['pythonCPU'] < before['pythonCPU']:
        raise RuntimeError('Native sample clock/CPU went backwards')
