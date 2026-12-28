import json, os, time, hashlib
from pathlib import Path

def browser(T, k, mapping, output):
    nonce = os.getenv('REG07_EXTERNAL_BROWSER_NONCE')
    assert nonce, 'REG07_EXTERNAL_BROWSER_NONCE_REQUIRED'
    if nonce:
        request = {'pid': os.getpid(), 'nonce': nonce, 'url': T.url, 'code': k['code'], 'stamp': k['q']['date'], 'appSHA256': hashlib.sha256(Path(mapping['app.js']).read_bytes()).hexdigest()}
        with (output / 'BROWSER-REQUEST.json').open('x', encoding='utf8') as stream:
            json.dump(request, stream)
        deadline = time.monotonic() + 60
        receipt = output / 'BROWSER-EXTERNAL-RECEIPT.json'
        while not receipt.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert receipt.exists(), 'Required external browser receipt absent'
        result = json.loads(receipt.read_bytes())
        assert result['nonce'] == nonce and result['status'] == 'PASS', result
        return
