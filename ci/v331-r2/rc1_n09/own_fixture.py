"""Own fixture data. Seed prerequisites adapted from the sealed R3 fixture;
all acceptance controls and outcomes are independently implemented."""
from pathlib import Path
import hashlib,importlib.abc,importlib.util,json,linecache,os,sys,types,uuid
sys.dont_write_bytecode=True
import r2_runtime as R
R.source();C=R.C;X=R.HERE;loaded=[{'module':n,'actualSource':str(C/(n+'.py')),'sha256':R.sha(C/(n+'.py'))}for n in ('server','formed_protocols','task_documents','protocol_docx','protocol_template','docx_conditionals','violation_protocol_docx')]
f=R.fixture(os.environ['PQM_R2_TEST_MODE'])
S=f.server;f.install_transport()
import test_v330_successor as base
helper=base.Successor(next(n for n in dir(base.Successor)if n.startswith('test_')))
OFFICER='СВІТЛАНА НАМЯСЕНКО';LEGAL='ТОВАРИСТВО З ОБМЕЖЕНОЮ ВІДПОВІДАЛЬНІСТЮ "КОНТРОЛЬ"';COUNTER=0
with S.db()as con:
 con.execute('UPDATE authorized_officers SET full_name=? WHERE id=33001',(OFFICER,))
 con.execute("UPDATE frameworks SET raw_json=? WHERE id='v330'",(json.dumps({'qualificationPeriod':{'endDate':'2099-01-01'}}),))
def protocol_payload(number):
 global COUNTER
 selected=[]
 with S.db()as con:
  for _ in range(2):
   COUNTER+=1;code='9511'+str(COUNTER).zfill(4);sid='v330-'+code;selected.append(sid);f.seed(con,code,commit=False,full_name=LEGAL)
   qid='n09-p-'+code;con.execute("INSERT INTO qualifications(id,framework_id,submission_id,status,raw_json,synced_at)VALUES(?,'v330',?,'pending','{}','2026-12-23')",(qid,sid));con.execute('UPDATE submissions SET qualification_id=? WHERE id=?',(qid,sid))
   con.execute("INSERT INTO application_fields(submission_id,protocol_number,protocol_date,protocol_officer,manager_name,protocol_decision,protocol_remarks,compliance_status,compliance_comments)VALUES(?,?,'2026-12-23',?,'Іваненко Іван Іванович','reject','Немає необхідного документа','rejected','Пакет документів неповний')",(sid,number,OFFICER))
 return {'protocol_number':number,'submission_ids':selected}
def active_supplier(code,*,fop=False,facts=0):
 helper.seed(code=code,count=facts,sheet='ФОП'if fop else'ЮО')
 name='БАБІЙ СЕРГІЙ ПЕТРОВИЧ'if fop else LEGAL
 with S.db()as con:
  con.execute('UPDATE supplier_edr_profiles SET full_name=?,short_name=? WHERE supplier_code=?',(name,'ФОП БАБІЙ С.П.'if fop else'ТОВ "КОНТРОЛЬ"',code))
  org={'identifier':{'id':code,'legalName':name},'name':name,'legalForm':'individual_entrepreneur'if fop else'legal_entity','contactPoint':{'email':'own-supplier@example.invalid'}}
  con.execute('UPDATE submissions SET supplier_name=?,raw_json=? WHERE supplier_code=?',(name,json.dumps({'tenderers':[org]},ensure_ascii=False),code))
  con.execute("INSERT OR IGNORE INTO supplier_registry_summary(supplier_code,supplier_name,refreshed_at)VALUES(?,?,'2026-12-23')",(code,name))
  con.execute('UPDATE supplier_registry_summary SET supplier_name=? WHERE supplier_code=?',(name,code))
 return name
