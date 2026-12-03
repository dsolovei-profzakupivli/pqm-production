"""External read-only historical test observer; no product/test source replacement."""
import argparse, ast, hashlib, importlib.metadata, json, os, platform, sqlite3, sys, threading, time, unittest, zipfile
from pathlib import Path

BASE='d9ca23f494ad2d911ff0bba429f827a8998f77ff'
TREE='2b3e330de1ae6f2136111ad619a6101217fef889'
TARGET='validation.test_v313_exports.ExportHTTP.test_authenticated_read_can_invalidate_cache_without_business_change'
TRIO=['validation.test_v3132_memory.StreamTests.test_business_sql_monitoring_and_storage_limits_unchanged', TARGET, 'validation.test_v3132_blockers.WalRevision.test_changes_during_build_are_not_published_as_current']
REPLACED={'server.py','supplier_classification.py','edr_monitoring_projection.py'}

def sha(raw): return hashlib.sha256(raw).hexdigest()
def dump(path,obj): path.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf8')

def stage(root, dest):
    manifest=json.loads((root/'validation/v31_4/baseline-files.json').read_text())
    assert (manifest['commit'],manifest['tree'])==(BASE,TREE)
    archive=root/'validation/v31_4/baseline.zip'
    assert sha(archive.read_bytes())=='bc622324eddbf37903ebdaeadb472a9e4900b8d722dc22cf67e10fc151741b5b'
    evidence={}
    with zipfile.ZipFile(archive) as z:
        for name,rec in manifest['files'].items():
            src=root/name; dst=dest/name
            if not src.is_file(): continue
            dst.parent.mkdir(parents=True,exist_ok=True)
            raw=z.read(name) if name in REPLACED else src.read_bytes()
            normalized=raw.replace(b'\r\n',b'\n') if rec['normalization']=='utf8-lf' else raw
            assert sha(normalized)==rec['sha256'],name
            if name in REPLACED: dst.write_bytes(raw)
            else: os.link(src,dst); assert os.path.samefile(src,dst)
            evidence[name]=sha(dst.read_bytes())
    return evidence

