"""Current PDF retirement contract: real authenticated HTTP, DOCX, stored PDFs only."""
from contextlib import closing
import hashlib,io,json,os
from pathlib import Path
import sqlite3,sys,tempfile,unittest,subprocess,gc
from urllib.parse import urlsplit
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'validation'))
if sys.platform=='win32':
    from validation.run_local_release import install_windows_sqlite_uri_compatibility
    install_windows_sqlite_uri_compatibility()
import stored_pdf,task_documents
import sandbox_smoke as base
from pypdf import PdfWriter,PdfReader
from docx import Document

def pdf_bytes():
    out=io.BytesIO();p=PdfWriter();p.add_blank_page(width=200,height=200);p.write(out);return out.getvalue()

class StoredArtifacts(unittest.TestCase):
    def test_read_only_and_no_freshness_reconversion(self):
        with tempfile.TemporaryDirectory(prefix='pqm-v329-stored-') as d:
            root=Path(d);p=root/'existing.pdf';p.write_bytes(pdf_bytes());before=p.stat().st_mtime_ns
            self.assertEqual(p,stored_pdf.existing(p,root));self.assertEqual(before,p.stat().st_mtime_ns)
            self.assertEqual(1,len(PdfReader(p).pages))
            with self.assertRaises(FileNotFoundError):stored_pdf.existing(root/'missing.pdf',root)
            self.assertFalse((root/'missing.pdf').exists())
            bad=root/'bad.pdf';bad.write_bytes(b'not pdf')
            with self.assertRaises(FileNotFoundError):stored_pdf.existing(bad,root)
            with self.assertRaises(FileNotFoundError):stored_pdf.existing(root.parent/'escape.pdf',root)
    def test_no_active_converter_dependencies_and_external_readers_retained(self):
        for name in ['protocol_pdf.py','sandbox_pdf_worker.py']:self.assertFalse((ROOT/name).exists())
        docker=(ROOT/'Dockerfile').read_text(encoding='utf-8')
        self.assertNotIn('libreoffice',docker);self.assertNotIn('libseccomp2',docker)
        self.assertIn('poppler-utils',docker);self.assertIn('tesseract-ocr',docker)
        self.assertIn('pypdf', (ROOT/'requirements.txt').read_text(encoding='utf-8'))
        app=(ROOT/'app.js').read_text(encoding='utf-8')
        for token in ['data-amcu-pdf-url','data-download-protocol-pdf','downloadAmcuProtocolPdf','downloadViolationProtocolPdf']:
            self.assertNotIn(token,app)
        self.assertIn('Збережений PDF',app)
        for filename in ['server.py','sandbox_documents.py','sandbox_runtime.py','task_documents.py']:
            source=(ROOT/filename).read_text(encoding='utf-8')
            self.assertNotIn('ensure_pdf(',source);self.assertNotIn('export_pdf(',source)
        self.assertNotIn('sandbox_documents.permitted_process',(ROOT/'sandbox_runtime.py').read_text(encoding='utf-8'))
        with patch.dict(os.environ,{'PQM_SANDBOX':'1'}), self.assertRaises(RuntimeError):
            base.sandbox.outbound_audit('subprocess.Popen',('sh',['sh','-c','true'],None,None))

