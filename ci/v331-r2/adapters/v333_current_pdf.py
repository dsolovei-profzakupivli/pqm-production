"""Stored PDF consumer compatibility, no converter/regeneration or live data."""
from pathlib import Path
import hashlib,importlib.util,json,sys,traceback,urllib.request,urllib.error,uuid
from v333_current_fixture import boot
mode=sys.argv[1];label=sys.argv[2]if len(sys.argv)>2 else'stored-pdf-'+mode;f,g,R=boot(mode,label)
import test_v331r2_current as current
T=current.Current(methodName='runTest');T.setUpClass();S=current.S;out=[];trace=[];http=T.http
def save(n,x):(R/n).write_text(json.dumps(x,ensure_ascii=False,indent=2,default=str)+'\n',encoding='utf8')
def call(path,payload=None,method=None):
 code,data=http(path,payload,method);trace.append({'path':path,'payload':payload,'method':method or('POST'if payload is not None else'GET'),'HTTP':code,'response':data});save('HTTP-TRACE.json',trace);return code,data
T.http=call
def get(path):
 try:
  with urllib.request.urlopen(urllib.request.Request(T.url+path,headers={'Cookie':T.cookie}),timeout=10)as r:body=r.read();code=r.status;typ=r.headers.get('Content-Type')
 except urllib.error.HTTPError as e:body=e.read();code=e.code;typ=e.headers.get('Content-Type')
 trace.append({'path':path,'HTTP':code,'bytes':len(body),'sha256':hashlib.sha256(body).hexdigest(),'contentType':typ});save('HTTP-TRACE.json',trace);return code,body,typ
def passed(n,d):out.append({'id':n,'outcome':'PASS','detail':d});save('OUTCOMES.json',out)
try:
 T.setUp();spec=importlib.util.spec_from_file_location('test_reg12_reg10_v333',g['source_path']('validation/test_reg12_reg10_v333.py'));m=importlib.util.module_from_spec(spec);sys.modules[spec.name]=m;spec.loader.exec_module(m);m.configure(S,T,f);h=m.HistoricalReview(methodName='runTest');tid,cid,eid=h.seed(cycle=False)
 storage=Path(S.GENERATED_DOCUMENTS_DIR);assert storage.resolve().is_relative_to(R.resolve());docid=uuid.uuid4().hex;relative=docid+'/stored.docx';docpath=storage/relative;docpath.parent.mkdir(parents=True);docpath.write_bytes(b'Owned synthetic stored DOCX placeholder; not downloaded or claimed as generation proof')
 raw=b'%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[]/Count 0>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n';pdf=docpath.with_suffix('.pdf');pdf.write_bytes(raw);digest=hashlib.sha256(raw).hexdigest();meta={'fixtureOrigin':'OWN_SYNTHETIC_PREEXISTING_PDF_CONSUMER','originalSnapshot':'Historical immutable binding'}
 with S.db()as con:
  con.execute('INSERT INTO generated_documents(id,task_id,supplier_code,document_type,template_key,template_reference,filename,storage_name,created_at,created_by,generation_provider,status,document_date,version,sha256,metadata_json)VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(docid,tid,'00123456',S.task_documents.KEY,S.task_documents.KEY,'own-old-binding','stored.docx',relative,'2026-12-01T10:00:00Z','own.old','own synthetic stored fixture','generated','2026-12-01',1,hashlib.sha256(docpath.read_bytes()).hexdigest(),json.dumps(meta)))
  before=dict(con.execute('SELECT *FROM generated_documents WHERE id=?',(docid,)).fetchone());count=con.execute('SELECT COUNT(*)FROM generated_documents').fetchone()[0]
 endpoint='/api/operational-tasks/'+tid+'/documents/'+docid+'/pdf';code,body,typ=get(endpoint);assert(code,body,typ)==(200,raw,'application/pdf')
 h.save(tid);code,body,typ=get(endpoint);assert(code,body,typ)==(200,raw,'application/pdf')
 with S.db()as con:assert dict(con.execute('SELECT *FROM generated_documents WHERE id=?',(docid,)).fetchone())==before and con.execute('SELECT COUNT(*)FROM generated_documents').fetchone()[0]==count
 passed('OWN.PDF.STORED_BYTES_BINDINGS_AVAILABLE',{'beforeAfterHTTP':200,'contentType':typ,'SHA256':digest,'storedRowUnchanged':True,'generatedDocumentCountUnchanged':True,'fixturePDFOnlyNotRendererOrTextAcceptance':True})
 pdf.unlink();code,body,typ=get(endpoint);assert code==404 and json.loads(body)['code']=='stored_pdf_not_found'and not pdf.exists();pdf.write_bytes(raw)
 passed('OWN.PDF.MISSING_NOT_AUTOREGENERATED',{'HTTP':404,'automaticRegeneration':False})
 with S.db()as con:con.execute("UPDATE generated_documents SET storage_name='../foreign.docx'WHERE id=?",(docid,))
 code,body,typ=get(endpoint);assert code==404
 with S.db()as con:con.execute('UPDATE generated_documents SET storage_name=?WHERE id=?',(relative,docid));assert dict(con.execute('SELECT *FROM generated_documents WHERE id=?',(docid,)).fetchone())==before
 passed('OWN.PDF.FOREIGN_STORAGE_PATH_REJECTED',{'HTTP':404,'originalBindingRestored':True})
 save('SUMMARY.json',{'status':'PASS_STORED_PDF_CONSUMER_ONLY','mode':mode,'actualOutcomes':len(out),'actualLinux':True,'converterUsed':False})
except BaseException:save('ERROR.json',{'traceback':traceback.format_exc()});raise
finally:T.tearDownClass();save('FIXTURE-CLEANUP.json',{'HTTPClosed':not T.thread.is_alive(),'fixtureRemoved':not f.TEMP.exists()})
