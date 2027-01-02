"""EDR-only supplement; existing Fixture/channel, pinned image and budgets."""
from pathlib import Path,PurePosixPath
import ast,base64,csv,datetime,hashlib,re,http.cookiejar,importlib.abc,importlib.util,io,json,os,statistics,sys,threading,time,traceback,urllib.request,urllib.error
H=Path(__file__).resolve().parent
load=lambda p:json.loads(Path(p).read_bytes())
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
GROUPS=('edr-units','edr-data02','edr-wal','edr-cache')
DATA_IDS=['global-profile-state','classification-status-activity','DK-filter-KPI','filtered-GET8','filtered-GET10-names','selected10-snapshot','writer-rollback','unrelated-service-write','error-release']
WAL_IDS=['stable-present','stable-absent','disappear','appear','replace']

def product_module():
 import r2_runtime as R
 from v334_reg08_common import module
 return module('edr_permanent',R.C/'validation/local_release_20260911/test_edr_performance_contract.py')

def install_baseline():
 spec=load(H/'performance/baseline-identity.json');by={r['path'][:-3]:r for r in spec['files']}
 class Loader(importlib.abc.MetaPathFinder,importlib.abc.Loader):
  def find_spec(self,name,path=None,target=None):return importlib.util.spec_from_loader(name,self)if name in by else None
  def create_module(self,spec):return None
  def exec_module(self,module):
   row=by[module.__name__];raw=(H/'performance'/row['file']).read_bytes();assert len(raw)==row['bytes']and hashlib.sha256(raw).hexdigest()==row['sha256']
   module.__file__='/candidate/'+row['path'];exec(compile(raw,module.__file__,'exec'),module.__dict__);module.__edr_baseline_SHA256__=row['sha256']
 assert not any(k in sys.modules for k in by),'BASELINE_BEFORE_IMPORT'
 sys.meta_path.insert(0,Loader())

def controls(f,mode,group,out):
 import unittest
 if group=='edr-legacy':
  from v334_edr_legacy import run
  return run(f,mode,out)
 m=product_module()
 if group=='edr-units':
  stream=io.StringIO();r=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(m));(out/'UNIT.log').write_text(stream.getvalue());assert r.wasSuccessful()and r.testsRun==13
  return {'unitMethods':13,'status':'PASS'}
 return getattr(m,{'edr-data02':'run_http_snapshot_controls','edr-wal':'run_wal_http_controls','edr-cache':'run_cache_reader_controls'}[group])(f,mode,out)

def verify_controls(root,group,mode):
 root=Path(root)
 if group=='edr-legacy':
  d=load(root/'LEGACY38.json');assert mode==d['mode']=='production'and d['status']=='PASS'and sorted(r['id']for r in d['methods'])==load(H/'performance/inventory.json')['legacyMethodIDs'] and all(r['status']=='PASS'for r in d['methods'])and d['historicalFiles']==1127 and d['integrityProviderFiles']==1129 and d['integrityOriginalPins']==101 and d['historicalBytesUnchanged']and d['originalTestsAndAssertionsUnchanged'];return 38
 if group=='edr-units':
  text=(root/'UNIT.log').read_text();assert 'Ran 13 tests'in text and '\nOK\n'in text
  found=['.'.join(line.split(' (',1)[1].split(')',1)[0].split('.')[-2:])for line in text.splitlines()if line.startswith('test_')and line.endswith(' ... ok')]
  assert sorted(found)==sorted(load(H/'performance/inventory.json')['unitMethods']);return 13
 if group=='edr-wal':
  d=load(root/'WAL-HTTP.json');assert d['mode']==mode and [r['id']for r in d['checks']]==WAL_IDS
  for r in d['checks']:
   assert r['status']=='PASS'and r['actualHTTP'][0]==r['stableNextHTTP']==200 and r['actualHTTP'][1]['total']==4
   if r['id']in('disappear','appear','replace'):assert r['revisions'][0]is None and r['unknownNotPublished']is True
   if r['id']in('disappear','replace'):assert any(x['event']=='SQLite-last-close'and x['walExists']is False for x in r['observations'])
   if r['id']in('appear','replace'):assert any(x['event']=='SQLite-open-created-WAL'for x in r['observations'])
  return 5
 if group=='edr-cache':
  d=load(root/'CACHE-READERS.json');assert d['mode']==mode and d['status']=='PASS'and d['actualSQLAndHTTP']is True
  a,b=d['records'];assert a['id']=='four-readers-one-global-build'and a['readers']==4 and a['builds']==1
  assert b['id']=='waiter-current-fingerprint-no-extra-build'and b['preparedBuilds']==b['buildsAfterWaiter']==1;return 2
 d=load(root/'SNAPSHOT-HTTP.json');assert d['mode']==mode and d['actualHTTP']is True and [r['id']for r in d['cases']]==DATA_IDS
 for r in d['cases']:
  assert r['status']=='PASS'and r['coherentBeforeOrAfter']is True
  def body(v):
   raw=base64.b64decode(v,validate=True)
   try:j=json.loads(raw);j.pop('elapsed_ms',None);return j
   except(ValueError,TypeError):return raw
  if r['id']=='error-release':assert r['HTTP']==400 and r['barrier']['fault']is True
  else:assert r['HTTP']==200 and body(r['actual'])in(body(r['before']),body(r['after']))
  assert all(c['closed']is True and type(c['transactionBeforeClose'])is bool for c in r['connections'])
  if r['id']=='selected10-snapshot':assert r['globalProjectionCalls']==0
  if r['action']=='commit'and r['id']!='selected10-snapshot':assert r['cache']['current']is False
 return 9

