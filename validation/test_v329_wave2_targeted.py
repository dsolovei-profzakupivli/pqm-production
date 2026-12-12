"""Addressed real-backend contracts on owned disposable fixtures only."""
from contextlib import closing
from pathlib import Path
import io,json,os,sys,unittest,hashlib,zipfile
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'validation'))
if sys.platform=='win32':
    from validation.run_local_release import install_windows_sqlite_uri_compatibility
    install_windows_sqlite_uri_compatibility()
import server,supplier_xlsx
from openpyxl import load_workbook
from validation.test_v329_docx_only import ArchiveHTTP
from validation.local_release_20260911.test_document_signature_verification import SignatureAnalysisTests
from validation.test_v329_k11_form import pdf

class MvsPipeline(unittest.TestCase):
    setUp=SignatureAnalysisTests.setUp;tearDown=SignatureAnalysisTests.tearDown;seed=SignatureAnalysisTests.seed
    def test_scan_warning_independent_of_other_verdicts(self):
        self.seed(documents=[{'id':'pdf','title':'Synthetic.pdf','format':'application/pdf','url':'https://example.invalid/synthetic.pdf'}])
        for name in ['ІВАНЕНКО ІВАН ІВАНОВИЧ','ІНШЕНКО ІНШИЙ ІНШОВИЧ']:
            text='ПОВНИЙ\nГРОМАДЯНИН(КА)\n'+name+'\n01.01.1980 РОКУ НАРОДЖЕННЯ\nСТАНОМ НА 20.08.2026'
            with self.subTest(same_person=name.startswith('ІВАНЕНКО')),patch.object(server,'download_document',return_value=pdf(text=True)),patch.object(server,'pdf_ocr_text',return_value=text),patch.object(server,'pdf_text',return_value=text):
                result=server.analyze_application_documents('s',{'0':['mvs']})
                checks={item['key']:item for item in result['checks']}
                self.assertEqual('warning',checks['mvs_document_form']['status']);self.assertEqual('Форма документа',checks['mvs_document_form']['label'])
                self.assertEqual('ok' if name.startswith('ІВАНЕНКО') else 'error',checks['mvs_person']['status'])
                self.assertGreaterEqual(result['counts']['warning'],1)
    def test_text_only_neutral_not_originality_pass(self):
        self.seed(documents=[{'id':'pdf','title':'Synthetic.pdf','url':'https://example.invalid/test.pdf'}])
        with patch.object(server,'download_document',return_value=pdf(image=False,text=True)),patch.object(server,'pdf_ocr_text',return_value=''):
            result=server.analyze_application_documents('s',{'0':['mvs']})
        check=next(c for c in result['checks'] if c['key']=='mvs_document_form');self.assertEqual('neutral',check['status']);self.assertIn('не підтверджуються',check['detail'])
    def test_old_saved_results_are_not_reanalysed(self):
        old={'document_check_policy_version':2,'checks':[{'key':'mvs_person','status':'ok'}],'counts':{'ok':1,'warning':0,'error':0}}
        with patch.object(server.pdf_document_form,'inspect') as probe:
            visible=server.current_document_check_result(old);probe.assert_not_called()
        self.assertEqual(old['checks'],visible['checks']);self.assertNotIn('mvs_document_form',[c['key'] for c in visible['checks']])

class ExcelCompatibility(unittest.TestCase):
    def test_existing_supplier_ooxml_default_unchanged(self):
        rows=[{'values':['00000123','SYNTHETIC\nNAME','2026-11-01T09:00:00+02:00','Активний','=literal@example.invalid','+380000000000']}]
        with zipfile.ZipFile(io.BytesIO(supplier_xlsx.workbook(rows))) as z:
            # Canonical uncompressed OOXML map from accepted 1384a57 tree;
            # independent of ZIP clock metadata and of .git availability.
            digest=hashlib.sha256(json.dumps({n:hashlib.sha256(z.read(n)).hexdigest() for n in z.namelist()},sort_keys=True,separators=(',',':')).encode()).hexdigest()
            self.assertEqual('2921940e51dbc7938bb26a67ddda7b03bc16b58c8e3775ce70cbb371f63fb379',digest)


