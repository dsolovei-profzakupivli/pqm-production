"""Shared immutable OIDs; snapshot transports exist only during their own test."""
import base64
import hashlib
import io
import json
import os
import zipfile
from pathlib import Path
from validation.v330_gate_closure import load, read

ROOT = Path(__file__).resolve().parents[1]
_extra = None


def read_any(key):
    global _extra
    index, _ = load()
    if key in index['objects']:
        return read(key)
    if key in index.get('historyObjects', {}):
        if _extra is None:
            folder = Path(os.environ.get('PQM_V330_CLOSURE') or ROOT.parent / 'closure')
            data = (folder / index['historyBundle']['file']).read_bytes()
            assert hashlib.sha256(data).hexdigest() == index['historyBundle']['sha256']
            _extra = zipfile.ZipFile(io.BytesIO(data))
            assert set(_extra.namelist()) == {'blobs/' + x for x in index['historyObjects']}
        raw = _extra.read('blobs/' + key)
        entry = index['historyObjects'][key]
        assert len(raw) == entry['bytes'] and hashlib.sha256(raw).hexdigest() == entry['sha256']
    else:
        entry = next(e for e in index['logicalInputs'] if e['oid'] == key)
        raw = (ROOT / entry['path']).read_bytes()
    assert hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest() == key
    return raw


def transport(version, target):
    index, _ = load()
    spec = index['snapshots'][str(version)]
    with zipfile.ZipFile(target, 'w', compression=zipfile.ZIP_STORED) as archive:
        for name, entry in spec['files'].items():
            assert not Path(name).is_absolute() and '..' not in Path(name).parts
            raw = read_any(entry['oid'])
            assert len(raw) == entry['bytes'] and hashlib.sha256(raw).hexdigest() == entry['sha256']
            info = zipfile.ZipInfo(name)
            info.external_attr = int(entry['mode'], 8) << 16
            archive.writestr(info, raw)
    return hashlib.sha256(Path(target).read_bytes()).hexdigest()


def hydrate_messages(target, source):
    target, source = Path(target).resolve(), Path(source).resolve()
    assert target != source and target.name.startswith('pqm-integrated-messages-v1-')
    raw = (source / 'validation/fixtures/v329_messages_execution_closure_v2.json').read_bytes()
    assert hashlib.sha256(raw).hexdigest() == 'c11377f4779e2a5d693a9a2407ee25998220416e01d549f865f50e62bbab27ac'
    data = json.loads(raw)
    assert data['referenceCommit'] == '86ea864399869e77a4b1f841098e01e04c5a5e74'
    assert data['referenceTree'] == 'fe9e2000919923a6442f75da422a5217a17325c8'
    assert len(data['entries']) == 113
    from validation.v329_historical_closure_v1 import install
    install(source)
    from validation.v32_historical_blobs import HistoricalBlobs
    historical = HistoricalBlobs()
    for name, entry in data['entries'].items():
        ref = entry.get('reference', {})
        path = (target / name).resolve()
        path.relative_to(target)
        if 'file' in ref:
            content = read_any(entry['oid'])
        elif ref.get('historicalReader'):
            content = historical.read(source, name, entry['oid'])
        elif 'archive' in ref:
            file = source / ref['archive']
            assert hashlib.sha256(file.read_bytes()).hexdigest() == ref['archiveSHA256']
            with zipfile.ZipFile(file) as archive:
                content = archive.read(ref['member'])
        else:
            content = base64.b64decode(entry['base64'], validate=True)
        assert len(content) == entry['size'] and hashlib.sha256(content).hexdigest() == entry['sha256']
        assert hashlib.sha1(b'blob ' + str(len(content)).encode() + b'\0' + content).hexdigest() == entry['oid'], name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    assert not (source / 'protocol_pdf.py').exists()
    print('V33 HISTORICAL CLOSURE: 113 exact original inputs, private runtime', flush=True)
