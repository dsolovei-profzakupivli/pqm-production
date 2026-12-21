"""Owned first-Preview fixture for a separately memory-limited backend container."""
from pathlib import Path
import argparse
import json
import signal
import sys
import threading

ROOT = Path('/candidate')
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'validation'))
from validation.v330_gate_env import clean
from r2_job_context import require_context
require_context() # install() already cleaned/configured the owned fixture; do not clear it again.
assert 'v330_fixture' in sys.modules, 'OWNED_PREVIEW_FIXTURE_NOT_INSTALLED'
import v330_fixture as fixture
from validation.v330_gate_memory import process_memory

parser = argparse.ArgumentParser()
parser.add_argument('--rows', type=int, default=10000)
parser.add_argument('--port', type=int, default=8787)
parser.add_argument('--stdin-stop', action='store_true')
args = parser.parse_args()
fixture.install_transport()
with fixture.server.db() as con:
    for i in range(args.rows):
        fixture.seed(con, f'{66000000 + i:08}', commit=False)
fixture.GOOGLE_ROWS['ЮО'] = [fixture.cells(f'{66000000 + i:08}', M='м' * 1024, N='Назва ' + 'н' * 512,
    O='Назва ' + 'о' * 256, I='2026-12-16T12:00:00+02:00') for i in range(args.rows)]


class FixtureHandler(fixture.server.Handler):
    def do_GET(self):
        if self.path == '/__v330-fixture/memory':
            return self.send_json({'fixtureOnly': True, 'rows': args.rows, 'memory': process_memory()})
        return super().do_GET()


service = fixture.server.ThreadingHTTPServer(('127.0.0.1', args.port), FixtureHandler)
thread = threading.Thread(target=service.serve_forever)
thread.start()
stop = threading.Event()
signal.signal(signal.SIGTERM, lambda *unused: stop.set())
signal.signal(signal.SIGINT, lambda *unused: stop.set())
print(json.dumps({'url': f'http://127.0.0.1:{service.server_port}', 'fixtureOnly': True, 'rows': args.rows}), flush=True)
try:
    if args.stdin_stop:
        input()
    else:
        stop.wait()
finally:
    service.shutdown()
    service.server_close()
    thread.join(10)
    fixture.cleanup()
