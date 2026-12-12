"""Approved synthetic C profile only; canonical tables, real FK enforcement."""
import ast,hashlib,json,sqlite3,base64
from contextlib import closing
from datetime import datetime,timezone,timedelta
from pathlib import Path
from cohort_contract import SPEC,seed_rows,digest,canonical,require,approved_matrix

AVATAR=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=')
def canonical_text_contract(source):
 """Read the unchanged producer dictionaries, not fixture values or UI labels."""
 path=Path(source)/'operational_tasks.py';raw=path.read_bytes();tree=ast.parse(raw.decode('utf-8'))
 mapping={}
 for function,kind,marker in [('materialize_nazk_tasks','nazk_check','nazk'),('build','amcu_exclusion','amcu_decisions')]:
  nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name==function]
  require(len(nodes)==1,'Canonical builder missing: '+function);values=[]
  for node in ast.walk(nodes[0]):
   if not isinstance(node,ast.Assign)or not any(isinstance(t,ast.Name)and t.id=='document'for t in node.targets)or not isinstance(node.value,ast.Dict):continue
   fields={k.value:v for k,v in zip(node.value.keys,node.value.values)if isinstance(k,ast.Constant)and isinstance(k.value,str)}
   if marker in fields and 'legal_basis'in fields:values.append(ast.literal_eval(fields['legal_basis']))
  require(len(values)==1,'Ambiguous canonical legal basis: '+kind);mapping[kind]=values[0]
 # Independent literal oracle: canonical drift cannot silently bless corruption.
 require(mapping=={'nazk_check':'пп. 3 п. 40','amcu_exclusion':'пп. 7 п. 40'},'Canonical legal basis drift')
 nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='build_document_context']
 require(len(nodes)==1,'Canonical context builder missing')
 namespace={};exec(compile(ast.Module(body=nodes,type_ignores=[]),str(path),'exec'),namespace)
 return mapping,namespace['build_document_context'],dict(path=str(path),sha256=hashlib.sha256(raw).hexdigest(),producers=['materialize_nazk_tasks','build'],contextBuilder='build_document_context')

def verify_unicode_values(con,source):
 """Exact Unicode + SQLite UTF-8 bytes for both roster rows and all four tasks."""
 mapping,builder,provenance=canonical_text_contract(source)
 columns=list(con.execute('PRAGMA table_info(authorized_officers)'))
 require(next(x['dflt_value']for x in columns if x['name']=='role')=="'УО'",'Canonical roster schema role drift')
 officers=[dict(x)for x in con.execute('SELECT id,full_name,role,active,hex(CAST(role AS BLOB)) AS utf8hex FROM authorized_officers ORDER BY id')]
 wanted={o['id']:o['full_name']for o in SPEC['officers']}
 require(len(officers)==2 and {o['id']for o in officers}==set(wanted),'C-01 roster IDs mismatch')
 for row in officers:
  require(row['full_name']==wanted[row['id']]and row['active']==1 and row['role']=='УО'and row['utf8hex']=='УО'.encode().hex().upper(),'C-01 corrupt roster Unicode')
  row['codepoints']=[f'U+{ord(ch):04X}'for ch in row['role']]
 rows=[dict(x)for x in con.execute("SELECT id,task_type,document_context,supplier_code,supplier_name_snapshot,assigned_officer_id,json_extract(document_context,'$.legal_basis') AS legal_basis,hex(CAST(json_extract(document_context,'$.legal_basis') AS BLOB)) AS utf8hex FROM operational_tasks ORDER BY id")]
 wanted={t['id']:t['type']for t in SPEC['operationalTasks']}
 require(len(rows)==4 and {t['id']for t in rows}==set(wanted),'C-02 task IDs mismatch');tasks=[]
 for row in rows:
  require(row['task_type']==wanted[row['id']],'C-02 task type mismatch');value=mapping[row['task_type']]
  require(row['legal_basis']==value and row['utf8hex']==value.encode().hex().upper(),'C-02 corrupt legal basis Unicode')
  row['document_context']=json.loads(row['document_context'])
  require(builder(row)['legal_basis']==value,'Canonical document context mismatch')
  tasks.append(dict(id=row['id'],type=row['task_type'],legal_basis=row['legal_basis'],utf8hex=row['utf8hex'],codepoints=[f'U+{ord(ch):04X}'for ch in row['legal_basis']]))
 return dict(status='PASS',officers=officers,tasks=tasks,canonical=provenance,canonicalLegalBasis=mapping,canonicalRosterDefault='УО')

