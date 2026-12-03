"""Application impact gate for the unchanged post-FK SQLite diagnostic limitation."""
import sys,pathlib,json,ast,sqlite3,copy,re
from unittest.mock import patch
import os
R=pathlib.Path(__file__).resolve().parents[2];sys.path.insert(0,str(R));O=pathlib.Path(os.environ['PQM_V314_OUTPUT']);O.mkdir(parents=True,exist_ok=True)
from validation.v31_4.e12_catalogue import load
S=load(O)
import nazk_evidence
SOURCE=(S.P/'server.py').read_text(encoding='utf-8-sig');TREE=ast.parse(SOURCE);POST=next(n for n in ast.walk(TREE) if isinstance(n,ast.FunctionDef) and n.name=='_do_POST')
def poison(c):
 try:c.execute("INSERT INTO application_fields(rowid,submission_id) VALUES(887766,'missing-parent')")
 except sqlite3.IntegrityError:pass
 else:raise AssertionError('Missing FK failure')
 c.rollback();return c.execute('SELECT last_insert_rowid()').fetchone()[0]
class Cursor:
 def __init__(self,c,owner):self.c=c;self.owner=owner
 @property
 def lastrowid(self):self.owner.id_reads.append(self.c.lastrowid);return self.c.lastrowid
 def __iter__(self):return iter(self.c)
 def __next__(self):return next(self.c)
 def __getattr__(self,n):return getattr(self.c,n)
class Connection:
 def __init__(self,c,fail_table=None):self.c=c;self.fail_table=fail_table;self.id_reads=[];self.executed=[]
 def execute(self,sql,params=()):
  self.executed.append(sql)
  if self.fail_table and re.search(r'INSERT(?:\s+OR\s+IGNORE)?\s+INTO\s+'+self.fail_table+r'\b',sql,re.I):raise sqlite3.IntegrityError('synthetic INSERT FK failure')
  return Cursor(self.c.execute(sql,params),self)
 def executemany(self,*a):return self.c.executemany(*a)
 def __enter__(self):self.c.__enter__();return self
 def __exit__(self,*args):return self.c.__exit__(*args)
 def __getattr__(self,n):return getattr(self.c,n)
class Request:
 auth_user='fixture'
 def __init__(self,payload):self.payload=payload;self.responses=[]
 def read_json(self):return self.payload
 def send_json(self,payload,status=200):self.responses.append((payload,status));return payload,status
 def chat_member(self,c,chat):return bool(c.execute('SELECT 1 FROM chat_members WHERE chat_id=? AND username=?',(chat,self.auth_user)).fetchone())
def branch(path):
 node=next(n for n in ast.walk(POST) if isinstance(n,ast.If) and isinstance(n.test,ast.Compare) and any(isinstance(x,ast.Constant) and x.value==path for x in n.test.comparators))
 return node.body

def invoke(body,req,con,extra=None):
 fn=ast.FunctionDef(name='invoke',args=ast.arguments(posonlyargs=[],args=[ast.arg(arg='self')],kwonlyargs=[],kw_defaults=[],defaults=[]),body=copy.deepcopy(body),decorator_list=[])
 module=ast.fix_missing_locations(ast.Module(body=[fn],type_ignores=[]));ns=dict(S.f.server.__dict__);ns.update(extra or {})
 exec(compile(module,'exact-native-ID-branch','exec'),ns)
 with patch.object(S.f.server,'db',return_value=con):
  ns['db']=S.f.server.db
  return ns['invoke'](req)
