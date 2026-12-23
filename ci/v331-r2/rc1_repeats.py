"""Small actual no-op/CAS/used-evidence controls; no resource population."""
import os,unittest
import r2_runtime as R
from rc1_writers import Writers
def run(out):
 f=R.fixture(os.environ['PQM_R2_TEST_MODE']);f.install_transport();S=f.server;w=Writers(f,out);service=None
 try:
  with S.db()as con:f.seed(con,'96050991')
  w.pending(['96050991']);service=S.ThreadingHTTPServer(('127.0.0.1',0),w.handler(S.Handler))
  import threading
  thread=threading.Thread(target=service.serve_forever,daemon=True);thread.start();w.start('http://127.0.0.1:'+str(service.server_port));w.current='apply'
  w.field('apply');sid=w.pending_ids['field.apply'];before=(w.fields(sid),w.audit(sid));value=before[0][0]['notes']
  code,data,_=w.http('/api/applications/'+sid,{'notes':value,'_expected_values':{'notes':value}},method='PATCH');assert code==200 and (w.fields(sid),w.audit(sid))==before
  stale,body,_=w.http('/api/applications/'+sid,{'notes':'RC1 stale must refuse','_expected_values':{'notes':'STALE_EXPECTATION'}},method='PATCH');assert stale==409 and body['code']=='bulk_value_conflict'and (w.fields(sid),w.audit(sid))==before
  w.note('apply',1);notes=w.rows('SELECT * FROM supplier_note_events WHERE supplier_code=? ORDER BY id',(w.code,));code,data,_=w.http('/api/suppliers/'+w.code+'/note',{'note':'RC1 officer apply 1'},method='PATCH');assert code==200 and w.rows('SELECT * FROM supplier_note_events WHERE supplier_code=? ORDER BY id',(w.code,))==notes
  w.metadata_write('apply');args=('nazk_supplier_request',w.metadata);query='SELECT * FROM document_metadata_template_events WHERE document_type=? AND metadata_key=? ORDER BY id';metadata=w.rows(query,args)
  code,data,_=w.http('/api/admin/document-metadata/nazk_supplier_request/'+w.metadata,{'label':'RC1 current metadata','template_text':'Власний RC1 apply'},role='admin');assert code==200 and data['changed']is False and data['item']['version']==1 and w.rows(query,args)==metadata
  w.protocol();before={s:(w.fields(s),w.audit(s))for s in w.protocol_ids};code,data,_=w.http('/api/protocol/generate',{'protocol_number':'RC1-TWO','submission_ids':w.protocol_ids});assert code==409 and {s:(w.fields(s),w.audit(s))for s in w.protocol_ids}==before
 finally:
  if service:service.shutdown();service.server_close();thread.join(10)
  w.close()
 import test_v332_current as t
 names=['test_F04_unchanged_resave_idempotent_used_document','test_F03_other_refutation_cannot_bypass_document_requirements'];suite=unittest.TestSuite([t.Current(n)for n in names]);result=unittest.TestResult();suite.run(result)
 R.save(out/'RESULT.json',{'status':'PASS'if result.wasSuccessful()and result.testsRun==2 and not result.skipped else'FAIL','actualFieldNoop':True,'actualNoteNoop':True,'actualMetadataNoop':True,'actualActiveProtocolRefusal':True,'actualCAS409':True,'outcomes':[{'id':n,'outcome':'PASS'if not any(x._testMethodName==n for x,_ in result.errors+result.failures)else'FAIL'}for n in names],'testsRun':result.testsRun,'errors':[(str(x),msg)for x,msg in result.errors+result.failures]})
 assert result.wasSuccessful()and result.testsRun==2 and not result.skipped,'CURRENT_USED_EVIDENCE_FAILURE'