def cells(n):
 exports=[{'kind':'export','selected':k,'columns':c,'temperature':t}for k,c,t in([(1,8,'cold'),(100,8,'cold'),(100,10,'warm')]if n!=16000 else[(k,c,t)for k in(1,100)for c in(8,10)for t in('cold','warm')])]
 result=exports+[{'kind':'list','temperature':t}for t in('cold','warm')]
 if n==16000:result += [{'kind':'export','selected':100,'columns':8,'temperature':'cold'},{'kind':'export','selected':100,'columns':10,'temperature':'warm'},{'kind':'list','temperature':'cold'},{'kind':'list','temperature':'warm'}]*2
 return result

def canonical_sql(sql,t0):
 # One known canonical dynamic literal, bound to the actual owned fixture T0.
 # No generic SQL normalization, stripping, parser or unknown-shape exception.
 matches=list(re.finditer(r"ADMISSION_LEGACY\(q\.raw_json,af\.protocol_generated_at,'([^']+)'\)=1",sql))
 if 'ADMISSION_LEGACY('in sql:
  assert len(matches)==1 and type(t0)is str and matches[0].group(1)==t0,'SQL_ACTUAL_ACTIVATION_T0'
  parsed=datetime.datetime.fromisoformat(t0);assert parsed.tzinfo is not None and parsed.utcoffset()==datetime.timedelta(0)
  m=matches[0];return sql[:m.start(1)]+'@OWNED_SNAPSHOT_T0@'+sql[m.end(1):]
 assert not matches
 return sql

def verify_sql(row):
 spec=row['spec'];requested={f'{i+1:08d}'for i in range(spec['selected'])};allowed={hashlib.sha256(r['canonicalSQL'].encode()).hexdigest():r for r in load(H/'performance/selected-sql-contract.json')['statements']}
 global_calls=row['phases'].get('_edr_monitoring_rows',{}).get('calls',0);scoped_calls=row['phases']['_edr_monitoring_scoped_rows']['calls']
 assert type(global_calls)is type(scoped_calls)is int and global_calls==0 and scoped_calls==1
 assert row['queries']
 required=set(load(H/'performance/selected-sql-contract.json')['mandatorySelectedShapes'][str(spec['selected'])]);assert required<={hashlib.sha256(canonical_sql(q['sql'],row['activationT0']).encode()).hexdigest()for q in row['queries']},'INCOMPLETE_SELECTED_SQL_TRACE'
 for q in row['queries']:
  rule=allowed.get(hashlib.sha256(canonical_sql(q['sql'],row['activationT0']).encode()).hexdigest());assert rule is not None,'UNKNOWN_SELECTED_SQL'
  assert type(q['calls'])is int and q['calls']>0 and type(q['rows'])is int and q['rows']>=0
  assert len(q['parameterSets'])==q['calls']and all(type(v)is list for v in q['parameterSets'])
  if rule['classification']=='bound-requested-business-read':
   assert all(v and all(type(p)is str and p in requested for p in v)for v in q['parameterSets'])
   assert q['parameters']and all(type(p)is str and p in requested for p in q['parameters'])
   plan=row['plans'][hashlib.sha256(q['sql'].encode()).hexdigest()];assert plan['sql']==q['sql']and plan['plan'],'MISSING_ACTUAL_HEAVY_QUERY_PLAN'