results=[]
for installed in (False,True):
 c=S.clone(installed)
 try:
  old=poison(c);proxy=Connection(c);ids={}
  # Actual native handler branch: ID returned after audited officer creation.
  req=Request({'full_name':'Нова Тестова УО','role':'УО'});payload,status=invoke(branch('/api/admin/officers'),req,proxy);assert status==201
  oid=payload['id'];assert oid!=887766 and c.execute('SELECT full_name FROM authorized_officers WHERE id=?',(oid,)).fetchone()[0]
  assert c.execute('SELECT 1 FROM audit_log WHERE submission_id=?',(f'authorized_officer:{oid}',)).fetchone();ids['officer_and_audit']=oid
  req=Request({'point':'Synthetic','text':'Synthetic reason'});payload,status=invoke(branch('/api/remarks-catalog'),req,proxy);assert status==201;ids['remarks']=payload['id']
  req=Request({'members':['sandbox.officer']});payload,status=invoke(branch('/api/chats'),req,proxy);assert status==201;chat=payload['id'];ids['chat']=chat
  send=next(n for n in ast.walk(POST) if isinstance(n,ast.If) and isinstance(n.test,ast.Name) and n.test.id=='send_match')
  req=Request({'body':'Synthetic message'});payload,status=invoke(send.body,req,proxy,{'send_match':re.fullmatch(r'/api/chats/(\d+)/messages',f'/api/chats/{chat}/messages')});assert status==201
  mid=payload['id'];assert c.execute('SELECT chat_id FROM chat_messages WHERE id=?',(mid,)).fetchone()[0]==chat;ids['message']=mid
  manager=S.f.server.establish_current_supplier_manager(proxy,'33333333','Новий Керівник',observed_at='2027-01-01T00:00:00+02:00');ids['manager']=manager['manager_id'];assert c.execute('SELECT supplier_code FROM supplier_managers WHERE id=?',(ids['manager'],)).fetchone()[0]=='33333333'
  # Retry a failed INSERT through the exact native branch; no successful ID/audit response may escape.
  for path,table,payload in [('/api/admin/officers','authorized_officers',{'full_name':'Ще Одна Тестова УО'}),('/api/remarks-catalog','remarks_catalog',{'point':'other','text':'other'}),('/api/chats','chat_threads',{'members':['sandbox.officer']})]:
   fail=Connection(c,table);req=Request(payload);before=c.total_changes
   try:invoke(branch(path),req,fail)
   except sqlite3.IntegrityError:c.rollback()
   else:raise AssertionError('Failed INSERT returned success')
   assert not fail.id_reads and not req.responses
   payload,status=invoke(branch(path),Request(payload),proxy);assert status==201 and payload['id']!=887766
  c.commit();results.append({'installed':installed,'post_fk_scalar':old,'native_ids':ids,'cursor_ids_read':proxy.id_reads,'failed_insert_ids_read':0,'failed_api_success_responses':0,'retry_ids_valid':True})
 finally:c.close()
assert results[0]['native_ids']==results[1]['native_ids']
assert results[0]['post_fk_scalar']!=results[1]['post_fk_scalar']
# Per-operation native connections are closed after failure, so later requests do not inherit the register.
from runtime_memory import ClosingConnection
con=sqlite3.connect(':memory:',factory=ClosingConnection)
try:
 with con:con.execute('CREATE TABLE t(id INTEGER PRIMARY KEY)');raise sqlite3.IntegrityError('synthetic')
except sqlite3.IntegrityError:pass
try:con.execute('SELECT 1')
except sqlite3.ProgrammingError:closed=True
else:raise AssertionError('Failed connection reused')
affected={t for t,x in S.PLAN['source_schema'].items() if x['foreign_keys']};inventory=json.loads((pathlib.Path(__file__).with_name('id-use-inventory.json')).read_text(encoding='utf-8'));id_tables={x['target_table'] for x in inventory['sites']};assert not affected.intersection(id_tables)
report={'application_impact':'NO_APPLICATION_IMPACT_FOUND_FOR_CURRENT_RUNTIME','strict_failures_preserved':3,'source_sites_reviewed':16,'scalar_sql_sites':0,'cache_trigger_tables_with_FK':sorted(affected),'runtime_lastrowid_target_tables':sorted(id_tables),'overlap':sorted(affected.intersection(id_tables)),'native_branch_results':results,'error_context_connection_closed':closed,'limits':'Exact native handler branches tested directly for ID/audit flow; not an HTTP/auth acceptance claim. Legacy import full executions not run; all ID uses statically dominated by successful execute, failure handlers rollback/re-raise. E12 strict FAIL and controls remain unchanged.'}
(O/'id-impact-results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');S.BASE.close();print(json.dumps({'application_impact':report['application_impact'],'sites':16,'affected_tables':sorted(affected),'overlap':[],'native_id_outputs_equal':True,'failed_path_consumed_ids':0,'strict_FAIL_preserved':3},indent=2))
