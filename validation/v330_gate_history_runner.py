"""Exact immutable histories, explicit cases and actual child results, gitless."""
from pathlib import Path
import argparse
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'validation'))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('script')
    parser.add_argument('output')
    args, rest = parser.parse_known_args()
    output = Path(args.output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    catalog = json.loads((ROOT / 'validation/v330_gate_history_ids.json').read_bytes())
    required = catalog[args.script]
    (output / 'required.json').write_text(json.dumps(required['ids']), encoding='utf-8')
    from validation.v330_gate_closure import install, load
    from validation.v330_gate_history_closure import transport, hydrate_messages
    install()
    index, _ = load()
    native = subprocess.run
    record = output / 'child-results.json'

    def launch(command, *positional, **kwargs):
        if isinstance(command, list) and any(str(x).replace('\\', '/').endswith('/run_v329_messages_history_v2.py') for x in command):
            i = next(i for i, value in enumerate(command) if str(value).replace('\\', '/').endswith('/run_v329_messages_history_v2.py'))
            command = [sys.executable, '-B', str(Path(__file__).resolve()), args.script, str(output), *command[i + 1:]]
        elif isinstance(command, list) and '-m' in command and 'unittest' in command:
            i = command.index('unittest')
            command = [sys.executable, '-B', str(ROOT / 'validation/v330_gate_history_child.py'), str(output / 'required.json'), str(record), *command[i + 1:]]
        return native(command, *positional, **kwargs)

    subprocess.run = launch
    report = {'status': 'ERROR', 'script': args.script}
    try:
        with tempfile.TemporaryDirectory(prefix='pqm-v330-history-transport-') as temporary:
            if args.script != 'run_v329_messages_history_v2.py':
                key = (next(key for key, spec in index['snapshots'].items() if spec.get('script') == args.script)
                       if args.script != 'run_google_writer_update_append_v2_v26_history.py' else 'update-append-v26')
                archive = Path(temporary) / 'snapshot.zip'
                digest = transport(key, archive)
                envkey = ('PQM_UPDATE_APPEND_V2_V26_FULL_ARCHIVE' if key == 'update-append-v26'
                          else f'PQM_INTEGRATED_V{key}_SNAPSHOT_ARCHIVE')
                os.environ[envkey] = str(archive)
                os.environ[envkey + '_SHA256'] = digest
            path = ROOT / 'validation' / args.script
            spec = importlib.util.spec_from_file_location('_v330_history_original', path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            if args.script == 'run_v329_messages_history_v2.py':
                module.hydrate = lambda target, source=ROOT: hydrate_messages(target, source)
            sys.argv = [str(path), *rest]
            code = module.main()
            assert record.is_file(), 'Historical child produced no actual unittest report'
            data = json.loads(record.read_bytes())
            assert data['expectedIds'] == required['ids'] and data['testsRun'] == required['expectedCount'] and data['complete']
            assert code == 0 and data['status'] == 'PASS' and all(row['status'] == 'PASS' for row in data['outcomes']), data
            report = {'status': 'PASS', 'script': args.script, 'testsRun': data['testsRun'],
                      'ids': required['ids'], 'actualChildReport': str(record), 'transportTemporaryRemoved': True}
    except Exception:
        report.update(traceback=traceback.format_exc())
    finally:
        subprocess.run = native
        (output / 'result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({key: report[key] for key in ('status', 'script')}), flush=True)
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
