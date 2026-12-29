def accepted_amcu_application(S,f,call,R,check,ds,save):
    import json,zipfile,hashlib
    from io import BytesIO
    from lxml import etree
    result={}
    code='00123456';full='ТОВАРИСТВО З ОБМЕЖЕНОЮ ВІДПОВІДАЛЬНІСТЮ «REG08 ДЕМО»';short='ТОВ «REG08 ДЕМО»'
    with S.db()as c:
        f.seed(c,code,commit=False,full_name=full,short_name=short)
        c.execute("INSERT INTO supplier_registry_summary(supplier_code,supplier_name,active_count,refreshed_at)VALUES(?,?,1,'2026-12-29')",(code,full))
        c.execute("INSERT INTO qualifications(id,framework_id,submission_id,status,raw_json,synced_at)VALUES('reg08-q','v330',?,'active','{}','2026-12-29')",('v330-'+code,))
        c.execute("UPDATE submissions SET qualification_id='reg08-q'WHERE id=?",('v330-'+code,))
        c.execute("INSERT INTO registry_contracts(id,framework_id,qualification_id,supplier_code,status,raw_json,synced_at)VALUES('reg08-r','v330','reg08-q',?,'active','{}','2026-12-29')",(code,))
        task_id,created=S.operational_tasks._create(c,'reg08-docx-amcu','amcu_exclusion',code,'normal',{}, {},status='ready_for_document',supplier_name=full)
        c.execute("UPDATE operational_tasks SET assigned_officer_id=33000,protocol_number='REG08-1',protocol_date='2026-12-29'WHERE id=?",(task_id,))
        c.execute("INSERT INTO amcu_registry(row_key,decision_no,decision_date,authority,offender_code,raw_json)VALUES('reg08-amcu','REG08-D','2026-12-01','Синтетичний орган',?,'{}')",(code,))
        c.execute("INSERT INTO operational_task_amcu_decisions VALUES(?,'reg08-amcu','https://example.invalid/reg08','2026-12-29','2026-12-29','owned-fixture')",(task_id,))
    source={'source_context':{'kind':'operational_task','id':task_id,'document_type':'amcu_exclusion_protocol'}}
    context=call('/api/declensions/context','POST',source)
    check('actual AMCU full/short R/Z requirements',set((r['name_kind'],r['grammatical_case'])for r in context['requirements'])=={('full','genitive'),('full','accusative'),('short','genitive'),('short','accusative')})
    record=call('/api/declensions/name-versions','POST',{**source,'descriptor_digest':context['descriptor_digest'],'reuse_digest':context['reuse_digest'],'expected_identity_revision':context['identity_revision'],'request_id':'docx-name'})['record']
    fields={kind+'.'+case:'ПЕРЕВІРЕНО '+kind+' '+case for kind in('full','short')for case in ds.CASES}
    review=call('/api/declensions/review','POST',{'name_version_id':record['name_version_id'],'fields':fields})
    call('/api/declensions/records/'+record['name_version_id'],'PATCH',{'fields':fields,'expected_revision':record['edit_revision'],'request_id':'docx-forms','field_receipts':review['field_receipts'],'statement_version':review['statement_version']})
    context=call('/api/declensions/context','POST',source);check('AMCU required forms resolved from actual saved SQLite',all(r['status']=='resolved'for r in context['requirements']))
    document=call('/api/operational-tasks/'+task_id+'/documents/amcu-exclusion-protocol','POST',{},201)['document']
    generated=call(document['download_url'])
    (R/'HTTP-AMCU.docx').write_bytes(generated)
    from io import BytesIO
    with zipfile.ZipFile(BytesIO(generated))as z:
        text='\n'.join(''.join(n.text or''for n in etree.fromstring(z.read(name)).iter())for name in z.namelist()if name.startswith('word/')and name.endswith('.xml'))
        for kind,case in [('full','genitive'),('full','accusative'),('short','genitive'),('short','accusative')]:check('HTTP DOCX exact reviewed '+kind+'.'+case,fields[kind+'.'+case]in text)
        check('HTTP DOCX has no unresolved tokens','{{'not in text)
        check('HTTP DOCX all XML and rels parse',all(etree.fromstring(z.read(name))is not None for name in z.namelist()if name.endswith(('.xml','.rels'))))
    check('new document has honest form revision receipt',bool(document['metadata'].get('_declension_receipt',{}).get('form_revisions')))
    with S.db()as c:check('view/generation preserves source supplier spelling',c.execute('SELECT supplier_name FROM submissions WHERE id=?',('v330-'+code,)).fetchone()[0]==full)
    result['HTTP_AMCU_DOCUMENT_SHA256']=hashlib.sha256(generated).hexdigest()
    # Application protocol uses a presentation copy. Its persisted membership
    # keeps factual source names, including leading-zero supplier identifiers.
    with S.db()as c:
        c.execute("INSERT INTO qualifications(id,framework_id,submission_id,status,raw_json,synced_at)VALUES('reg08-pending-q','v330','reg08-pending-app','pending','{}','2026-12-29')")
        c.execute("INSERT INTO submissions(id,framework_id,qualification_id,supplier_name,supplier_code,date_published,raw_json,synced_at)VALUES('reg08-pending-app','v330','reg08-pending-q',?,?,'2026-12-20','{}','2026-12-29')",(full,code))
        c.execute("INSERT INTO application_fields(submission_id,manager_name,protocol_number,protocol_date,protocol_decision,protocol_officer,compliance_status,protocol_remarks,document_package)VALUES(?,?,?,?,?,?,?,?,?)",
                  ('reg08-pending-app','ТЕСТЕНКО ТЕСТ ТЕСТОВИЧ','REG08-APP-1','2026-12-29','admit','ТЕСТОВА УО','approved','Без зауважень','complete'))
    app_payload={'submission_ids':['reg08-pending-app'],'protocol_number':'REG08-APP-1'}
    ready=call('/api/protocol/readiness','POST',app_payload)
    check('application real readiness',ready['ready'])
    app=call('/api/protocol/generate','POST',app_payload)
    app_bytes=call(app['download_url']);(R/'HTTP-APPLICATION.docx').write_bytes(app_bytes)
    with zipfile.ZipFile(BytesIO(app_bytes))as z:
        app_text='\n'.join(''.join(n.text or''for n in etree.fromstring(z.read(name)).iter())for name in z.namelist()if name.startswith('word/')and name.endswith('.xml'))
        check('application DOCX uses saved manual N',fields['full.nominative']in app_text)
    with S.db()as c:
        member=json.loads(c.execute('SELECT snapshot_json FROM formed_protocol_members WHERE protocol_id=?',(app['protocol_id'],)).fetchone()[0])
        check('application membership factual name unchanged',member['supplier_name']==full)
        check('application membership identifier text unchanged',member['supplier_code']==code)
    return {'code':code,'full':full,'short':short,'AMCU':document,'application':app}
