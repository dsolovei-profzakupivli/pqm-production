from pathlib import Path
from contextlib import closing
import hashlib,importlib.util,json,os,shutil,sqlite3,sys,traceback,uuid
R=Path(__file__).resolve().parent;O=Path(os.environ['ACCEPT_OUTPUT']);W=O/'own-work';W.mkdir();K=Path('/candidate/formed_protocols.py');spec=importlib.util.spec_from_file_location('independent_guard',K);F=importlib.util.module_from_spec(spec);spec.loader.exec_module(F);outcomes=[];db=W/'private.sqlite3';sql=[]
def save(n,d):(O/n).write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def record(id,ok,d):outcomes.append({'id':'INDEPENDENT.R5.FS.'+id,'outcome':'PASS' if ok else 'FAIL','details':d});save('PARTIAL.json',outcomes);assert ok,id
with closing(sqlite3.connect(db)) as c,c:c.execute('CREATE TABLE formed_protocols(id TEXT PRIMARY KEY, document_path TEXT, document_sha256 TEXT)')
def fresh(label):
 root=W/label;owner=F.GenerationFiles(db,root,W/(label+'-task'));ident=uuid.uuid4().hex;p=owner.reserve('formed',ident,Path('_formed')/ident/'control.docx');fd,temp=owner.tempfile(p);os.write(fd,('OWN '+label).encode());os.close(fd);owner.publish(temp,p);owner.capture(p);return owner,p
def fail(owner):primary=RuntimeError('INDEPENDENT_PRIMARY_FS');owner.failed(primary);return primary.__notes__
try:
 sentinel=W/'foreign-sentinel';sentinel.write_bytes(b'INDEPENDENT FOREIGN FILE');digest=sha(sentinel);owner=F.GenerationFiles(db,W/'reject',W/'reject-task')
 for label,path in [('traversal',Path('../foreign-sentinel')),('absolute',sentinel.absolute())]:
  try:owner.reserve('formed',uuid.uuid4().hex,path)
  except F.GenerationFileGuard:pass
  else:raise AssertionError('REJECT_REQUIRED '+label)
  record(label,sha(sentinel)==digest,{'sentinelSHA256':digest})
 owner,p=fresh('occupied');before=sha(p)
 try:owner.reserve('formed',owner.entries[0]['id'],p.relative_to(owner.roots['formed']))
 except FileExistsError:pass
 else:raise AssertionError('O_EXCL_NOT_ENFORCED')
 record('occupied',sha(p)==before,{'hashUnchanged':True})
 owner,p=fresh('foreign-destination');owner.entries[0]['path']=sentinel;notes=fail(owner);record('foreign-destination',sha(sentinel)==digest and any('UNRESOLVED_OR_CLEANUP_FAILED' in n for n in notes),{'notes':notes})
 for what in ('root','parent'):
  owner,p=fresh(what+'-replacement');source=owner.roots['formed'] if what=='root' else p.parent;dest=source.with_name(source.name+'-saved');assert source.resolve().is_relative_to(W.resolve()) and dest.absolute().is_relative_to(W.resolve());old=p.read_bytes();relative=p.relative_to(source);source.rename(dest);p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b'OWN FOREIGN REPLACED DIRECTORY');notes=fail(owner);record(what+'-replacement',p.read_bytes()==b'OWN FOREIGN REPLACED DIRECTORY' and (dest/relative).read_bytes()==old,{'notes':notes})
 owner,p=fresh('foreign-reference')
 with closing(sqlite3.connect(db)) as c,c:c.execute('INSERT INTO formed_protocols VALUES(?,?,?)',('OTHER-'+uuid.uuid4().hex,str(p),sha(p)))
 notes=fail(owner);record('foreign-committed-reference',p.exists() and any('KEEP_OTHER_COMMITTED_REFERENCE' in n for n in notes),{'notes':notes})
 owner,p=fresh('unknown-checksum')
 with closing(sqlite3.connect(db)) as c,c:c.execute('INSERT INTO formed_protocols VALUES(?,?,?)',(owner.entries[0]['id'],str(p),'WRONG_CHECKSUM_FIXTURE'))
 notes=fail(owner);record('unknown-checksum',p.exists() and any('KEEP_BINDING_UNKNOWN' in n for n in notes),{'notes':notes})
 owner,p=fresh('post-seal-replacement');q=W/'foreign-payload';q.write_bytes(b'OWN FOREIGN AFTER SEAL');oldid=(p.stat().st_dev,p.stat().st_ino);newid=(q.stat().st_dev,q.stat().st_ino);assert oldid!=newid;os.replace(q,p);notes=fail(owner);record('post-seal-identity',p.read_bytes()==b'OWN FOREIGN AFTER SEAL' and bool(owner.entries[0]['invalid']),{'oldIdentity':oldid,'newIdentity':newid,'notes':notes})
 owner,p=fresh('ro-reconciliation');native=sqlite3.connect;connections=[]
 def traced(database,*a,**kw):
  c=native(database,*a,**kw)
  if isinstance(database,str) and database.startswith('file:'):
   connections.append({'uri':database,'uriFlag':kw.get('uri'),'timeout':kw.get('timeout')});c.set_trace_callback(sql.append)
  return c
 sqlite3.connect=traced
 try:notes=fail(owner)
 finally:sqlite3.connect=native
 record('actual-readonly-registration',not p.exists() and connections and all('mode=ro' in x['uri'] and x['uriFlag'] is True for x in connections) and 'PRAGMA query_only=ON' in sql and not any(x.lstrip().upper().startswith(('INSERT','UPDATE','DELETE','CREATE','DROP','ALTER')) for x in sql),{'connections':connections,'actualSQL':sql,'notes':notes})
 owner,p=fresh('db-replacement');moved=W/'old-private.sqlite3';assert db.resolve().is_relative_to(W.resolve()) and moved.absolute().is_relative_to(W.resolve());db.rename(moved)
 with closing(sqlite3.connect(db)) as c,c:c.execute('CREATE TABLE formed_protocols(id TEXT PRIMARY KEY,document_path TEXT,document_sha256 TEXT)')
 notes=fail(owner);record('database-identity',p.exists() and any('database identity changed' in n for n in notes),{'notes':notes})
 save('RESULT.json',{'status':'PASS_INDEPENDENT_NATIVE_FS_GUARDS','outcomes':outcomes,'actualPlatform':sys.platform,'sourceSHA256':sha(K),'UID10001':os.getuid()==os.getgid()==10001,'Linux':'ACTUAL_NATIVE_CONTROL_ONLY','release':'NO_GO'})
except BaseException:save('FAILURE.json',{'traceback':traceback.format_exc(),'outcomes':outcomes});raise
finally:
 save('FILES-BEFORE-CLEANUP.json',[{'path':str(p.relative_to(W)),'bytes':p.stat().st_size,'sha256':sha(p)} for p in W.rglob('*') if p.is_file()]);assert W.resolve().is_relative_to(O.resolve()) and not any(p.is_symlink() or getattr(p,'is_junction',lambda:False)() for p in W.rglob('*'));shutil.rmtree(W);save('CLEANUP.json',{'onlyOwnWorkRemoved':not W.exists(),'primaryEvidencePreserved':True})
