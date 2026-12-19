"""Integrity only: no accepted Gate/current/history/browser/migration reruns."""
from pathlib import Path
import argparse,hashlib,json
from package_identity import sha
import verify_inherited_payload as inherited
R=Path(__file__).resolve().parent;P=R.parent/'pqm-v330-acceptance-fixes-local-20261218'
def load(p):return json.loads(Path(p).read_bytes())
def main():
    p=argparse.ArgumentParser();p.add_argument('--payload-only',action='store_true');a=p.parse_args()
    result=inherited.payload();index=load(R/'CANDIDATE-TREE.json');old=load(P/'CANDIDATE-TREE.json');entries={e['path']:e for e in index['entries']}
    assert old['calculatedTree']==index['predecessorTree']=='dbd52004d0baf16c074fb83b8783e78b43ce1e7f'and len(old['entries'])==1449
    for e in old['entries']:assert entries[e['path']]['oid']==e['oid']and entries[e['path']]['mode']==e['mode']
    if not a.payload_only:
        manifest=load(R/'MANIFEST.json');seal=(R/'SEAL.sha256').read_text().split()
        assert seal[1]=='MANIFEST.json'and sha((R/'MANIFEST.json').read_bytes())==seal[0]
        assert manifest['calculatedTree']==index['calculatedTree']and manifest['releaseDecision']=='NO-GO'
        physical={p.relative_to(R).as_posix()for p in R.rglob('*')if p.is_file()and not p.is_relative_to(R/'candidate')and p not in (R/'MANIFEST.json',R/'SEAL.sha256')}
        assert physical=={e['path']for e in manifest['packageFiles']},'UNSEALED_OR_MISSING_FILES'
        for e in manifest['packageFiles']:
            path=(R/e['path']).resolve();assert path.is_relative_to(R)and path.is_file()
            assert path.stat().st_size==e['bytes']and sha(path.read_bytes())==e['sha256'],e['path']
        for item in manifest['inputs']:
            folder=Path(item['path']);path=folder/item['manifest'];assert sha(path.read_bytes())==item['sha256']
            assert sha((folder/item['seal']).read_bytes())==item['sealSha256']and (folder/item['seal']).read_text().split()[0]==item['sha256']
            data=load(path);rows=data['packageFiles']if item['manifest']=='MANIFEST.json'else data['files']
            for e in rows:
                source=folder/e['path'];assert source.stat().st_size==e['bytes']and sha(source.read_bytes())==e['sha256'],str(source)
        result.update(manifestSha256=seal[0],packageFiles=len(manifest['packageFiles']))
    print(json.dumps({'status':'PASS',**result,'all1449PriorInputsUnchanged':True,'acceptedContoursExecuted':False,'productChanges':0,'releaseDecision':'NO-GO'}))
if __name__=='__main__':main()