def populate(server,context,count,secret,evidence):
 rows=seed_rows(context,count);stamp=context['currentStamp'];past=context['protocolStamp'];actor='sandbox.admin'
 def code(n):return str(70000000+n)
 def sid(n):return rows[n]['id']
 def name(n):return f'Synthetic Supplier {n:05d}'
 def officer(key):return next(o for o in SPEC['officers']if o['key']==key)
 with closing(server.db())as con:
  con.execute('PRAGMA foreign_keys=ON');require(con.execute('PRAGMA foreign_keys').fetchone()[0]==1,'FK enforcement unavailable')
  con.execute('BEGIN');con.execute('PRAGMA defer_foreign_keys=ON')
  con.execute("DELETE FROM operational_tasks WHERE id='fixture-task'")
  for o in SPEC['officers']:
   con.execute("INSERT INTO authorized_officers(id,full_name,role,active,created_at,updated_at) VALUES (?,?,'УО',1,?,?)",(o['id'],o['full_name'],stamp,stamp))
   con.execute("INSERT INTO auth_users(username,password_hash,role,officer_id,active,created_at,updated_at,created_by) VALUES (?,?,'officer',?,1,?,?,?)",(o['username'],server.hash_password(secret),o['id'],stamp,stamp,actor))
  for username,role in [(actor,'admin'),*[(o['username'],'officer')for o in SPEC['officers']]]:
   con.execute('INSERT INTO auth_user_roles(username,role_code,updated_at,updated_by) VALUES (?,?,?,?)',(username,role,stamp,actor))
   con.execute("INSERT INTO user_avatars VALUES (?,'image/png',?,?,?)",(username,AVATAR,stamp,actor))
  for f in SPEC['frameworks']:
   con.execute("INSERT INTO frameworks(id,pretty_id,dk_code,title,status,raw_json,synced_at) VALUES (?,?,'22222222-2',?,'active',?,?) ON CONFLICT(id) DO UPDATE SET pretty_id=excluded.pretty_id,title=excluded.title,status=excluded.status,raw_json=excluded.raw_json",(f['id'],f['pretty_id'],'Synthetic framework '+f['key'],json.dumps({'qualificationPeriod':{'endDate':'2099-12-31T00:00:00Z'},'date':past}),stamp))
   who=officer(f['defaultOfficer'])['full_name']
   con.execute('INSERT INTO framework_officers(framework_id,officer,category,synced_at) VALUES (?,?,?,?) ON CONFLICT(framework_id) DO UPDATE SET officer=excluded.officer,category=excluded.category',(f['id'],who,f['category'],stamp))
   con.execute("INSERT INTO framework_service_directory(pretty_id,framework_id,dk_code,category,responsible_officer,source,synced_at) VALUES (?,?,'22222222-2',?,?,'PQM',?)",(f['pretty_id'],f['id'],f['category'],who,stamp))
  for r in rows:
   con.execute("INSERT INTO submissions(id,framework_id,supplier_code,supplier_name,date_published,qualification_id,raw_json,synced_at) VALUES (?,?,?,?,?,?,'{}',?) ON CONFLICT(id) DO UPDATE SET framework_id=excluded.framework_id,supplier_code=excluded.supplier_code,supplier_name=excluded.supplier_name,date_published=excluded.date_published,qualification_id=excluded.qualification_id,synced_at=excluded.synced_at",(r['id'],r['framework_id'],r['supplier_code'],name(r['n']),r['stamp'],r['id'],stamp))
   con.execute("INSERT INTO qualifications(id,framework_id,submission_id,status,raw_json,synced_at) VALUES (?,?,?,?,'{}',?) ON CONFLICT(id) DO UPDATE SET framework_id=excluded.framework_id,submission_id=excluded.submission_id,status=excluded.status,synced_at=excluded.synced_at",(r['id'],r['framework_id'],r['id'],r['status'],stamp))
   con.execute("INSERT INTO application_fields(submission_id,protocol_officer,review_officer,protocol_decision,protocol_date,protocol_number) VALUES (?,?,?,?,?,?) ON CONFLICT(submission_id) DO UPDATE SET protocol_officer=excluded.protocol_officer,review_officer=excluded.review_officer,protocol_decision=excluded.protocol_decision,protocol_date=excluded.protocol_date,protocol_number=excluded.protocol_number",(r['id'],r['protocol_officer'],r['review_officer'],r['local_decision'],r['stamp'][:10]if r['local_decision']else'',('C-PROTOCOL-'+r['period'])if r['local_decision']else''))
   if r['status']=='active'or r['n']==5:
    state='terminated'if r['n']==5 else'active'
    con.execute("INSERT INTO registry_contracts(id,framework_id,qualification_id,supplier_code,status,raw_json,synced_at) VALUES (?,?,?,?,?,?,?)",('C-RC-'+r['id'],r['framework_id'],r['id'],r['supplier_code'],state,json.dumps({'id':'C-RC-'+r['id'],'status':state,'dateModified':stamp,'synthetic':True}),stamp))
  for ref in SPEC['references']['nazk']:
   raw=dict(source_id=ref['id'],full_name=ref['person'],sentence_date=context['businessDay'],court_case_number=ref['id'],court_name='SYNTHETIC COURT',offense_name='SYNTHETIC NOT A REAL RECORD',punishment='SYNTHETIC',raw_json='{}')
   con.execute('INSERT INTO nazk_registry('+','.join(raw)+') VALUES ('+','.join('?'for _ in raw)+')',tuple(raw.values()))
   con.execute('INSERT INTO nazk_registry_evidence_sources VALUES (?,?,?,?)',(ref['id'],json.dumps(raw,ensure_ascii=False),stamp,json.dumps({'source':'synthetic-profile-c','synthetic':True})))
  for ref in SPEC['references']['amcu']:
   day=context['protocolFrom']if ref['decisionDateRule']=='P.from'else context['businessDay']
   con.execute("INSERT INTO amcu_registry(row_key,decision_no,decision_date,authority,offender_name,offender_code,court_case_no,raw_json) VALUES (?,?,?,?,?,?,?,'{}')",(ref['id'],ref['id'],day,'SYNTHETIC AMCU',name(ref['n'])if ref['n']is not None else'SYNTHETIC NO MATCH',ref['code'],'SYNTHETIC CASE'))
  con.execute("UPDATE reference_sync_state SET row_count=4,status='idle',updated_at=?,source_updated_at=?,message='Synthetic profile C'",(stamp,stamp))
  for mid,n,person in [(32921,8,SPEC['references']['nazk'][0]['person']),(32922,12,SPEC['references']['nazk'][1]['person']),(32923,2,SPEC['references']['nazk'][2]['person'])]:
   con.execute("INSERT INTO supplier_managers(id,supplier_code,manager_name,normalized_name,manager_tax_id,is_current,source,valid_from,created_at,updated_at) VALUES (?,?,?,?,NULL,1,'synthetic-profile-c',?,?,?)",(mid,code(n),person,con.execute('SELECT NORMALIZE_NAME(?)',(person,)).fetchone()[0],past,stamp,stamp))
  for t in SPEC['operationalTasks']:
   n=t['n'];who=officer(t['officer']);r=rows[n]
   completed=t['status']=='completed';created=past if completed else stamp
   source=dict(source_type=t['sourceType'],supplier_code=code(n),active_application_ids=[sid(n)],active_application_count=1,detected_at=created,synthetic=True)
   document=dict(document_type='supplier_exclusion',supplier=dict(code=code(n),name=name(n)),officer={},protocol=dict(number='',date=''))
   if t['type']=='nazk_check':
    waiting=t['status']=='awaiting_response';workflow='waiting_response'if waiting else'needs_review'
    con.execute("INSERT INTO supplier_nazk_checks(id,supplier_code,manager_id,manager_name,workflow_status,result,started_at,evidence_date,created_at,created_by,updated_at,updated_by,responsible_officer_id,responsible_officer_name) VALUES (?,?,?,?,?,'',?,?,?,?,?,?,?,?)",(t['check'],code(n),t['manager'],t['person'],workflow,stamp,context['businessDay'],stamp,actor,stamp,actor,who['id'],who['full_name']))
    con.execute("INSERT INTO supplier_nazk_check_matches VALUES (?,?,'candidate',?)",(t['check'],t['nazk'],stamp))
    source.update(person_name=t['person'],nazk_check_id=t['check'],nazk_record_ids=[t['nazk']],trigger_reason='person_match_requires_verification');document.update(legal_basis='пп. 3 п. 40',nazk=dict(person_name=t['person'],check_id=t['check']))
    for channel in ['supplier','nazk']:
     sent=waiting and channel=='supplier'
     con.execute("INSERT INTO supplier_nazk_check_channels(check_id,channel,status,sent_at,document_number,recorded_at,recorded_by,source_task_id) VALUES (?,?,?,?,?,?,?,?)",(t['check'],channel,'waiting'if sent else'not_sent',stamp if sent else None,'SYNTHETIC-C-REQUEST'if sent else'',stamp if sent else None,who['full_name']if sent else'',t['id']if sent else None))
    if waiting:
     con.execute("INSERT INTO supplier_nazk_check_requests(check_id,request_type,request_date,request_number,request_status,created_at,created_by,updated_at,updated_by) VALUES (?,'supplier',?,'SYNTHETIC-C-REQUEST','sent',?,?,?,?)",(t['check'],context['businessDay'],stamp,who['full_name'],stamp,who['full_name']))
     con.execute("INSERT INTO supplier_nazk_check_events(check_id,event_type,event_at,event_by,old_workflow_status,new_workflow_status,details_json) VALUES (?,'request_sent_manually',?,?,'needs_review','waiting_response',?)",(t['check'],stamp,who['full_name'],json.dumps({'synthetic':True,'channel':'supplier'})))
   else:
    source.update(amcu_decision_ids=[t['amcu']],trigger_reason='supplier_in_amcu_registry_with_active_applications');document.update(legal_basis='пп. 7 п. 40',amcu_decisions=[])
   con.execute("INSERT INTO operational_tasks(id,task_key,task_type,supplier_code,supplier_name_snapshot,status,priority,assigned_officer_id,created_at,updated_at,resolved_at,resolved_by,resolution_code,source_context,document_context,protocol_number,protocol_date,published_at,published_reference,version) VALUES (?,?,?,?,?,?, 'high',?,?,?,?,?,?,?,?,?,?,?,?,?)",(t['id'],t['task_key'],t['type'],code(n),name(n),t['status'],who['id'],created,stamp,stamp if completed else None,who['full_name']if completed else'',t['resolution'],json.dumps(source,ensure_ascii=False),json.dumps(document,ensure_ascii=False),'SYNTHETIC-C-AMCU-CLOSED'if completed else'',context['businessDay']if completed else'',stamp if completed else None,'SYNTHETIC-C-PUBLICATION'if completed else'',5 if completed else 3 if t['status']=='awaiting_response'else 2 if t['status']=='in_progress'else 1))
   con.execute("INSERT INTO operational_task_applications VALUES (?,?,'active_application')",(t['id'],sid(n)))
   if t['type']=='amcu_exclusion':
    con.execute("INSERT INTO operational_task_amcu_decisions VALUES (?,?,'',?,?,?)",(t['id'],t['amcu'],stamp,stamp,actor))
    con.execute("INSERT INTO operational_task_qualifications VALUES (?,?,?,'targeted_exclusion',?)",(t['id'],sid(n),'C-RC-'+sid(n),created))
   states=['new','in_progress','ready_for_document','awaiting_sync','completed']if completed else['new','in_progress','awaiting_response']if t['status']=='awaiting_response'else['new','in_progress']if t['status']=='in_progress'else['new']
   for i,state in enumerate(states):
    con.execute("INSERT INTO operational_task_events(task_id,event_type,created_at,actor,old_value,new_value,metadata) VALUES (?,?,?,?,?,?,?)",(t['id'],'created'if i==0 else'amcu_exclusion_confirmed_by_sync'if completed and state=='completed'else'status_changed',created if i<len(states)-1 else stamp,who['full_name'],states[i-1]if i else None,state,json.dumps({'synthetic':True})))
  con.execute("INSERT INTO submission_nazk_controls(id,submission_id,supplier_code,manager_id,manager_name,nazk_certificate_required,nazk_certificate_checked,created_at,updated_at) VALUES (?,?,?,?,?,1,0,?,?)",(32931,sid(2),code(2),32923,SPEC['references']['nazk'][2]['person'],stamp,stamp))
  con.execute("UPDATE violation_reports SET report_id='SYNTHETIC-C-APPEAL',date_published=?,defendant_period_end=?,defendant_code=?,defendant_name=?,authority_code='40996564',raw_json=? WHERE id='fixture-appeal'",(past,context['protocolFrom'],code(6),name(6),json.dumps({'decisions':[]})))
  con.execute("INSERT INTO violation_report_reviews(report_id,review_status,assigned_officer,updated_at,updated_by) VALUES ('fixture-appeal','not_reviewed',?,?,?)",(officer('U1')['full_name'],stamp,actor))
  con.commit();require(not list(con.execute('PRAGMA foreign_key_check')),'Invalid fixture FK')
 server.refresh_supplier_registry_summary()
 with closing(server.db())as con:
  con.execute('PRAGMA foreign_keys=ON');fk=list(con.execute('PRAGMA foreign_key_check'));require(not fk,'FK after projection')
  con.execute('SAVEPOINT fk_negative')
  try:
   con.execute('UPDATE operational_tasks SET assigned_officer_id=-99999 WHERE id=?',(SPEC['operationalTasks'][0]['id'],));raise AssertionError('FK did not block invalid officer')
  except sqlite3.IntegrityError:pass
  finally:con.execute('ROLLBACK TO fk_negative');con.execute('RELEASE fk_negative')
  actual=[dict(x)for x in con.execute('SELECT s.id,s.framework_id,s.supplier_code,s.date_published,q.status,af.protocol_officer,af.review_officer,af.protocol_decision,fo.category FROM submissions s JOIN qualifications q ON q.id=s.qualification_id JOIN application_fields af ON af.submission_id=s.id JOIN framework_officers fo ON fo.framework_id=s.framework_id')]
  require(len(actual)==count,'Wrong rows')
  wanted={r['id']:dict(id=r['id'],framework_id=r['framework_id'],supplier_code=r['supplier_code'],date_published=r['stamp'],status=r['status'],protocol_officer=r['protocol_officer'],review_officer=r['review_officer'],protocol_decision=r['local_decision'],category=r['category'])for r in rows}
  require({r['id']:r for r in actual}==wanted,'Actual cross-matrix mismatch')
  tables={'qualifications':count,'application_fields':count,'authorized_officers':2,'auth_users':3,'auth_user_roles':3,'user_avatars':3,'frameworks':2,'framework_officers':2,'framework_service_directory':2,'registry_contracts':count//4+1,'supplier_registry_summary':count//4+1,'nazk_registry':4,'nazk_registry_evidence_sources':4,'amcu_registry':4,'supplier_managers':3,'supplier_nazk_checks':2,'supplier_nazk_check_matches':2,'supplier_nazk_check_channels':4,'supplier_nazk_check_requests':1,'submission_nazk_controls':1,'operational_tasks':4,'operational_task_applications':4,'operational_task_qualifications':2,'operational_task_amcu_decisions':2,'violation_reports':1,'violation_report_reviews':1}
  actual_counts={table:con.execute('SELECT COUNT(*) FROM '+table).fetchone()[0]for table in tables};require(actual_counts==tables,'Support cardinality mismatch')
  logical_sql={
   'contract_qualification_supplier_framework':"SELECT COUNT(*) FROM registry_contracts rc LEFT JOIN qualifications q ON q.id=rc.qualification_id LEFT JOIN submissions s ON s.id=q.submission_id WHERE q.id IS NULL OR s.id IS NULL OR rc.framework_id<>q.framework_id OR rc.framework_id<>s.framework_id OR rc.supplier_code<>s.supplier_code OR s.qualification_id<>q.id",
   'task_application_supplier':"SELECT COUNT(*) FROM operational_task_applications a JOIN operational_tasks t ON t.id=a.task_id JOIN submissions s ON s.id=a.application_id WHERE t.supplier_code<>s.supplier_code",
   'target_qualification_contract_application':"SELECT COUNT(*) FROM operational_task_qualifications a JOIN operational_tasks t ON t.id=a.task_id JOIN registry_contracts rc ON rc.id=a.registry_contract_id JOIN qualifications q ON q.id=a.qualification_id WHERE rc.qualification_id<>q.id OR rc.supplier_code<>t.supplier_code OR NOT EXISTS(SELECT 1 FROM operational_task_applications x WHERE x.task_id=t.id AND x.application_id=q.submission_id)",
   'amcu_decision_supplier':"SELECT COUNT(*) FROM operational_task_amcu_decisions a JOIN operational_tasks t ON t.id=a.task_id JOIN amcu_registry d ON d.row_key=a.amcu_decision_id WHERE t.task_type<>'amcu_exclusion' OR t.supplier_code<>d.offender_code",
   'nazk_manager_supplier':"SELECT COUNT(*) FROM supplier_nazk_checks c JOIN supplier_managers m ON m.id=c.manager_id WHERE c.supplier_code<>m.supplier_code OR c.manager_name<>m.manager_name OR m.is_current<>1",
   'nazk_task_canonical_check_owner':"SELECT COUNT(*) FROM operational_tasks t LEFT JOIN supplier_nazk_checks c ON c.id=CAST(json_extract(t.source_context,'$.nazk_check_id') AS INTEGER) WHERE t.task_type='nazk_check' AND (c.id IS NULL OR c.supplier_code<>t.supplier_code OR c.responsible_officer_id<>t.assigned_officer_id)",
   'submission_control_manager_supplier':"SELECT COUNT(*) FROM submission_nazk_controls c JOIN submissions s ON s.id=c.submission_id JOIN supplier_managers m ON m.id=c.manager_id WHERE c.supplier_code<>s.supplier_code OR c.supplier_code<>m.supplier_code OR c.manager_name<>m.manager_name",
   'durable_registry_manager_match':"SELECT COUNT(*) FROM supplier_nazk_check_matches x JOIN supplier_nazk_checks c ON c.id=x.check_id JOIN nazk_registry_evidence_sources e ON e.source_id=x.nazk_source_id LEFT JOIN nazk_registry n ON n.source_id=e.source_id WHERE n.source_id IS NULL OR NORMALIZE_NAME(n.full_name)<>NORMALIZE_NAME(c.manager_name)",
   'officer_account_binding':"SELECT COUNT(*) FROM auth_users u LEFT JOIN authorized_officers o ON o.id=u.officer_id JOIN auth_user_roles r ON r.username=u.username WHERE u.role<>r.role_code OR (u.role='officer' AND (o.id IS NULL OR o.active<>1))",
   'task_before_detection':"SELECT COUNT(*) FROM operational_tasks t WHERE julianday(t.created_at)<julianday(json_extract(t.source_context,'$.detected_at'))",
   'nazk_task_before_check':"SELECT COUNT(*) FROM operational_tasks t JOIN supplier_nazk_checks c ON c.id=CAST(json_extract(t.source_context,'$.nazk_check_id') AS INTEGER) WHERE julianday(t.created_at)<julianday(c.started_at)",
   'amcu_task_before_basis':"SELECT COUNT(*) FROM operational_tasks t JOIN operational_task_amcu_decisions l ON l.task_id=t.id JOIN amcu_registry d ON d.row_key=l.amcu_decision_id WHERE substr(t.created_at,1,10)<d.decision_date"
  }
  logical={key:con.execute(sql).fetchone()[0]for key,sql in logical_sql.items()};require(all(v==0 for v in logical.values()),'Business relationship violation')
  import supplier_activity
  completed_active=con.execute("SELECT COUNT(*) FROM operational_task_qualifications l JOIN operational_tasks t ON t.id=l.task_id JOIN registry_contracts rc ON rc.id=l.registry_contract_id JOIN frameworks f ON f.id=rc.framework_id WHERE t.status='completed' AND ("+supplier_activity.effective_active_sql('rc','f')+')').fetchone()[0]
  require(completed_active==0,'Completed AMCU task still has active targets')
  cellproof=[]
  for cell in approved_matrix(count)['matrix']:
   ids=[r['id']for r in rows if r['period']==cell['period']and r['framework_id']==cell['frameworkID']and r['protocol_officer']==officer(cell['protocolOfficer'])['full_name']and r['group']==cell['group']]
   require(len(ids)==cell['count']and digest(ids)==cell['IDsSHA256'],'Approved matrix mismatch');cellproof.append(dict(key='/'.join(str(cell[k])for k in ['period','framework','protocolOfficer','group']),count=len(ids),IDsSHA256=digest(ids)))
  roles=[dict(x)for x in con.execute('SELECT username,role,officer_id,active FROM auth_users ORDER BY username')]
  unicode_values=verify_unicode_values(con,Path(server.__file__).parent)
  proof=dict(status='PASS',contextSHA256=context['contextSHA256'],records=count,foreignKeyEnforcement=True,foreignKeyViolations=fk,invalidOfficerUpdate='BLOCKED_AND_ROLLED_BACK',supportCounts=actual_counts,roles=roles,crossCells=cellproof,logicalRowMapping='EXACT',logicalJoinViolations=logical,completedAMCUActiveTargets=completed_active,sourceKind='SYNTHETIC_ONLY',unicodeValues=unicode_values)
 (evidence/'cohort-seed.json').write_text(json.dumps(proof,ensure_ascii=False,indent=2),encoding='utf-8')
