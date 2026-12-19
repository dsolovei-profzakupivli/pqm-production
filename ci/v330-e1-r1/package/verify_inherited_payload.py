"""Read-only payload/seal verification; integrity PASS never means release GO."""
from pathlib import Path
import argparse,hashlib,json,sys,zipfile
from package_identity import oid,sha,tree
ROOT=Path(__file__).resolve().parent

def load(path):return json.loads(Path(path).read_bytes())
def payload():
    index=load(ROOT/'CANDIDATE-TREE.json');assert tree(index['entries'])==index['calculatedTree']
    physical={p.relative_to(ROOT/'candidate').as_posix():p for p in (ROOT/'candidate').rglob('*')if p.is_file()}
    assert set(physical)=={e['path']for e in index['entries']if e['materialized']}
    for e in index['entries']:
        if e['materialized']:
            raw=physical[e['path']].read_bytes();assert oid('blob',raw)==e['oid']and sha(raw)==e['sha256'],e['path']
    original=load(ROOT/'candidate/validation/v330_gate_input_pins.json');entries={e['path']:e for e in index['entries']}
    for name,e in original['files'].items():assert entries[name]['oid']==e['oid']and entries[name]['mode']==e['mode']
    assert len(original['files'])==1379
    closure=load(ROOT/'closure/INDEX.json');contract=load(ROOT/'candidate/validation/v330_gate_contract.json')
    assert sha((ROOT/'closure/INDEX.json').read_bytes())==contract['closureIndexSha256']
    assert sha((ROOT/'closure'/closure['bundle']).read_bytes())==closure['bundleSha256']
    assert sha((ROOT/'closure'/closure['historyBundle']['file']).read_bytes())==closure['historyBundle']['sha256']
    logical={e['oid']:e['path']for e in closure['logicalInputs']if e.get('materialized')}
    assert not set(closure['objects']).intersection(closure['historyObjects'])
    cache={}
    with zipfile.ZipFile(ROOT/'closure'/closure['bundle'])as base,zipfile.ZipFile(ROOT/'closure'/closure['historyBundle']['file'])as extra:
        assert set(base.namelist())=={'blobs/'+x for x in closure['objects']}and len(base.namelist())==len(closure['objects'])
        assert set(extra.namelist())=={'blobs/'+x for x in closure['historyObjects']}and len(extra.namelist())==len(closure['historyObjects'])
        def read(key):
            if key in cache:return cache[key]
            if key in closure['objects']:raw=base.read('blobs/'+key);e=closure['objects'][key]
            elif key in closure['historyObjects']:raw=extra.read('blobs/'+key);e=closure['historyObjects'][key]
            else:raw=physical[logical[key]].read_bytes();e=original['files'][logical[key]]
            assert oid('blob',raw)==key and len(raw)==e['bytes']and sha(raw)==e['sha256'],key
            cache[key]=raw;return raw
        for key in set(closure['objects'])|set(closure['historyObjects']):read(key)
        for name,e in original['files'].items():assert sha(read(e['oid']))==e['sha256']
        sys.path.insert(0,str(ROOT/'candidate'))
        from validation.sandbox_integrity_routes import digest
        for name,spec in closure['views'].items():
            assert not spec['errors']
            for file,e in spec['files'].items():
                raw=read(e['oid']);assert sha(raw)==e['sha256']and digest(raw,file)==e['pinSha256']
        for spec in closure['snapshots'].values():
            for name,e in spec['files'].items():
                assert not Path(name).is_absolute()and '..'not in Path(name).parts
                raw=read(e['oid']);assert sha(raw)==e['sha256']and len(raw)==e['bytes']
    changed=load(ROOT/'CHANGED-FILES.json');assert not changed['modified']and not changed['deleted']
    assert load(ROOT/'evidence/patch-roundtrip.json')['status']=='PASS'
    return {'tree':index['calculatedTree'],'logicalFiles':index['logicalFiles'],'materializedFiles':index['materializedFiles'],'addedFiles':len(index['addedFiles']),'oldInputsUnchanged':1379,'closureUniqueObjects':len(closure['objects'])+len(closure['historyObjects']),'historicalSnapshots':len(closure['snapshots']),'gitReads':0,'externalWrites':0}

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--payload-only',action='store_true');a=parser.parse_args()
    result=payload()
    if not a.payload_only:
        seal=(ROOT/'SEAL.sha256').read_text(encoding='ascii').split();assert seal[1]=='MANIFEST.json'and sha((ROOT/'MANIFEST.json').read_bytes())==seal[0]
        manifest=load(ROOT/'MANIFEST.json');assert manifest['calculatedTree']==result['tree']and manifest['releaseDecision']=='NO-GO'
        for e in manifest['packageFiles']:
            p=(ROOT/e['path']).resolve();assert p.is_relative_to(ROOT)and p.is_file();assert p.stat().st_size==e['bytes']and sha(p.read_bytes())==e['sha256'],e['path']
        result.update(manifestSha256=seal[0],packageFiles=len(manifest['packageFiles']),releaseDecision=manifest['releaseDecision'])
    print(json.dumps({'status':'PASS','scope':'Integrity and closure completeness only',**result}),flush=True)
if __name__=='__main__':main()
