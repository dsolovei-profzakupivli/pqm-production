import io,json,time,unittest,urllib.request,urllib.error,http.cookiejar
import v330_fixture as fixture
from v330_fixture import server,reader,seed,cells,cleanup

class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture.install_transport();cls.service,cls.thread,cls.url=fixture.http_service()
        with server.db() as con:
            for code,sheet in [('00123456','ЮО'),('00123457','ЮО'),('0012345678','ФОП')]:seed(con,code,sheet)
            for code in ('00123456','00123457'):
                con.execute("INSERT INTO supplier_google_receipts VALUES(?,'2026-12-14T13:00:00+02:00','historical','ЮО',2,'historical-fingerprint')",(code,))
        fixture.GOOGLE_ROWS.update({'ЮО':[cells('00123456',M='Оновлена примітка'),cells('00123457',L='',I='2026-12-16T12:00:00+02:00')],'ФОП':[cells('0012345678',M='ФОП')]})
        cls.clients={role:urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())) for role in ('admin','officer','viewer','anonymous')}
        cls.cookies={}
        for role in ('admin','officer','viewer'):
            code,data=cls.request('/api/login',{'username':'v330.'+role,'password':'LocalV330FixtureOnly!'},role);assert code==200,(code,data)
    @classmethod
    def tearDownClass(cls):cls.service.shutdown();cls.service.server_close();cls.thread.join(10)
    @classmethod
    def request(cls,path,body=None,role='admin',raw=False):
        req=urllib.request.Request(cls.url+path,data=json.dumps(body).encode() if body is not None else None,headers={'Content-Type':'application/json','Cookie':cls.cookies.get(role,'')})
        try:
            with cls.clients[role].open(req,timeout=20) as response:
                code=response.status;data=response.read()
                if path=='/api/login':cls.cookies[role]=response.headers['Set-Cookie'].split(';')[0]
        except urllib.error.HTTPError as error:code=error.code;data=error.read()
        return code,data if raw else json.loads(data)
    def await_phase(self,sheet,phase):
        end=time.monotonic()+15
        while time.monotonic()<end:
            code,data=self.request('/api/supplier-edr-sync-status?sheet='+urllib.parse.quote(sheet))
            self.assertEqual(code,200)
            if data['phase'] in phase:return data
            time.sleep(.03)
        self.fail('phase timeout '+str(data))
    def test_01_rbac_and_sheet_validation(self):
        for role in ('officer','viewer'):
            self.assertEqual(self.request('/api/supplier-edr-sync-status',role=role)[0],403)
            self.assertEqual(self.request('/api/supplier-edr-sync/preview',{'sheet':'ЮО'},role)[0],403)
        self.assertEqual(self.request('/api/supplier-edr-sync-status',role='anonymous')[0],401)
        self.assertEqual(self.request('/api/supplier-edr-sync/preview',{})[0],409)
        self.assertEqual(self.request('/api/supplier-edr-sync/preview',{'sheet':'invalid'})[0],409)
    def test_02_real_preview_apply_conflict_export_and_repeat(self):
        self.assertEqual(self.request('/api/supplier-edr-sync/preview',{'sheet':'ЮО'})[0],202)
        data=self.await_phase('ЮО',{'ready','failed'});self.assertEqual(data['phase'],'ready',data)
        self.assertEqual((data['summary']['update'],data['summary']['conflict']),(1,1))
        payload={'sheet':'ЮО','cycle_id':data['cycle_id'],'preview_revision':data['revision']}
        code,raw=self.request('/api/supplier-edr-sync/conflicts.xlsx',payload,raw=True);self.assertEqual(code,200);self.assertTrue(raw.startswith(b'PK'))
        import openpyxl
        book=openpyxl.load_workbook(io.BytesIO(raw));rows=list(book.active.values);self.assertEqual(rows[1][0],'00123457');self.assertEqual(book.active.cell(2,1).data_type,'s')
        self.assertEqual(self.request('/api/supplier-edr-sync',{**payload,'confirmed':False})[0],409)
        self.assertEqual(self.request('/api/supplier-edr-sync',{**payload,'confirmed':True})[0],202)
        done=self.await_phase('ЮО',{'completed','failed'});self.assertEqual(done['phase'],'completed',done)
        self.assertEqual((done['result']['successful'],done['result']['updated'],done['result']['conflicts']),(1,1,1))
        reads=len(fixture.GOOGLE_CALLS);self.assertEqual(self.request('/api/supplier-edr-sync',{**payload,'confirmed':True})[0],202);self.assertEqual(len(fixture.GOOGLE_CALLS),reads)
        with server.db() as con:
            p=dict(con.execute("SELECT * FROM supplier_edr_profiles WHERE supplier_code='00123456'").fetchone());q=dict(con.execute("SELECT * FROM supplier_edr_profiles WHERE supplier_code='00123457'").fetchone())
            self.assertEqual(p['edr_notes'],'Оновлена примітка');self.assertNotEqual(p['last_google_received_at'],q['last_google_received_at'])
        self.assertEqual(fixture.GOOGLE_CALLS[:4],[{'method':'GET','sheet':'ЮО','range':'A:O'},{'method':'GET','sheet':'ФОП','range':'B:B'}]*2)
        code,card=self.request('/api/supplier-profile/00123456');self.assertEqual(code,200)
        self.assertEqual(card['edr_profile']['last_google_received_at'],p['last_google_received_at'])
        code,card=self.request('/api/supplier-profile/00123457');self.assertEqual(code,200)
        self.assertEqual(card['edr_profile']['last_google_received_at'],'2026-12-14T13:00:00+02:00')
    def test_03_independent_sheet_and_cancel(self):
        previous=self.request('/api/supplier-edr-sync-status?sheet='+urllib.parse.quote('ЮО'))[1]['last_success']
        self.assertEqual(self.request('/api/supplier-edr-sync/preview',{'sheet':'ФОП'})[0],202)
        data=self.await_phase('ФОП',{'ready','failed'});self.assertEqual(data['phase'],'ready')
        self.assertEqual(self.request('/api/supplier-edr-sync/cancel',{'sheet':'ФОП','cycle_id':data['cycle_id']})[0],200)
        status=self.request('/api/supplier-edr-sync-status')[1];self.assertEqual(status['sheets']['ЮО']['last_success'],previous);self.assertIsNone(status['sheets']['ФОП']['last_success'])
    def test_04_writer_all_mutation_entrypoints_retired(self):
        for path in ('/api/google-writer/preview','/api/google-writer/apply','/api/admin/google-writer/job/run','/api/admin/google-writer/append-continuation-preview'):
            code,data=self.request(path,{});self.assertEqual(code,403);self.assertEqual(data['code'],'writer_retired')
        self.assertFalse(server.google_writer_manual_available());self.assertFalse(server.google_writer_available())
        with self.assertRaisesRegex(server.google_writer_execution.ExecutionConfigurationError,'V33.0'):
            server.google_writer_client()
    def test_05_transport_failure_preserves_last_success(self):
        previous=self.request('/api/supplier-edr-sync-status?sheet='+urllib.parse.quote('ЮО'))[1]['last_success']
        fixture.GOOGLE_FAILURE='synthetic read failure'
        try:
            self.assertEqual(self.request('/api/supplier-edr-sync/preview',{'sheet':'ЮО'})[0],202)
            data=self.await_phase('ЮО',{'failed'});self.assertEqual(data['last_success'],previous)
        finally:fixture.GOOGLE_FAILURE=None
    def test_06_nonexistent_manual_http_authorship_history_cancel(self):
        payload={'operation':'set','expected_revision':0,'subject_type':'nonexistent','residency':'UA'}
        code,data=self.request('/api/suppliers/00123456/classification',payload);self.assertEqual(code,200,data)
        effective=data['classification']['effective'];self.assertEqual(effective['google_group'],'nonexistent');self.assertIsNone(effective['target_sheet']);self.assertFalse(effective['append_allowed'])
        self.assertEqual(self.request('/api/suppliers/00123456/classification',payload)[0],409)
        code,data=self.request('/api/suppliers/00123456/classification',{'operation':'cancel','expected_revision':1});self.assertEqual(code,200,data)
        self.assertEqual(data['classification']['effective']['target_sheet'],'ЮО')
        self.assertEqual([item['action'] for item in data['classification']['history']][:2],['cancel','set'])
    def test_07_changed_source_is_reported_per_supplier_without_new_plan(self):
        last=self.request('/api/supplier-edr-sync-status?sheet='+urllib.parse.quote('ЮО'))[1]['last_success']
        self.assertEqual(self.request('/api/supplier-edr-sync/preview',{'sheet':'ЮО'})[0],202)
        ready=self.await_phase('ЮО',{'ready','failed'});self.assertEqual(ready['phase'],'ready')
        fixture.GOOGLE_ROWS['ЮО'][0][12]='Не погоджено в Preview'
        code,data=self.request('/api/supplier-edr-sync',{'sheet':'ЮО','cycle_id':ready['cycle_id'],'preview_revision':ready['revision'],'confirmed':True});self.assertEqual(code,202)
        done=self.await_phase('ЮО',{'completed','failed'});self.assertEqual(done['result']['successful'],0);self.assertEqual(done['result']['skipped_stale'],1);self.assertEqual(done['last_success'],last)
        self.assertEqual(done['result']['skipped_stale_items'][0]['code'],'00123456')
        with server.db() as con:self.assertEqual(con.execute("SELECT edr_notes FROM supplier_edr_profiles WHERE supplier_code='00123456'").fetchone()[0],'Оновлена примітка')

if __name__=='__main__':
    try:unittest.main(verbosity=2)
    finally:cleanup()