def assess_samples(rows,elapsed):
 expected=[(m,n,s,c)for m in('production','sandbox')for n in(1000,8000,16000)for c in cells(n)for s in('old','new')]
 assert len(rows)==len(expected)
 for index,(m,n,s,c)in enumerate(expected):
  pair=rows[index-index%2:index-index%2+2];assert {r['source']for r in pair}=={'old','new'}and pair[0]['PID']!=pair[1]['PID']and pair[0]['body']==pair[1]['body']
  r=next(x for x in pair if x['source']==s);assert r['mode']==m and r['N']==n and r['spec']==c and type(r['PID'])is int and r['PID']>0
  raw=base64.b64decode(r['body'],validate=True);assert hashlib.sha256(raw).hexdigest()==r['sha256']and r['HTTP']==200 and type(r['elapsedMs'])in(int,float)and 0<=r['elapsedMs']<=30000
  if c['kind']=='list':
   value=json.loads(raw);assert value['total']==n and value['size']==100 and len(value['items'])==100 and sum(value['kpis'].values())==n
  else:
   table=list(csv.reader(io.StringIO(raw.decode('utf-8-sig'),newline='')))
   assert raw.startswith(b'\xef\xbb\xbf')and raw.endswith(b'\r\n')and len(table[0])==c['columns']and[row[0]for row in table[1:]]==[f'{i+1:08d}'for i in range(c['selected'])]
  if s=='new':
   assert r['elapsedMs']<=(3000 if c['kind']=='export'else 10000 if c['temperature']=='cold'else 2000),'LINUX_ABSOLUTE_TARGET'
   if c['kind']=='export':verify_sql(r)
 for mode in('production','sandbox'):
  assert type(elapsed[mode]['elapsedSeconds'])in(int,float)and 0<=elapsed[mode]['elapsedSeconds']<=900
  records=[r for r in rows if r['mode']==mode]
  for kind,col,temp in[('export',8,'cold'),('export',10,'warm'),('list',None,'cold'),('list',None,'warm')]:
   values={s:[r['elapsedMs']for r in records if r['source']==s and r['N']==16000 and r['spec']['kind']==kind and r['spec']['temperature']==temp and(kind=='list'or(r['spec']['selected']==100 and r['spec']['columns']==col))]for s in('old','new')};assert all(len(v)==3 for v in values.values())
   a,b=statistics.median(values['old']),statistics.median(values['new']);limit=a*.5 if kind=='export'and temp=='cold'else max(a*1.25,a+250)if kind=='export'else max(a*1.1,a+100);assert b<=limit,'LINUX_PAIRED_MEDIAN'
  for k,c,t in[(1,8,'cold'),(100,8,'cold'),(100,10,'warm')]:
   values={n:statistics.median(r['elapsedMs']for r in records if r['source']=='new'and r['N']==n and r['spec']=={'kind':'export','selected':k,'columns':c,'temperature':t})for n in(1000,16000)};assert values[16000]<=2*values[1000],'LINUX_FIXED_HISTORY_GROWTH'
 return {'status':'PASS_SAMPLE_CONTRACT','records':len(rows),'separateOldNewPIDs':True}

def benchmark(out):
 from v334_reg0814 import Fixture
 import r2_runtime as R
 out=Path(out);out.mkdir(parents=True,exist_ok=False);records=[];seeds=[]
 for mode in('production','sandbox'):
  start=time.monotonic();workers={}
  try:
   for label in('old','new'):workers[label]=Fixture(mode,'edr-perf-'+label,out/(mode+'-'+label))
   for n in(1000,8000,16000):
    for label in('old','new'):seeds.append({'mode':mode,'source':label,**workers[label].rpc('seed-'+str(n))})
    for i,cell in enumerate(cells(n)):
     pair={}
     for label in(('old','new')if i%2==0 else('new','old')):
      assert time.monotonic()-start<900,'PERFORMANCE_MODE_900S'
      row=workers[label].rpc(json.dumps(cell));assert row['PID']==workers[label].p.pid
      name='sample-'+str(len(records)).zfill(4)+'.json';R.save(out/name,row);assert (out/name).stat().st_size<=16*1024**2
      records.append({'path':name,'sha256':sha(out/name),'bytes':(out/name).stat().st_size});pair[label]=row
      R.save(out/'RAW-SAMPLES.json',{'records':records,'seeds':seeds})
     assert pair['old']['body']==pair['new']['body'],'PAIRED_HTTP_CONTENT'
  finally:
   primary=sys.exc_info()[1];beforeCleanup=time.monotonic();errors=[];closed=[]
   for label,worker in workers.items():
    try:worker.close();closed.append(label)
    except BaseException:errors.append({'source':label,'traceback':traceback.format_exc()})
   finished=time.monotonic();elapsed=finished-start
   packet={'elapsedSeconds':elapsed,'preCleanupSeconds':beforeCleanup-start,'cleanupSeconds':finished-beforeCleanup,'closedWorkers':closed,'cleanupErrors':errors,'status':'PASS'if primary is None and not errors and elapsed<=900 else'FAIL'}
   R.save(out/(mode+'-elapsed.json'),packet)
   if primary is None:assert packet['status']=='PASS','PERFORMANCE_MODE_900S_INCLUDING_CLEANUP'
 return verify_benchmark(out,load('/work/OWNER.json'),sha(H/'execution-manifest.json'),R.source())


