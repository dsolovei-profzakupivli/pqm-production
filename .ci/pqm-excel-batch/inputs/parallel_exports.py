from pathlib import Path
import runpy,sys,sqlite3,threading,ast,types,builtins,json,time,re
from contextlib import closing
R=Path(__file__).resolve().parent;P=Path('C:/Users/User/Documents/Codex/pqm-v329-excel-batch-fix-20261214');env=sys.argv[1];sys.argv=[str(P/'checks.py'),env]
n=runpy.run_path(str(P/'checks.py'),run_name='loaded_parallel_controls');sc=n['sc'];manual=n['manual'];unit=n['unit'];fixture=unit.SupplierClassificationAccessTests();fixture.setUp();result=[]
try:
 source=(P/env/'files/server.py').read_bytes();node=next(v for v in ast.parse(source).body if isinstance(v,ast.FunctionDef)and v.name=='supplier_registry_excel')
 for external in [False,True]:
  barrier=threading.Barrier(2);errors=[];completed=[]
  def worker():
   con=sqlite3.connect(fixture.path);con.row_factory=sqlite3.Row
   try:
    if external:con.execute('BEGIN')
    def listing(params,*,connection,_snapshot):
     assert _snapshot['connection']is connection
     assert _snapshot['active']==(not external)
     connection.execute('SELECT COUNT(*)FROM submissions').fetchone()
     manual.register_effective_entity_type_sql(connection,_snapshot=_snapshot)('00132012');barrier.wait(timeout=8)
     return {'filtered_codes':['00132012'],'total':1}
    selection=types.SimpleNamespace(export_rows=lambda con,params,codes:[{'values':['00132012','synthetic','2026-12-01T00:00:00Z','active','','']}])
    xlsx=types.SimpleNamespace(workbook=lambda *a,**k:b'exact-owner-control',HEADERS=(),WIDTHS=())
    original_import=builtins.__import__
    def own_import(name,*a,**k):return {'supplier_selection':selection,'supplier_xlsx':xlsx}.get(name)or original_import(name,*a,**k)
    namespace={'__builtins__':{**vars(builtins),'__import__':own_import},'supplier_classification':sc,'supplier_manual_classification':manual,'list_qualified_suppliers':listing,'closing':closing,'sqlite3':sqlite3,'Path':Path,'DB_PATH':str(fixture.path),'time':time,'unicode_casefold':lambda v:str(v).casefold(),'re':re,'edr_sync_v2':types.SimpleNamespace(normalize_person=lambda v:v,register_verification_sql_functions=lambda c:None)}
    exec(compile(ast.Module(body=[node],type_ignores=[]),'<exact frozen export concurrency>','exec'),namespace)
    assert namespace['supplier_registry_excel']({},connection=con)==b'exact-owner-control'
    assert con.in_transaction==external;completed.append(True)
   except BaseException as e:errors.append(repr(e))
   finally:con.close()
  threads=[threading.Thread(target=worker)for _ in range(2)]
  for t in threads:t.start()
  for t in threads:t.join(12)
  assert not any(t.is_alive()for t in threads)and len(completed)==2 and not errors,errors
  result.append({'externalBEGIN':external,'simultaneousExportOwners':2,'PASS':True,'businessOutput':'CONTROL_FLOW_ONLY'})
finally:fixture.tearDown()
(R/(env+'-parallel-exports.json')).write_text(json.dumps(result,indent=2));print(json.dumps({'PASS':len(result)}))