class Observer:
    def __init__(self,out,stage):
        self.file=(out/'events.jsonl').open('w',encoding='utf8',buffering=1)
        self.lock=threading.RLock(); self.local=threading.local(); self.stage=str(stage)
        self.dbpath=None; self.seq=0; self.target_lines={}; self.failures=[]
        path=stage/'validation/test_v313_exports.py'
        tree=ast.parse(path.read_text())
        node=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name==TARGET.rsplit('.',1)[-1])
        self.target_lines={i:path.read_text().splitlines()[i-1].strip() for i in range(node.lineno,node.end_lineno+1)}
    def physical(self):
        if not self.dbpath: return None
        ans={}
        for suffix in ('','-wal','-shm'):
            p=str(self.dbpath)+suffix
            try:
                s=os.stat(p); ans[suffix or 'db']={k:getattr(s,k) for k in ('st_mtime_ns','st_ctime_ns','st_size','st_dev','st_ino','st_uid','st_gid','st_mode')}
            except FileNotFoundError: ans[suffix or 'db']=None
        return ans
    def emit(self,kind,**fields):
        with self.lock:
            self.seq+=1
            self.file.write(json.dumps(dict(seq=self.seq,t_ns=time.monotonic_ns(),thread=threading.get_ident(),kind=kind,physical=self.physical(),**fields),ensure_ascii=False,default=str)+'\n')
    def audit(self,event,args):
        if event=='sqlite3.connect': self.emit('connect.begin',database=str(args[0]))
        elif event=='sqlite3.connect/handle':
            # CPython 3.12 emits this before Connection.__init__ is complete.
            self.emit('connect.handle',connection=id(args[0]))
    def snapshot(self,con,label):
        before=self.physical(); transaction=con.in_transaction
        self.local.snapshot=True
        try:
            tables=[r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
            hashes={}; auth=[]
            for table in tables:
                quoted='"'+table.replace('"','""')+'"'
                cols=[r[1] for r in con.execute('PRAGMA table_info('+quoted+')')]
                rows=[dict(zip(cols,tuple(r))) for r in con.execute('SELECT * FROM '+quoted)]
                if table=='auth_users':
                    auth=[{'username':r.get('username'),'last_seen_at':r.get('last_seen_at')} for r in rows]
                    rows=[{k:v for k,v in r.items() if k!='last_seen_at'} for r in rows]
                canon=sorted(json.dumps(r,sort_keys=True,ensure_ascii=False,default=str) for r in rows)
                hashes[table]={'rows':len(rows),'sha256':sha('\n'.join(canon).encode())}
            pragmas={k:con.execute('PRAGMA '+k).fetchone()[0] for k in ('journal_mode','wal_autocheckpoint','foreign_keys')}
            after=self.physical()
            nonintrusive=before==after and transaction==con.in_transaction
            self.emit('snapshot',label=label,hashes=hashes,auth=auth,pragmas=pragmas,physical_before=before,nonintrusive=nonintrusive)
            if not nonintrusive:self.failures.append(label)
        finally:self.local.snapshot=False
    def trace(self,frame,event,arg):
        filename=frame.f_code.co_filename; name=frame.f_code.co_name
        if not filename.startswith(self.stage):return None
        watched=name in ('_edr_monitoring_rows','_edr_monitoring_revision') or (name=='build' and filename.endswith('edr_monitoring_projection.py'))
        target=name==TARGET.rsplit('.',1)[-1]
        if not (watched or target):return None
        server=sys.modules.get('server')
        if server is not None:self.dbpath=server.DB_PATH
        if watched:
            cache=getattr(server,'EDR_MONITORING_CACHE',{})
            fields={'function':name,'event':event,'line':frame.f_lineno,'cache_fingerprint':cache.get('fingerprint'),'cache_rows':len(cache.get('rows',[])),'local_fingerprint':frame.f_locals.get('fingerprint')}
            if name=='_edr_monitoring_revision' and event=='return':fields['revision_return']=arg
            self.emit('runtime',**fields)
            if (name=='build' and event in ('call','return')) or (name=='_edr_monitoring_rows' and event=='line' and ('EDR_MONITORING_CACHE.update' in __import__('linecache').getline(filename,frame.f_lineno) or 'if _edr_monitoring_revision()' in __import__('linecache').getline(filename,frame.f_lineno))):
                ancestor=frame.f_back
                while ancestor and ancestor.f_code.co_name!=TARGET.rsplit('.',1)[-1]:ancestor=ancestor.f_back
                if ancestor:self.snapshot(ancestor.f_locals['self'].con,name+' '+event+' '+str(frame.f_lineno))
        if target and event=='line':
            label=self.target_lines.get(frame.f_lineno,'')
            self.emit('test.line',line=frame.f_lineno,source=label)
            con=frame.f_locals['self'].con
            # Existing open fixture connection only: no observer-created connection or checkpoint.
            if label.startswith(('server.list_edr_monitoring','before=','after=','self.assertNotEqual','with patch.object','server.AUTH_SESSIONS')):
                self.snapshot(con,'line '+str(frame.f_lineno)+' '+label)
        return self.trace
    def profile(self,frame,event,arg):
        if event not in ('c_call','c_return','c_exception'):return
        name=getattr(arg,'__name__','')
        con=getattr(arg,'__self__',None)
        if isinstance(con,sqlite3.Connection) and name in ('execute','executemany','executescript','commit','rollback','close','__exit__'):
            if event=='c_call' and name in ('execute','executemany','executescript'):
                ident=id(con)
                def sql(text,ident=ident):
                    self.emit('sql',connection=ident,observer_read=bool(getattr(self.local,'snapshot',False)),sql=text)
                con.set_trace_callback(sql)
            try:transaction=con.in_transaction
            except sqlite3.ProgrammingError:transaction='closed'
            self.emit('sqlite.call',event=event,method=name,connection=id(con),in_transaction=transaction)

def main():
    p=argparse.ArgumentParser();p.add_argument('--case',choices=['single','trio'],required=True);p.add_argument('--trace',action='store_true');p.add_argument('--output',required=True);p.add_argument('--uid',type=int,choices=[0,10001],required=True);a=p.parse_args()
    out=Path(a.output);out.mkdir(parents=True,exist_ok=True)
    gate=os.environ.get('PQM_DIAG_GO')
    if gate:
        deadline=time.monotonic()+60
        while not Path(gate).exists():
            if time.monotonic()>deadline:raise TimeoutError('host observer gate')
            time.sleep(.05)
    root=Path('/app');work=root/'.history-diagnostic'/out.name;work.mkdir(parents=True,exist_ok=False)
    staged=work/'stage';staged.mkdir();expected=stage(root,staged)
    data=Path(os.environ.get('PQM_DIAG_DATA_ROOT',str(work/'data')));data.mkdir(exist_ok=True);os.environ['PQM_V311_TEMP']=str(data)
    # Root performs only staging and grants ownership of fresh empty output/data/log
    # directories. Source hardlinks remain root-owned/read-only to the test user.
    # No chown/chmod is performed during test discovery or test execution.
    assert os.getuid()==0 and os.getgid()==0
    bootstrap={'uid':os.getuid(),'gid':os.getgid(),'stage_uid':staged.stat().st_uid}
    assert not any(data.iterdir()), 'Drop privileges before any fixture DB exists'
    log_dir=staged/'logs';log_dir.mkdir(mode=0o755,exist_ok=False)
    os.chown(out,a.uid,a.uid);os.chown(data,a.uid,a.uid);os.chown(log_dir,a.uid,a.uid)
    os.setgroups([]);os.setgid(a.uid);os.setuid(a.uid)
    assert os.getresuid()==(a.uid,a.uid,a.uid) and os.getresgid()==(a.uid,a.uid,a.uid)
    assert os.getgroups()==[]
    for directory in (out,data,log_dir):
        assert directory.stat().st_mode & 0o777 == 0o755
    os.chdir(staged);sys.path.insert(0,str(staged))
    dump(out/'identity.json',{'baseline_commit':BASE,'baseline_tree':TREE,'staged_files':expected,'same_device':root.stat().st_dev==staged.stat().st_dev,'python':sys.version,'sqlite':sqlite3.sqlite_version,'platform':platform.platform(),'uid':os.getuid(),'gid':os.getgid(),'resuid':os.getresuid(),'resgid':os.getresgid(),'groups':os.getgroups(),'process_status':Path('/proc/self/status').read_text(),'bootstrap':bootstrap,'permissions':{str(x):{'uid':x.stat().st_uid,'gid':x.stat().st_gid,'mode':oct(x.stat().st_mode & 0o777)} for x in [root,staged,data,out,log_dir,staged/'server.py',staged/'validation/test_v313_exports.py']},'pip':{d.metadata['Name']:d.version for d in importlib.metadata.distributions()},'mountinfo':Path('/proc/self/mountinfo').read_text(),'os_release':Path('/etc/os-release').read_text()})
    obs=Observer(out,staged) if a.trace else None
    if obs:
        sys.addaudithook(obs.audit);sys.settrace(obs.trace);threading.settrace(obs.trace);sys.setprofile(obs.profile);threading.setprofile(obs.profile)
    suite=unittest.defaultTestLoader.loadTestsFromNames([TARGET] if a.case=='single' else TRIO)
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    if obs:
        sys.settrace(None);threading.settrace(None);sys.setprofile(None);threading.setprofile(None)
    changed=[name for name,h in expected.items() if sha((staged/name).read_bytes())!=h]
    expected_control_failure=(a.uid==0 and len(result.failures)==1 and TARGET.rsplit('.',1)[-1] in str(result.failures[0][0]) and 'AssertionError: 2 != 1' in result.failures[0][1])
    expectation_met=not result.errors and not result.skipped and (expected_control_failure if a.uid==0 else result.wasSuccessful())
    dump(out/'result.json',{'uid':os.getuid(),'gid':os.getgid(),'expectation_met':expectation_met,'case':a.case,'traced':a.trace,'testsRun':result.testsRun,'failures':[{'test':str(t),'traceback':s} for t,s in result.failures],'errors':[{'test':str(t),'traceback':s} for t,s in result.errors],'skipped':result.skipped,'source_changes':changed,'observer_nonintrusive_failures':obs.failures if obs else [],'successful':result.wasSuccessful()})
    assert not changed
    # A diagnostic reproduction FAIL is evidence, not a workflow infrastructure failure.
    return 0 if expectation_met and not (obs and obs.failures) else 2
if __name__=='__main__':raise SystemExit(main())