class Bench:
 def __init__(self,S,mode,label,out):
  self.S,self.mode,self.label,self.out=S,mode,label,Path(out);self.real_db=S.db;self.count=0;self.active=False;self.queries={};self.plans={};self.phases={};self.revisions=[];self.locks=[];self.transactions=[];self.module=product_module();self.keeper=S.db();outer=self
  class Cursor:
   def __init__(self,c,row):self.c,self.row=c,row
   def read(self,fn,*args):
    t=time.perf_counter()
    try:v=fn(*args);self.row['rows']+=len(v)if isinstance(v,list)else int(v is not None);return v
    finally:self.row['fetchMs']+=(time.perf_counter()-t)*1000
   def fetchall(self):return self.read(self.c.fetchall)
   def fetchone(self):return self.read(self.c.fetchone)
   def __iter__(self):return self
   def __next__(self):return self.read(next,self.c)
   def __getattr__(self,k):return getattr(self.c,k)
  class Connection:
   def __init__(self,c):self.c=c
   def __getattr__(self,k):return getattr(self.c,k)
   def __enter__(self):self.c.__enter__();self.started=time.perf_counter();self.observed=outer.active;return self
   def __exit__(self,*a):
    active=self.c.in_transaction
    try:return self.c.__exit__(*a)
    finally:
     if self.observed:
      closed=False
      try:self.c.in_transaction
      except __import__('sqlite3').ProgrammingError:closed=True
      outer.transactions.append({'elapsedMs':(time.perf_counter()-self.started)*1000,'beforeCloseInTransaction':active,'closed':closed,'exception':a[0].__name__ if a[0]else None})
   def execute(self,q,args=()):
    if not outer.active:return self.c.execute(q,args)
    row=outer.queries.setdefault(q,{'sql':q,'parameters':list(args),'parameterSets':[],'calls':0,'rows':0,'executeMs':0.,'fetchMs':0.});row['calls']+=1;row['parameterSets'].append(list(args));t=time.perf_counter()
    try:c=self.c.execute(q,args)
    finally:row['executeMs']+=(time.perf_counter()-t)*1000
    return Cursor(c,row)
  def db():
   c=outer.real_db()
   if outer.active:c.set_progress_handler(lambda:int(time.monotonic()>outer.deadline),10000)
   return Connection(c)
  S.db=db
  self.real_lock=S.EDR_MONITORING_CACHE_LOCK
  class Lock:
   def __enter__(self):
    t=time.perf_counter();outer.real_lock.__enter__();self.entered=time.perf_counter();self.observed=outer.active;self.wait=(self.entered-t)*1000;return self
   def __exit__(self,*error):
    try:return outer.real_lock.__exit__(*error)
    finally:
     if self.observed:outer.locks.append({'waitMs':self.wait,'holdMs':(time.perf_counter()-self.entered)*1000})
  S.EDR_MONITORING_CACHE_LOCK=Lock()
  for name in('_edr_monitoring_rows','_edr_monitoring_scoped_rows','_edr_monitoring_revision'):
   if not hasattr(S,name):continue
   fn=getattr(S,name)
   def wrap(*a,_fn=fn,_name=name,**kw):
    t=time.perf_counter()
    try:
     value=_fn(*a,**kw)
     if outer.active and _name=='_edr_monitoring_revision':outer.revisions.append(value)
     return value
    finally:
     if outer.active:p=outer.phases.setdefault(_name,{'calls':0,'ms':0.});p['calls']+=1;p['ms']+=(time.perf_counter()-t)*1000
   setattr(S,name,wrap)
  self.http=S.ThreadingHTTPServer(('127.0.0.1',0),S.Handler);self.thread=threading.Thread(target=self.http.serve_forever,daemon=True);self.thread.start();self.url='http://127.0.0.1:'+str(self.http.server_port);jar=http.cookiejar.CookieJar();opener=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
  def call(path,payload=None):
   headers={'Content-Type':'application/json','Origin':self.url,'Referer':self.url+'/'}
   if list(jar):headers['Cookie']='; '.join(c.name+'='+c.value for c in jar)
   req=urllib.request.Request(self.url+path,data=None if payload is None else json.dumps(payload).encode(),headers=headers)
   try:r=opener.open(req,timeout=30)
   except urllib.error.HTTPError as error:r=error
   with r:return r.status,r.read()
  self.call=call;assert call('/api/login',{'username':'v330.admin','password':'LocalV330FixtureOnly!'})[0]==200
 def rpc(self,op):
  if op.startswith('seed-'):
   n=int(op[5:]);assert n in(1000,8000,16000)
   with self.real_db()as con:
    marker=self.module.seed_population(con,self.count,n,self.mode);self.activation_t0=marker['T0']
    history=[tuple(r)for r in con.execute("SELECT id,supplier_code,qualification_id,raw_json FROM submissions WHERE supplier_code BETWEEN '00000001'AND'00000100'ORDER BY id")]
   h=hashlib.sha256(json.dumps(history,ensure_ascii=False).encode()).hexdigest()
   if self.count:assert h==self.history,'FIXED_SELECTED_HISTORY_CHANGED'
   self.history=h;self.count=n;size=sum(p.stat().st_size for p in[self.S.DB_PATH,Path(str(self.S.DB_PATH)+'-wal')]if p.exists());assert size<=512*1024*1024
   self.seed={'N':n,'bytes':size,'historySHA256':h,'activationT0':self.activation_t0};return dict(self.seed)
  spec=json.loads(op);assert spec in cells(self.count)
  if spec['temperature']=='cold':self.S.EDR_MONITORING_CACHE.update(fingerprint=None,rows=[]);self.S.supplier_classification._CACHE.update(records={},batch=None)
  payload={'view':'edr_monitoring','supplier_codes':[f'{i+1:08d}'for i in range(spec.get('selected',0))],'columns':str(spec.get('columns',8)),'filters':{}}
  path='/api/edr-monitoring?size=100'if spec['kind']=='list'else'/api/supplier-edr-export';args=None if spec['kind']=='list'else payload
  priming=None
  if spec['temperature']=='warm':
   prime_start=time.perf_counter();prime_code,prime_body=self.call(path,args);priming={'HTTP':prime_code,'elapsedMs':(time.perf_counter()-prime_start)*1000,'bodySHA256':hashlib.sha256(prime_body).hexdigest()};assert prime_code==200 and priming['elapsedMs']<=30000
  self.queries={};self.phases={};self.revisions=[];self.locks=[];self.transactions=[];cache_before={'fingerprint':self.S.EDR_MONITORING_CACHE.get('fingerprint'),'rows':len(self.S.EDR_MONITORING_CACHE.get('rows',[]))};self.active=True;self.deadline=time.monotonic()+30;t=time.perf_counter()
  status=None;raw=b''
  try:status,raw=self.call(path,args);elapsed=(time.perf_counter()-t)*1000;assert status==200 and elapsed<=30000,(status,elapsed,raw[:300])
  except BaseException:
   (self.out/'PRIMARY-HTTP-FAILURE.json').write_text(json.dumps({'HTTP':status,'bodyBase64':base64.b64encode(raw).decode(),'elapsedMs':(time.perf_counter()-t)*1000,'spec':spec,'queries':list(self.queries.values()),'phases':self.phases,'traceback':traceback.format_exc()},ensure_ascii=False,indent=2)+'\n',encoding='utf-8');raise
  finally:self.active=False
  if spec['kind']=='list':
   value=json.loads(raw);value.pop('elapsed_ms',None);raw=json.dumps(value,ensure_ascii=False,sort_keys=True).encode();assert value['total']==self.count and len(value['items'])==100
  else:
   rows=list(csv.reader(io.StringIO(raw.decode('utf-8-sig'),newline='')));assert raw.startswith(b'\xef\xbb\xbf')and raw.endswith(b'\r\n')and len(rows[0])==spec['columns']and len(rows)==spec['selected']+1
  with self.real_db()as con:
   for q in self.queries.values():
    h=hashlib.sha256(q['sql'].encode()).hexdigest()
    if h not in self.plans and q['sql'].lstrip().upper().startswith(('SELECT','WITH')):self.plans[h]={'sql':q['sql'],'parameters':q['parameters'],'plan':[list(r)for r in con.execute('EXPLAIN QUERY PLAN '+q['sql'],q['parameters'])]}
   indexes=[dict(r)for r in con.execute("SELECT name,tbl_name,sql FROM sqlite_master WHERE type='index'ORDER BY name")]
  result={'source':self.label,'mode':self.mode,'N':self.count,'activationT0':self.activation_t0,'seed':dict(self.seed),'spec':spec,'priming':priming,'HTTP':status,'elapsedMs':elapsed,'body':base64.b64encode(raw).decode(),'sha256':hashlib.sha256(raw).hexdigest(),'queries':list(self.queries.values()),'phases':self.phases,'cacheBefore':cache_before,'cacheAfter':{'fingerprint':self.S.EDR_MONITORING_CACHE.get('fingerprint'),'rows':len(self.S.EDR_MONITORING_CACHE.get('rows',[]))},'revisionCaptures':self.revisions,'locks':self.locks,'transactions':self.transactions,'plans':self.plans,'indexes':indexes,'SQLite':__import__('sqlite3').sqlite_version,'PID':os.getpid()}
  if self.label=='new'and spec['kind']=='export':
   try:verify_sql(result)
   except BaseException:
    (self.out/'PRIMARY-PERFORMANCE-FAILURE.json').write_text(json.dumps({'raw':result,'traceback':traceback.format_exc()},ensure_ascii=False,indent=2)+'\n',encoding='utf-8');raise
  return result
 def close(self):self.http.shutdown();self.http.server_close();self.thread.join(3);self.keeper.close();self.S.db=self.real_db;self.S.EDR_MONITORING_CACHE_LOCK=self.real_lock;assert not self.thread.is_alive()