def task_seeds():
 code='95120001';active_supplier(code,facts=1)
 with S.db()as con:
  nazk=con.execute("SELECT id FROM operational_tasks WHERE supplier_code=? AND task_type='nazk_check' AND status NOT IN('completed','cancelled')",(code,)).fetchone()[0]
  con.execute('UPDATE operational_tasks SET assigned_officer_id=33001 WHERE id=?',(nazk,))
  con.execute('UPDATE supplier_nazk_checks SET responsible_officer_id=33001,responsible_officer_name=? WHERE supplier_code=?',(OFFICER,code))
  amcu=uuid.uuid4().hex;con.execute("INSERT INTO operational_tasks(id,task_key,task_type,supplier_code,supplier_name_snapshot,status,assigned_officer_id,created_at,updated_at,protocol_number,protocol_date,source_context)VALUES(?,?,'amcu_exclusion',?,?,'ready_for_document',33001,'2026-12-23','2026-12-23','N09-AMCU','2026-12-23','{}')",(amcu,'OWN-AMCU:'+amcu,code,LEGAL))
  con.execute("INSERT INTO amcu_registry(row_key,decision_no,decision_date,authority,offender_name,offender_code,raw_json)VALUES('own-n09-amcu','N09-1','2026-12-22','АМКУ',?,?,'{}')",(LEGAL,code))
  con.execute("INSERT INTO operational_task_amcu_decisions(task_id,amcu_decision_id,extract_url,created_at,updated_at,updated_by)VALUES(?,'own-n09-amcu','https://example.invalid/n09-amcu','2026-12-23','2026-12-23','v330.officer')",(amcu,))
  con.execute("INSERT INTO operational_task_qualifications(task_id,qualification_id,registry_contract_id,relation_type,linked_at)VALUES(?,?,?,'targeted_exclusion','2026-12-23')",(amcu,'q-'+code,'rc-'+code))
  con.execute("INSERT INTO operational_task_applications(task_id,application_id,relation_type)VALUES(?,?,'active_application')",(amcu,'v330-'+code))
 fop='9512000001';name=active_supplier(fop,fop=True)
 with S.db()as con:
  termination=uuid.uuid4().hex
  context={'supplier':{'code':fop,'type':'individual_entrepreneur','full_name':name,'short_name':'ФОП БАБІЙ С.П.','code_label':'РНОКПП'},'termination':{'details':'Підприємницьку діяльність припинено','record_date':'2026-12-22','record_number':'INDEPENDENT-R5-TERM'},'affected_qualifications':[{'qualification_id':'q-'+fop,'registry_contract_id':'rc-'+fop,'framework_id':'v330'}]}
  con.execute("INSERT INTO operational_tasks(id,task_key,task_type,supplier_code,supplier_name_snapshot,status,assigned_officer_id,created_at,updated_at,protocol_number,protocol_date,source_context)VALUES(?,?,'termination_exclusion',?,?,'ready_for_document',33001,'2026-12-23','2026-12-23','N09-TERM','2026-12-23',?)",(termination,'OWN-TERM:'+termination,fop,name,json.dumps(context,ensure_ascii=False)))
  con.execute("INSERT INTO operational_task_qualifications(task_id,qualification_id,registry_contract_id,relation_type,linked_at)VALUES(?,?,?,'targeted_exclusion','2026-12-23')",(termination,'q-'+fop,'rc-'+fop))
  con.execute("INSERT INTO operational_task_applications(task_id,application_id,relation_type)VALUES(?,?,'active_application')",(termination,'v330-'+fop))
  con.execute("INSERT INTO operational_task_qualification_decisions(task_id,qualification_id,registry_contract_id,decision,note,updated_at,updated_by)VALUES(?,?,?,'exclude','OWN exclusion','2026-12-23','v330.officer')",(termination,'q-'+fop,'rc-'+fop))
 S.refresh_supplier_registry_summary()
 return {'supplier':nazk,'authority':nazk,'amcu':amcu,'termination':termination}

def violation_seed():
 rid='independent-r5-report';tenderid='independent-r5-tender'
 def org(code,name):return {'identifier':{'id':code,'legalName':name},'name':name}
 report={'id':rid,'violationReportID':'UA-D-2026-09-01-000001','status':'pending','datePublished':'2026-09-01T10:00:00+03:00','dateCreated':'2026-09-01T10:00:00+03:00','dateModified':'2026-09-01T10:00:00+03:00','defendantPeriod':{'endDate':'2026-09-05T18:00:00+03:00'},'tender_id':tenderid,'author':org('95130001','ДЕРЖАВНЕ ПІДПРИЄМСТВО "ЗАМОВНИК"'),'defendants':[org('95120001',LEGAL)],'authority':org('40996564','ДЕРЖАВНА УСТАНОВА "ПРОФЕСІЙНІ ЗАКУПІВЛІ"'),'details':{'reason':'contractBreach','description':'Власний синтетичний контроль N09','documents':[]},'defendantStatements':[{'id':'own-statement','description':'Власні пояснення','documents':[]}],'decisions':[]}
 tender={'id':tenderid,'tenderID':'UA-2026-09-01-000001-a','date':'2026-09-01T08:00:00+03:00','dateCreated':'2026-09-01T08:00:00+03:00','datePublished':'2026-09-01T08:00:00+03:00','status':'active.qualification','items':[{'classification':{'id':'30190000-7','scheme':'ДК021'},'description':'Власна синтетична категорія'}],'awards':[],'bids':[],'contracts':[],'criteria':[],'procuringEntity':report['author']}
 def api_get(path,*args,**kwargs):
  if 'violation_reports' in str(path)or 'violationReports' in str(path):return {'data':report}
  if 'tenders' in str(path):return {'data':tender}
  raise RuntimeError('OWN unexpected upstream request: '+str(path))
 S.api_get=api_get;S.save_violation_report(report)
 with S.db()as con:
  con.execute("INSERT INTO violation_report_reviews(report_id,review_status,assigned_officer,assigned_officer_id,internal_decision,decision_justification,protocol_number,protocol_date,customer_verified_full_name,customer_verified_short_name,updated_at,updated_by)VALUES(?,'in_review',?,33001,'decline','Переможця не визначено. Власне обґрунтування УО для контролю N09.','INDEPENDENT-R5-VIOLATION','2026-12-23',?,?, '2026-12-23','v330.officer')",(rid,OFFICER,'ДЕРЖАВНЕ ПІДПРИЄМСТВО "ЗАМОВНИК"','ДП "ЗАМОВНИК"'))
 return rid
