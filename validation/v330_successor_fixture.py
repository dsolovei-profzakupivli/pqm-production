"""Owned browser fixture for the successor; product handlers remain unchanged."""
import json
import v330_fixture as f
import nazk_v33 as v
from test_v330_successor import CODE,OLD
S=f.server
f.install_transport()
with S.db() as con:
    f.seed(con,commit=False)
    S.establish_current_supplier_manager(con,CODE,OLD,literal_code=True)
    con.execute("UPDATE supplier_managers SET manager_tax_id='1234567890',manager_tax_id_verified_by='v330.admin' WHERE supplier_code=?",(CODE,))
    con.execute("UPDATE submissions SET qualification_id='browser-q' WHERE supplier_code=?",(CODE,))
    con.execute("INSERT INTO qualifications(id,framework_id,submission_id,status,raw_json,synced_at)VALUES('browser-q','v330',?,'active','{}','2026-12-17')",('v330-'+CODE,))
    con.execute("INSERT INTO registry_contracts(id,framework_id,qualification_id,supplier_code,status,raw_json,synced_at)VALUES('browser-rc','v330','browser-q',?,'active','{}','2026-12-17')",(CODE,))
    for i in range(10):
        con.execute("INSERT INTO nazk_registry(source_id,full_name,sentence_date,court_case_number,decision_url,raw_json)VALUES(?,?,?, ?,?,'{}')",('browser-'+str(i),OLD,f'2025-01-{i+1:02}','case-'+str(i),'https://example.invalid/court/'+str(i)))
    v.reconcile(con,CODE)
    tid=con.execute('SELECT id FROM operational_tasks LIMIT 1').fetchone()[0]
    import task_documents
    did='d'*32
    # Use the existing real PDF as temporary fixture data, never convert a file.
    S.GENERATED_DOCUMENTS_DIR.mkdir(parents=True,exist_ok=True)
    pdf=S.GENERATED_DOCUMENTS_DIR/'browser.pdf'
    pdf.write_bytes((f.ROOT/'artifacts/rendered/nazk_authority_request.pdf').read_bytes())
    cols={r[1] for r in con.execute('PRAGMA table_info(generated_documents)')}
    data={'id':did,'task_id':tid,'document_type':task_documents.KEY,'document_date':'2026-12-17',
        'version':1,'filename':'browser.docx','storage_name':'browser.docx','created_at':'2026-12-17','created_by':'v330.admin',
        'template_sha256':'synthetic','context_sha256':'synthetic','metadata_json':'{}'}
    # All actual NOT NULL fields are supplied using their schema, not mocked API data.
    for row in con.execute('PRAGMA table_info(generated_documents)'):
        if row[3] and row[4] is None and row[1] not in data:data[row[1]]='synthetic'
    data={k:val for k,val in data.items() if k in cols}
    con.execute('INSERT INTO generated_documents('+','.join(data)+')VALUES('+','.join('?' for _ in data)+')',tuple(data.values()))
    # A real Reader write on a separate supplier produces the global warning;
    # the main card remains available for documentary-coverage UI checks.
    notice_code='00876543'
    f.seed(con,notice_code,commit=False)
    S.establish_current_supplier_manager(con,notice_code,OLD,observed_at='2026-12-15T12:00:00+02:00',literal_code=True)
    con.commit()
    applied=f.apply(con,f.source(f.cells(notice_code,D='Петренко Петро Петрович',I='2026-12-16T12:00:00+02:00')))
    assert applied['manager_updates']==1 and v.notice(con)['required']
    payload=[]
    for i,row in enumerate(con.execute('SELECT * FROM nazk_registry ORDER BY source_id')):
        words=row['full_name'].split()
        payload.append({'id':row['source_id'],'indLastNameOnOffenseMoment':words[0],
            'indFirstNameOnOffenseMoment':words[1],'indPatronymicOnOffenseMoment':words[2],
            'sentenceDate':row['sentence_date'],'sentenceNumber':str(100000+i),'courtCaseNumber':row['court_case_number']})
    S.sandbox_runtime.fetch_nazk_bytes=lambda *args:json.dumps(payload,ensure_ascii=False).encode()
service,thread,url=f.http_service()
print(json.dumps({'url':url,'temp':str(f.TEMP),'taskId':tid,'pdf':str(pdf),'pdfUrl':f'/api/operational-tasks/{tid}/documents/{did}/pdf'},ensure_ascii=False),flush=True)
try:input()
finally:service.shutdown();service.server_close();thread.join(10);f.cleanup()