def browser_controls(browser,fixture,out):
 from v334_reg08_common import module
 import r2_runtime as R
 class Control:
  def arm(self,kind):assert fixture.rpc('edr-arm-'+kind)['armed']==kind
  def release(self):assert fixture.rpc('edr-release')['released']is True
  def wait_started(self,seconds):return fixture.rpc('edr-started')['started']
  def request_count(self):return fixture.rpc('edr-count')['count']
  def last_payload(self):return fixture.rpc('edr-payload')['payload']
  def bind_static(self,ctx):
   import urllib.parse
   ctx.route('**/*',lambda r:r.continue_()if urllib.parse.urlsplit(r.request.url).hostname in('127.0.0.1','localhost','::1')else r.abort())
 cases=module('edr_ui_controls',R.C/'validation/edr_export_performance_browser.py').run(browser,fixture.ready['url'],out,Control())['checks']
 R.save(out/'EDR-CSV-BYTES.json',{p.name:{'base64':base64.b64encode(p.read_bytes()).decode(),'sha256':sha(p)}for p in out.glob('*.csv')})
 return cases

def worker_binding(root,mode,group,owner,execution,source):
 from v334_reg08_common import transcript,verify_roles
 root=Path(root);ready=load(root/'READY.json');process=load(root/'PROCESS.json');roles=load(root/'ACTUAL-KERNEL-ROLES.json');None
 if group in('edr-perf-old','edr-perf-new'):
  from v334_reg08_common import verify_resource_flow_roles
  # Kernel/context evidence was observed at this exact container path.
  runtimeFolder='/evidence/gate/edr-performance/'+mode+'-'+group.rsplit('-',1)[1]
  verify_resource_flow_roles(roles['observer'],roles['fixture'],roles['observer']['pid'],roles['resourceContext'],owner,execution,mode,group,runtimeFolder)
 else:verify_roles(roles['observer'],roles['fixture'],roles['observer']['pid'])
 assert ready['mode']==process['mode']==mode and ready['group']==process['group']==group
 assert ready['source']==source and process['source']==owner['source']and process['exitCode']==0 and process['pid']==ready['PID']==roles['fixture']['pid']
 assert process['argv'][1:]==['-B','/execution/v334_reg08_fixture.py',mode,group]
 clean=load(root/'CLEANUP.json');assert clean['status']=='PASS'and clean['fixtureRemoved']and clean['threadStopped']and clean['primaryFailure']is None
 wire=transcript(root,mode,group,ready['PID'],owner['source'],execution)
 if group.startswith('edr-perf-'):
  label=group.rsplit('-',1)[1]
  expected={r['path'][:-3]:r['sha256']for r in load(H/'performance/baseline-identity.json')['files']}if label=='old'else{r['path'][:-3]:r['sha256']for r in load(H/'source-identity.json')['productEntries']if r['path']in('server.py','edr_sync_v2.py')}
  assert ready['actualBackend']==expected,'ACTUAL_BACKEND_CODE_ORIGIN'
 return wire