class FrameworkHTTP(ArchiveHTTP):
    def test_framework_export_contract(self):
        with closing(server.sqlite3.connect(self.data/'pqm_sandbox.sqlite3')) as con:
            for i in range(15):
                fid='000-selection-'+str(i).zfill(2);pretty='UA-F-V329-'+str(i).zfill(2)
                raw={'qualificationPeriod':{'endDate':'2027-03-01T00:00:00+02:00'},'date':'2026-12-01T00:00:00+02:00'}
                con.execute("INSERT INTO frameworks(id,pretty_id,title,dk_code,status,agreement_id,raw_json,synced_at) VALUES (?,?,?,'00100000-0','active',?,?,'fixture')",(fid,pretty,'V329-FW '+str(i),'000-agreement-'+str(i),json.dumps(raw)))
                con.execute("INSERT INTO framework_service_directory(pretty_id,framework_id,category,responsible_officer,source,synced_at) VALUES (?,?,'Категорія тесту','Тестова УО','PQM','fixture')",(pretty,fid))
            con.commit()
        with closing(server.sqlite3.connect(self.data/'pqm_sandbox.sqlite3')) as con:
            con.execute("INSERT INTO framework_service_directory(pretty_id,framework_id,dk_code,category,responsible_officer,source_title,source,synced_at) VALUES ('UA-F-V329-PENDING',NULL,'00100000-0','Синтетична категорія','Тестова УО','V329-PENDING','PQM','fixture')");con.commit()
        path='/api/framework-registry/export.xlsx?search=V329-FW&page=2&size=10'
        def workbook(body):return load_workbook(io.BytesIO(body)).active
        for role in ['admin','officer','viewer']:
            status,raw,_=self.request(path,role);self.assertEqual(200,status);sheet=workbook(raw)
            self.assertEqual(16,sheet.max_row);self.assertEqual(9,sheet.max_column);self.assertEqual('00100000-0',sheet['A2'].value);self.assertEqual('s',sheet['A2'].data_type)
            self.assertEqual(2027,sheet['G2'].value.year);self.assertEqual('dd.mm.yyyy',sheet['G2'].number_format);self.assertTrue(sheet['H2'].hyperlink.target.startswith('https://prozorro.gov.ua/'));self.assertEqual('A2',sheet.freeze_panes)
            self.assertEqual('000-agreement-0',sheet['I2'].value)
            selected={'framework_ids':['000-selection-00','000-selection-14','not-existing'],'filters':{'search':'V329-FW','page':2}}
            status,raw,_=self.request(path.split('?')[0],role,'POST',selected);self.assertEqual(200,status);self.assertEqual(3,workbook(raw).max_row)
            selected['filters']['search']='V329-FW 14';status,raw,_=self.request(path.split('?')[0],role,'POST',selected);self.assertEqual(200,status);self.assertEqual(2,workbook(raw).max_row)
            selected['framework_ids']=['not-existing'];status,raw,_=self.request(path.split('?')[0],role,'POST',selected);self.assertEqual(200,status);self.assertEqual(1,workbook(raw).max_row)
            selected['framework_ids']=[];status,raw,_=self.request(path.split('?')[0],role,'POST',selected);self.assertEqual(200,status);self.assertEqual(2,workbook(raw).max_row)
            selected['framework_ids']=[123];self.assertEqual(400,self.request(path.split('?')[0],role,'POST',selected)[0])
        status,raw,_=self.request('/api/framework-registry/export.xlsx?search=V329-PENDING','admin');self.assertEqual(200,status)
        sheet=workbook(raw);self.assertEqual(2,sheet.max_row);self.assertEqual('Тестова УО',sheet['E2'].value);self.assertEqual('',sheet['I2'].value);self.assertIsNone(sheet['G2'].value)
        status,raw,_=self.request('/api/framework-registry/export.xlsx','admin','POST',{'framework_ids':['UA-F-V329-PENDING'],'filters':{'search':'V329-PENDING'}});self.assertEqual(200,status);self.assertEqual(2,workbook(raw).max_row)
        self.assertEqual(400,self.request('/api/framework-registry/export.xlsx','admin','POST',{'framework_ids':None})[0])
        self.assertEqual(401,self.request(path,None)[0]);self.assertEqual(401,self.request(path.split('?')[0],None,'POST')[0])
        payload={'document_check_policy_version':2,'checks':[{'key':'mvs_document_form','label':'Форма документа','status':'warning','detail':server.pdf_document_form.SCAN_NOTICE}],'counts':{'ok':0,'warning':1,'error':0},'official_verification_url':'https://czo.gov.ua/verify'}
        with closing(server.sqlite3.connect(self.data/'pqm_sandbox.sqlite3')) as con:
            con.execute("UPDATE application_fields SET document_check_result_json=? WHERE submission_id=?",(json.dumps(payload),'startup-001' if self.accepted else 'sandbox-pending'));con.commit()
        for role in ['admin','officer','viewer']:
            status,result,_=self.request('/api/applications/'+('startup-001' if self.accepted else 'sandbox-pending')+'/document-check-result',role);self.assertEqual(200,status)
            self.assertEqual('warning',next(c for c in result['checks'] if c['key']=='mvs_document_form')['status'])
        with closing(server.sqlite3.connect(self.data/'pqm_sandbox.sqlite3')) as con:
            count=con.execute('SELECT count(*) FROM audit_log').fetchone()[0]
            con.execute("INSERT OR REPLACE INTO auth_role_permissions(role_code,permission_key,allowed,updated_at,updated_by) VALUES ('officer','frameworks.read',0,'fixture','fixture')");con.commit()
        self.assertEqual(403,self.request(path,'officer')[0]);self.assertEqual(403,self.request(path.split('?')[0],'officer','POST')[0])
        with closing(server.sqlite3.connect(self.data/'pqm_sandbox.sqlite3')) as con:self.assertEqual(count,con.execute('SELECT count(*) FROM audit_log').fetchone()[0])

if __name__=='__main__':
    suite=unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(MvsPipeline),unittest.defaultTestLoader.loadTestsFromTestCase(ExcelCompatibility),FrameworkHTTP('test_framework_export_contract')])
    raise SystemExit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
