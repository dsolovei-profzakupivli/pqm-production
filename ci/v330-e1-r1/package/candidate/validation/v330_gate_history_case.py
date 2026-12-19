"""Run original pinned assertions in an exact historical source view."""
from pathlib import Path
import argparse,hashlib,importlib,os,shutil,sys,tempfile,unittest,json
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from validation.v330_gate_core import run
from validation.v330_gate_closure import load,read,install

def main():
    from validation.v330_gate_env import clean
    clean()
    p=argparse.ArgumentParser();p.add_argument('view',choices=['experience','functionality','writer']);p.add_argument('target');p.add_argument('output');a=p.parse_args()
    install();index,_=load();spec=index['views'][a.view]
    objects={e['oid']:e['path'] for e in index['logicalInputs']}
    # Views exist only for this process and are cleaned after outcome persistence.
    with tempfile.TemporaryDirectory(prefix='pqm-v330-gate-history-') as tmp:
        view=Path(tmp)
        for name,e in spec['files'].items():
            raw=read(e['oid']) if e['oid'] in index['objects'] else (ROOT/objects[e['oid']]).read_bytes()
            assert hashlib.sha256(raw).hexdigest()==e['sha256']
            path=view/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
            if e['mode']=='100755' and os.name!='nt':path.chmod(0o755)
        manifest=(ROOT/spec['manifest']).read_bytes();assert hashlib.sha256(manifest).hexdigest()==spec['manifestSha256']
        target=view/spec['manifest'];target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(manifest)
        os.environ.update(PQM_DATA_DIR=str(view/'data'),PQM_DB_PATH=str(view/'data/synthetic.sqlite3'))
        # Tests are immutable old files; only their declared source root is historical.
        sys.path.insert(0,str(view));sys.path.insert(1,str(ROOT/'validation/local_release_20260911'))
        os.environ['PQM_RELEASE_SOURCE_ROOT']=str(view)
        module=importlib.import_module(a.target.rsplit('.',2)[0]);module.ROOT=view
        suite=unittest.defaultTestLoader.loadTestsFromName(a.target)
        result=run(suite,[a.target],a.output)
        return 0 if result.wasSuccessful() and not result.skipped else 1
if __name__=='__main__':raise SystemExit(main())