def verify_supplement(out,owner,execution,source):
 out=Path(out);index=load(out/'EDR-SUPPLEMENT-INDEX.json');assert index['owner']==owner and index['execution']==execution and index['source']==source
 expected=[(m,g)for m in('production','sandbox')for g in((*GROUPS,'edr-ui','edr-legacy')if m=='production'else(*GROUPS,'edr-ui'))];assert[(r['mode'],r['group'])for r in index['rows']]==expected
 count=0
 for row in index['rows']:
  mode,group=row['mode'],row['group'];logical=PurePosixPath(row['path']);assert not logical.is_absolute()and '..'not in logical.parts and str(logical)==row['path']and logical.parts==('edr-'+mode+'-'+group,'RESULT.json')
  p=out/str(logical);assert not p.is_symlink()and not p.parent.is_symlink()and p.resolve().is_relative_to(out.resolve())and sha(p)==row['sha256'];d=load(p);assert d['source']==source and d['owner']==owner and d['execution']==execution
  wire=worker_binding(p.parent,mode,group,owner,execution,source)
  if group=='edr-ui':
   csv_packet=load(p.parent/'EDR-CSV-BYTES.json');assert set(csv_packet)=={f'{t}-{c}-{suffix}.csv'for t in('light','dark')for c in(8,10)for suffix in('success','filtered-no-selection')}
   cases=d['cases'];expected_cases=[(t,c,i)for t in('light','dark')for c in(8,10)for i in('UI01-SUCCESS-BUSY-PAYLOAD-CLEANUP','UI01-HTTP503-CLEANUP','UI01-TRANSPORT-CLEANUP','UI01-FILTERED-NO-SELECTION')]
   assert[(r['theme'],r['columns'],r['id'])for r in cases]==expected_cases and all(r['status']=='PASS'for r in cases)
   events=next(r for r in wire['packets']if r['_channel']['op']=='events')['events'];requests=[r for r in events if r.get('event')=='actual-edr-request'];assert len(requests)==12
   for r in cases:
    if 'downloadSHA256'in r:
     name=f"{r['theme']}-{r['columns']}-"+('success.csv'if r['id'].endswith('CLEANUP')else'filtered-no-selection.csv');assert sha(p.parent/name)==r['downloadSHA256']
     item=load(p.parent/'EDR-CSV-BYTES.json')[name];assert base64.b64decode(item['base64'],validate=True)==(p.parent/name).read_bytes()and item['sha256']==r['downloadSHA256']
     csv_rows=list(csv.reader(io.StringIO((p.parent/name).read_text(encoding='utf-8-sig'),newline='')));assert len(csv_rows[0])==r['columns']
     if r['id'].endswith('CLEANUP'):assert len(csv_rows)==101
   b=load(p.parent/'BROWSER.json');assert b['source']==source and b['fixturePID']==load(p.parent/'READY.json')['PID']and b['observerPID']!=b['fixturePID'];n=16
  else:
   n=verify_controls(p.parent,group,mode);packet=next(r for r in wire['packets']if r['_channel']['op']=='edr-controls')['result'];assert packet==d['rawResult']
   actual=load(p.parent/({'edr-data02':'SNAPSHOT-HTTP.json','edr-wal':'WAL-HTTP.json','edr-cache':'CACHE-READERS.json'}[group]))if group not in('edr-units','edr-legacy')else None
   if group=='edr-data02':assert packet==actual['cases']
   if group=='edr-wal':assert packet==actual['checks']
   if group=='edr-cache':assert packet==actual
   if group=='edr-legacy':assert packet==load(p.parent/'LEGACY38.json')
  assert row['count']==n;count+=n
 return {'status':'PASS_ACTUAL_EDR_SUPPLEMENT','executions':count,'groups':len(expected),'source':source,'execution':execution}

