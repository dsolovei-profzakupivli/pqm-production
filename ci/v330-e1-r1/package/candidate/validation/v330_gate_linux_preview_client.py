"""Real first Preview; browser and backend have separate container memory limits."""
from pathlib import Path
import argparse
import json
import os
import sys
import threading
import time
import traceback
import urllib.request
from playwright.sync_api import sync_playwright
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from validation.v330_gate_memory import process_memory, descendant_rss

parser = argparse.ArgumentParser()
parser.add_argument('--url', required=True)
parser.add_argument('--output', required=True)
parser.add_argument('--rows', type=int, default=10000)
parser.add_argument('--backend-limit-bytes', type=int, required=True)
parser.add_argument('--backend-cpus', type=float, required=True)
args = parser.parse_args()
assert args.url.startswith('http://127.0.0.1:'), 'Only the owned shared loopback namespace is allowed'
output = Path(args.output).resolve()
output.mkdir(parents=True, exist_ok=True)
stop = threading.Event()
samples = []
browser_samples = []
errors = []


def sample():
    while not stop.wait(.025):
        try:
            with urllib.request.urlopen(args.url + '/__v330-fixture/memory', timeout=10) as response:
                data = json.load(response)
            assert data['fixtureOnly'] and data['rows'] == args.rows
            samples.append(data['memory'])
            browser_samples.append({'process': process_memory(), 'tree': descendant_rss(os.getpid())})
        except Exception as exc:
            errors.append(str(exc))


observer = threading.Thread(target=sample)
observer.start()
result = {'status': 'ERROR'}
try:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.environ['PQM_V330_CHROMIUM'], headless=True)
        context = browser.new_context(viewport={'width': 1536, 'height': 790}, device_scale_factor=1)
        context.route('**/*', lambda route: route.continue_() if route.request.url.startswith(args.url) else route.abort())
        login = context.request.post(args.url + '/api/login', data={'username': 'v330.admin', 'password': 'LocalV330FixtureOnly!'})
        assert login.status == 200
        name, value = login.headers['set-cookie'].split(';')[0].split('=', 1)
        context.add_cookies([{'name': name, 'value': value, 'url': args.url, 'httpOnly': True, 'sameSite': 'Strict'}])
        page = context.new_page()
        page_errors, sizes = [], []
        page.on('pageerror', lambda error: page_errors.append(str(error)))
        page.on('response', lambda response: sizes.append(response.headers.get('content-length')) if '/supplier-edr-sync-status?' in response.url else None)
        page.goto(args.url, wait_until='networkidle')
        page.wait_for_function("currentMe?.role==='admin'")
        cdp = context.new_cdp_session(page)
        cdp.send('Performance.enable')
        page.evaluate("showModule('edrMonitoring');loadEdrMonitoring();loadSupplierEdrStatus()")
        page.locator('#edrMonitoringSync').click()
        page.locator('#googleReaderSheet').select_option('ЮО')
        began = time.monotonic()
        page.locator('#googleReaderPreview').click()
        page.wait_for_function("document.querySelector('#googleReaderPhase').textContent.includes('Preview готовий')", timeout=180000)
        assert page.locator('.google-reader-item').count() == min(20, args.rows)
        assert not page_errors
        heap = {item['name']: item['value'] for item in cdp.send('Performance.getMetrics')['metrics'] if item['name'] in ('JSHeapUsedSize', 'JSHeapTotalSize')}
        page.locator('#googleReaderDialog').screenshot(path=str(output / 'first-preview.png'))
        assert samples and not errors, errors
        assert all(value.get('cgroup_memory.max') == str(args.backend_limit_bytes) for value in samples), 'Target backend memory limit was not verified'
        for value in samples:
            quota,period=value['cgroup_cpu.max'].split()
            assert quota!='max' and abs(int(quota)/int(period)-args.backend_cpus)<0.0001, 'Target backend CPU quota was not verified'
        result = {'status': 'PASS', 'rows': args.rows, 'secondsToVisible': time.monotonic() - began,
                  'firstStatusBytes': max(int(value) for value in sizes if value), 'browserHeap': heap,
                  'backendPeakRSS': max(value['rss'] for value in samples), 'backendSamples': samples,
                  'browserSummedRSS': max(value['tree'].get('summedRSS', 0) for value in browser_samples), 'browserMemorySamples': browser_samples, 'sharedPagesMayBeCountedMoreThanOnce': True, 'separateBackendCgroup': True, 'backendTargetMemoryBytes': args.backend_limit_bytes, 'backendTargetCPUs': args.backend_cpus, 'targetCgroupVerified': True, 'pageErrors': page_errors, 'metricErrors': errors}
        context.close()
        browser.close()
except Exception:
    result.update(traceback=traceback.format_exc(), metricErrors=errors)
finally:
    stop.set()
    observer.join(15)
    (output / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps({key: result[key] for key in ('status',)}))
raise SystemExit(0 if result['status'] == 'PASS' else 1)