class ArchiveHTTP(base.SandboxHTTP):
    @classmethod
    def setUpClass(cls):
        cls.accepted=bool(os.environ.get('PQM_V329_ACCEPTED_FIXTURE'))
        if not cls.accepted:return super().setUpClass()
        cls.temp=tempfile.TemporaryDirectory(prefix='pqm-v329-archive-http-')
        out=Path(cls.temp.name);(out/'phase.txt').write_text('addressed',encoding='utf-8')
        cls.log=open(out/'fixture.log','w',encoding='utf-8')
        cls.proc=subprocess.Popen([sys.executable,'-B',str(ROOT/'validation/v329_archive_fixture.py'),str(ROOT),str(out),'light','none'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=cls.log,text=True,encoding='utf-8')
        first=cls.proc.stdout.readline()
        if not first:
            cls.proc.wait(timeout=10);cls.log.close();raise RuntimeError('Accepted fixture did not start; '+str(out/'fixture.log'))
        setup=json.loads(first);cls.port=urlsplit(setup['origin']).port
        cls.accounts={f'sandbox.{role}':setup['password'] for role in ['admin','officer','viewer']}
        cls.data=Path(json.loads((out/'storage.json').read_text(encoding='utf-8'))['path'])
    @classmethod
    def tearDownClass(cls):
        if not cls.accepted:return super().tearDownClass()
        gc.collect();cls.proc.stdin.close();cls.proc.wait(timeout=20)
        cls.proc.stdout.close();cls.log.close()
        evidence=os.environ.get('PQM_V329_EVIDENCE')
        teardown=Path(cls.temp.name)/'fixture-teardown.json'
        outcome=json.loads(teardown.read_text(encoding='utf-8')) if teardown.is_file() else {'status':'FAIL','reason':'No fixture teardown record'}
        if evidence:
            import shutil
            if teardown.is_file():shutil.copyfile(teardown,Path(evidence)/'archive-fixture-teardown.json')
        cls.temp.cleanup()
        if outcome.get('status')!='PASS':raise AssertionError('Fixture cleanup failed: '+str(outcome))
    def test_archived_pdf_routes_and_docx_real_http(self):
        task='d'*32;docid='e'*32;storage=self.data/'generated_documents';storage.mkdir(exist_ok=True)
        source=storage/'v329-fixture.docx';doc=Document();doc.add_paragraph('SYNTHETIC DOCX PRESERVED');doc.save(source)
        with closing(sqlite3.connect(self.data/'pqm_sandbox.sqlite3')) as con:
            con.execute("INSERT INTO operational_tasks(id,task_key,task_type,supplier_code,status,created_at,updated_at) VALUES (?,?,'amcu_exclusion','00000000','completed','fixture','fixture')",(task,'v329-archive'))
            con.execute("INSERT INTO generated_documents(id,task_id,supplier_code,document_type,template_key,template_reference,filename,storage_name,created_at,created_by,generation_provider,status,document_date,version,sha256,metadata_json) VALUES (?,?,'00000000','amcu_exclusion_protocol','fixture','fixture',?,?,'2026-12-10','fixture','synthetic','generated','2026-12-10',1,?,'{}')",(docid,task,source.name,source.name,hashlib.sha256(source.read_bytes()).hexdigest()))
            con.commit()
        url=f'/api/operational-tasks/{task}/documents/{docid}/pdf'
        before={p.name for p in storage.iterdir()}
        for role in ['admin','officer','viewer']:
            self.assertEqual(404,self.request(url,role)[0])
        self.assertEqual(before,{p.name for p in storage.iterdir()})
        saved=source.with_suffix('.pdf');raw=pdf_bytes();saved.write_bytes(raw);digest=hashlib.sha256(raw).hexdigest()
        for role in ['admin','officer','viewer']:
            status,body,headers=self.request(url,role);self.assertEqual(200,status);self.assertEqual(raw,body);self.assertEqual('application/pdf',headers['Content-Type'])
            status,body,_=self.request(url.removesuffix('/pdf')+'/download',role);self.assertEqual(200,status)
            self.assertEqual('SYNTHETIC DOCX PRESERVED',Document(io.BytesIO(body)).paragraphs[0].text)
        self.assertEqual(401,self.request(url,None)[0]);self.assertEqual(404,self.request(url.replace(docid,'f'*32))[0])
        self.assertEqual(digest,hashlib.sha256(saved.read_bytes()).hexdigest())
        if self.accepted:
            with closing(sqlite3.connect(self.data/'pqm_sandbox.sqlite3')) as con:
                con.execute("UPDATE application_fields SET protocol_number='V329-SYNTH',protocol_date='2026-12-10',manager_name='Тестова Особа',protocol_decision='admit',protocol_remarks='Без зауважень',compliance_status='approved' WHERE submission_id='startup-001'")
                con.commit()
            payload={'protocol_number':'V329-SYNTH','submission_ids':['startup-001']}
            status,ready,_=self.request('/api/protocol/readiness','admin','POST',payload)
            self.assertEqual(200,status,ready);self.assertTrue(ready['ready'],ready)
            status,generated,_=self.request('/api/protocol/generate','admin','POST',payload)
            self.assertEqual(200,status,generated)
            self.assertFalse(any(k in generated for k in ['pdf_url','pdf_download_url']))
            # A compatibility URL for a saved appeal PDF never requires DOCX
            # existence or converter provenance/freshness.
            with closing(sqlite3.connect(self.data/'pqm_sandbox.sqlite3')) as con:
                con.execute("INSERT INTO violation_report_reviews(report_id,internal_decision,protocol_number,generated_protocol_filename,updated_at) VALUES ('fixture-appeal','warning','ARCHIVE','missing-source.docx','fixture')")
                con.commit()
            appeal_url='/api/violation-reports/fixture-appeal/protocol/pdf'
            self.assertEqual(404,self.request(appeal_url)[0])
            archived=self.data/'protocols'/'_pdf'/'fixture-appeal_ARCHIVE_П.pdf'
            archived.parent.mkdir(parents=True,exist_ok=True);archived.write_bytes(raw)
            for role in ['admin','officer','viewer']:
                status,body,_=self.request(appeal_url,role);self.assertEqual(200,status);self.assertEqual(raw,body)
            self.assertEqual(401,self.request(appeal_url,None)[0])
        with closing(sqlite3.connect(self.data/'pqm_sandbox.sqlite3')) as con:
            con.row_factory=sqlite3.Row
            data=task_documents.public_document(con.execute('SELECT * FROM generated_documents WHERE id=?',(docid,)).fetchone())
            self.assertNotIn('pdf_url',data)
            task_documents.attach_saved_pdf_links(con,data,storage);self.assertEqual(url,data['stored_pdf_url'])
            self.assertEqual('completed',con.execute('SELECT status FROM operational_tasks WHERE id=?',(task,)).fetchone()[0])

if __name__=='__main__':
    suite=unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(StoredArtifacts),ArchiveHTTP('test_archived_pdf_routes_and_docx_real_http')])
    raise SystemExit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