def run_supplement(out):
 from v334_reg0814 import Fixture,browser_group,browser_deadline
 import r2_runtime as R
 out=Path(out);owner=load('/work/OWNER.json');source=R.source();execution=sha(H/'execution-manifest.json');rows=[]
 for mode in('production','sandbox'):
  for group in((*GROUPS,'edr-ui','edr-legacy')if mode=='production'else(*GROUPS,'edr-ui')):
   root=out/('edr-'+mode+'-'+group);f=Fixture(mode,group,root)
   try:
    if group=='edr-ui':
     with browser_deadline():cases=browser_group(f,group,root)
     raw=None;count=len(cases)
    else:
     raw=f.rpc('edr-controls')['result'];count=verify_controls(root,group,mode);cases=None
    f.rpc('events');R.save(root/'RESULT.json',{'owner':owner,'source':source,'execution':execution,'cases':cases,'rawResult':raw})
    rows.append({'mode':mode,'group':group,'path':root.relative_to(out).as_posix()+'/RESULT.json','sha256':sha(root/'RESULT.json'),'count':count})
   finally:
    try:f.close()
    finally:R.save(out/'EDR-SUPPLEMENT-INDEX.json',{'owner':owner,'source':source,'execution':execution,'rows':rows})
 return verify_supplement(out,owner,execution,source)


def verify_benchmark(out,owner,execution,source):
 out=Path(out);index=load(out/'RAW-SAMPLES.json');rows=[]
 for i,e in enumerate(index['records']):
  assert e['path']=='sample-'+str(i).zfill(4)+'.json';p=out/e['path'];assert not p.is_symlink()and len(p.read_bytes())==e['bytes']and sha(p)==e['sha256'];rows.append(load(p))
 wires={};expectedSeeds=[]
 for mode in('production','sandbox'):
  for label in('old','new'):
   wire=worker_binding(out/(mode+'-'+label),mode,'edr-perf-'+label,owner,execution,source);wires[mode,label]=wire
   assert[r for r in wire['packets']if 'spec'in r]==[r for r in rows if r['mode']==mode and r['source']==label],'ACTUAL_PERFORMANCE_CHANNEL'
   seeds=[p for p in wire['packets']if p['_channel']['op'].startswith('seed-')]
   assert len(seeds)==3,'EDR_COMPLETE_SEED_CHANNEL'
   for n,p in zip((1000,8000,16000),seeds):
    assert set(p)=={'N','bytes','historySHA256','activationT0','_channel'}and type(p['N'])is int and p['N']==n and p['_channel']['op']=='seed-'+str(n),'EDR_TYPED_SEED_POPULATION'
    assert type(p['bytes'])is int and 0<p['bytes']<=512*1024**2,'EDR_TYPED_SEED_BYTES'
    assert type(p['historySHA256'])is str and re.fullmatch('[0-9a-f]{64}',p['historySHA256']),'EDR_SEED_DIGEST'
    t0=p['activationT0'];assert type(t0)is str,'EDR_SEED_T0_TYPE'
    parsed=datetime.datetime.fromisoformat(t0);assert parsed.tzinfo is not None and parsed.utcoffset()==datetime.timedelta(0)and parsed.isoformat(timespec='microseconds')==t0,'EDR_CANONICAL_SEED_T0'
    selected=[r for r in rows if r['mode']==mode and r['source']==label and r['N']==n];assert len(selected)==len(cells(n)),'EDR_SEED_SAMPLE_POPULATION'
    payload={k:v for k,v in p.items()if k!='_channel'}
    assert all(r['seed']==payload and r['activationT0']==t0 for r in selected),'EDR_EXACT_SAMPLE_SEED'
   assert len({p['historySHA256']for p in seeds})==len({p['activationT0']for p in seeds})==1,'EDR_FIXED_HISTORY_T0'
  for n in(1000,8000,16000):
   for label in('old','new'):
    p=next(p for p in wires[mode,label]['packets']if p['_channel']['op']=='seed-'+str(n));expectedSeeds.append({'mode':mode,'source':label,**p})
  assert len({p['historySHA256']for p in expectedSeeds if p['mode']==mode})==1,'EDR_SAME_OLD_NEW_HISTORY'
  timing=load(out/(mode+'-elapsed.json'));assert timing['status']=='PASS'and timing['closedWorkers']==['old','new']and timing['cleanupErrors']==[],'EDR_COMPLETE_MODE_CLEANUP'
  assert all(type(timing[k])in(int,float)and timing[k]>=0 for k in('elapsedSeconds','preCleanupSeconds','cleanupSeconds'))and timing['elapsedSeconds']<=900,'EDR_TYPED_MODE_BUDGET'
  assert abs(timing['elapsedSeconds']-timing['preCleanupSeconds']-timing['cleanupSeconds'])<=1e-6,'EDR_EXACT_MODE_ELAPSED'
 assert index['seeds']==expectedSeeds,'EDR_EXACT_ORDERED_SEED_CHANNEL_INDEX'
 for r in rows:
  assert all(t['closed']is True and type(t['beforeCloseInTransaction'])is bool for t in r['transactions'])
  assert all(type(k[t])in(int,float)and k[t]>=0 for k in r['locks']for t in('waitMs','holdMs'))
  assert set(r['cacheBefore'])==set(r['cacheAfter'])=={'fingerprint','rows'}and type(r['revisionCaptures'])is list
  if r['spec']['temperature']=='warm':
   prime=r['priming'];assert prime['HTTP']==200 and type(prime['elapsedMs'])in(int,float)and 0<=prime['elapsedMs']<=30000 and len(prime['bodySHA256'])==64
  else:assert r['priming']is None
  if r['spec']['kind']=='export':
   raw=base64.b64decode(r['body'],validate=True);table=list(csv.reader(io.StringIO(raw.decode('utf-8-sig'),newline='')))
   assert raw.startswith(b'\xef\xbb\xbf')and raw.endswith(b'\r\n')and len(table[0])==r['spec']['columns']and[row[0]for row in table[1:]]==[f'{i+1:08d}'for i in range(r['spec']['selected'])]
 return assess_samples(rows,{m:load(out/(m+'-elapsed.json'))for m in('production','sandbox')})|{'status':'PASS_LINUX_EDR_PERFORMANCE','source':source,'execution':execution,'owner':owner}

def archive_verify(a,prefix,owner,execution,source,kind):
 import tempfile
 with tempfile.TemporaryDirectory(prefix='pqm-edr-union-')as tmp:
  root=Path(tmp).resolve();a.stage(root,[prefix]if kind=='benchmark'else[prefix+'edr-',prefix+'EDR-SUPPLEMENT-INDEX.json']);out=root/prefix
  if kind=='benchmark':return verify_benchmark(out,owner,execution,source)
  assert kind=='supplement'
  for row in load(out/'EDR-SUPPLEMENT-INDEX.json')['rows']:
   if row['group']=='edr-ui':
    folder=out/PurePosixPath(row['path']).parent
    packet=load(folder/'EDR-CSV-BYTES.json');assert set(packet)=={f'{t}-{c}-{suffix}.csv'for t in('light','dark')for c in(8,10)for suffix in('success','filtered-no-selection')}
    for name,item in packet.items():
     assert '\\'not in name and '/'not in name and PurePosixPath(name).name==name and name.endswith('.csv');raw=base64.b64decode(item['base64'],validate=True);relative=(folder/name).relative_to(root).as_posix()
     assert hashlib.sha256(raw).hexdigest()==item['sha256']==a.files['evidence/'+relative]['sha256']and len(raw)==a.files['evidence/'+relative]['bytes'];(folder/name).write_bytes(raw)
  return verify_supplement(out,owner,execution,source)
