"""Current genuine HTTP/SQLite contracts, no substituted positive responses."""
from pathlib import Path
import ast,base64,csv,http.client,io,json,os,secrets,sqlite3,subprocess,sys,tempfile,time,unittest,urllib.parse,zipfile
from xml.etree import ElementTree
import supplier_manual_classification as manual
from test_supplier_classification_access import previous_oracle
ROOT=Path(__file__).resolve().parent


class SupplierClassificationHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory(prefix='pqm-supplier-card-current-')
        cls.data=Path(cls.tmp.name);cls.password=secrets.token_urlsafe(24);cls.proc=None
        cls.target=os.environ.get('PQM_CLASSIFICATION_TEST_ENVIRONMENT','production')
        if cls.target not in {'sandbox','production'}:raise RuntimeError('Invalid isolated test target')
        cls.dbpath=cls.data/('pqm_sandbox.sqlite3'if cls.target=='sandbox'else'synthetic.sqlite3')
        cls.env={k:os.environ[k]for k in ['PATH','SystemRoot','WINDIR','TEMP','TMP','PYTHONHOME']if k in os.environ}
        cls.env.update(PYTHONDONTWRITEBYTECODE='1',PYTHONUTF8='1',PYTHONIOENCODING='utf-8',PQM_DATA_DIR=str(cls.data),PQM_DB_PATH=str(cls.dbpath),PQM_PROTOCOLS_DIR=str(cls.data/'protocols'),PQM_LOG_DIR=str(cls.data/'logs'),PQM_CACHE_DIR=str(cls.data/'cache'),PQM_ENABLE_GOOGLE='0',PQM_ENABLE_SCHEDULER='0',PQM_ENABLE_PROZORRO_SCHEDULER='0',PQM_ENABLE_VIOLATION_SCHEDULER='0',PQM_ENABLE_NAZK_SCHEDULER='0',PQM_ENABLE_BROWSER='0',PQM_ENABLE_BIDS_UPDATE='0',PQM_BIDS_MODE='disabled',PQM_FIXTURE_PASSWORD=cls.password,PQM_ENV='local',PQM_SANDBOX='0',PQM_SAFE_MODE='0',PQM_RELEASE_SCHEMA_ONLY='0',PQM_SUPPLIER_REGISTRY_TOKEN='synthetic-integration-token')
        cls.cmd=[os.environ.get('PQM_TEST_SERVER_PYTHON',sys.executable),'-X','utf8','-B',str(ROOT/'classification_http_fixture.py'),'--root',str(ROOT),'--data',str(cls.data)]
        p=subprocess.run(cls.cmd+['--bootstrap'],cwd=ROOT,env=cls.env,capture_output=True,timeout=90)
        if p.returncode:
            cls.tmp.cleanup();raise RuntimeError('Owned bootstrap failed: '+p.stdout.decode(errors='replace')[-2000:]+p.stderr.decode(errors='replace')[-2000:])
        if cls.target=='sandbox':
            tree=ast.parse((ROOT/'sandbox_runtime.py').read_bytes());node=next(n for n in tree.body if isinstance(n,ast.Assign)and any(isinstance(t,ast.Name)and t.id=='POLICY'for t in n.targets))
            cls.env.update(ast.literal_eval(node.value),PQM_SANDBOX_LOCAL_FIXTURE='1')
            cls.env.pop('PQM_SUPPLIER_REGISTRY_TOKEN',None)
        else:cls.env.update(PQM_ENV='production',PQM_AUTH_ENABLED='1')
        try:cls.start()
        except BaseException:
            if getattr(cls,'log',None):cls.log.close()
            cls.tmp.cleanup();raise

    @classmethod
    def start(cls):
        cls.log=(cls.data/'server.log').open('ab');cls.proc=subprocess.Popen(cls.cmd,cwd=ROOT,env=cls.env,stdin=subprocess.PIPE,stdout=cls.log,stderr=subprocess.STDOUT)
        end=time.monotonic()+35
        while not(cls.data/'ready.json').is_file():
            if cls.proc.poll()is not None:
                cls.log.flush();message=(cls.data/'server.log').read_text(encoding='utf-8')[-2000:];cls.log.close();raise RuntimeError(message)
            if time.monotonic()>end:raise TimeoutError('Synthetic HTTP startup')
            time.sleep(.05)
        cls.port=json.loads((cls.data/'ready.json').read_bytes())['port']

    @classmethod
    def stop(cls):
        if cls.proc and cls.proc.poll()is None:cls.proc.communicate(b'stop\n',timeout=20)
        if cls.proc and cls.proc.returncode!=0:raise RuntimeError('Synthetic server failed shutdown')
        cls.proc=None;cls.log.close();(cls.data/'ready.json').unlink(missing_ok=True)

    @classmethod
    def tearDownClass(cls):
        try:cls.stop()
        finally:cls.tmp.cleanup()

    @classmethod
    def request(cls,path,method='GET',body=None,role='admin',bearer=None):
        con=http.client.HTTPConnection('127.0.0.1',cls.port,timeout=35)
        headers={}
        if bearer:headers['Authorization']='Bearer '+bearer
        elif role:headers['Authorization']='Basic '+base64.b64encode(('fixture.'+role+':'+cls.password).encode()).decode()
        raw=None if body is None else json.dumps(body).encode()
        if raw:headers['Content-Type']='application/json'
        con.request(method,path,raw,headers);response=con.getresponse();data=response.read();status=response.status;mime=response.getheader('Content-Type','');con.close()
        return status,json.loads(data)if'application/json'in mime else data

    def expected(self,code):
        con=sqlite3.connect(self.dbpath);con.row_factory=sqlite3.Row
        try:
            old=previous_oracle();idx=old.build_index(con);v=manual.detail(old.resolve(idx,code),manual.current_record(con,code));v['history']=manual.history(con,code);return v
        finally:con.close()

    def detail(self,code):
        status,v=self.request('/api/supplier-classifications/'+urllib.parse.quote(code,safe=''));self.assertEqual(status,200);return v

    def mutate(self,code,op,revision,kind='branch'):
        body={'operation':op,'expected_revision':revision}
        if op=='set':body.update(subject_type=kind,residency='UA',confirm_replace=True)
        return self.request('/api/suppliers/'+urllib.parse.quote(code,safe='')+'/classification','POST',body)

    def test_01_profile_and_modal_match_old_all_fields(self):
        for code in ['00135390','00292333','0012345678','1234567890','DE-0009','99990000']:
            with self.subTest(code=code):
                status,profile=self.request('/api/supplier-profile/'+code);self.assertEqual(status,200)
                expected=self.expected(code);self.assertEqual(profile['code'],code);self.assertEqual(profile['supplier_classification'],expected);self.assertEqual(self.detail(code),expected)

    def test_02_point_request_has_no_global_classifier_and_reuses_result(self):
        self.request('/diag/reset-classification-stats?cold=1');self.request('/api/supplier-profile/00135390')
        _,cold=self.request('/diag/classification-stats');self.assertEqual(cold['classifyCalls'],1);self.assertEqual(cold['batchCalls'],0);self.assertEqual(cold['classificationGlobalRank'],0)
        self.request('/diag/reset-classification-stats');self.detail('00135390')
        _,warm=self.request('/diag/classification-stats');self.assertEqual(warm['classifyCalls'],0);self.assertEqual(warm['batchCalls'],0)
        self.assertGreaterEqual(warm['aliasMs'],0);self.assertGreater(warm['primaryMs'],0)

    def test_03_service_write_and_other_supplier(self):
        self.detail('00135390');self.request('/diag/reset-classification-stats')
        c=sqlite3.connect(self.dbpath);c.execute("UPDATE auth_users SET last_seen_at='synthetic-service-write'WHERE username='fixture.admin'");c.commit();c.close()
        self.detail('00135390');_,stats=self.request('/diag/classification-stats');self.assertEqual(stats['classifyCalls'],0)
        self.request('/diag/reset-classification-stats?cold=1');self.detail('DE-0009');_,stats=self.request('/diag/classification-stats');self.assertEqual(stats['classifyCalls'],1);self.assertEqual(stats['batchCalls'],0)

    def test_04_manual_set_change_cancel_real_response(self):
        code='12345678';self.detail(code);self.request('/diag/reset-classification-stats')
        for op,kind in [('set','branch'),('set','association'),('cancel',None)]:
            before=self.detail(code);revision=before['effective']['revision'];status,value=self.mutate(code,op,revision,kind)
            self.assertEqual(status,200);self.assertEqual(value['classification'],self.expected(code));self.assertEqual(value['classification']['effective']['revision'],revision+1)
        _,stats=self.request('/diag/classification-stats');self.assertEqual(stats['classifyCalls'],0);self.assertEqual(stats['batchCalls'],0)
        self.assertEqual([h['action']for h in self.detail(code)['history']][:3],['cancel','change','set'])

    def test_05_revision_conflict_and_permissions_preserve_result(self):
        code='12345678';before=self.detail(code)
        status,_=self.request('/api/suppliers/'+code+'/classification','POST',{'operation':'set','expected_revision':0,'subject_type':'branch','residency':'UA'},role='viewer');self.assertEqual(status,403)
        status,_=self.mutate(code,'set',0);self.assertEqual(status,409);self.assertEqual(self.detail(code),before)
        self.assertEqual(self.request('/api/supplier-profile/'+code,role=None)[0],401)

    def test_06_bulk_preview_apply_and_cancel(self):
        codes=['00135390','22334455'];payload={'supplier_codes':codes,'subject_type':'branch','residency':'UA'}
        status,preview=self.request('/api/supplier-classifications/bulk/preview','POST',payload);self.assertEqual(status,200)
        items=preview.get('items',preview.get('results',[]));self.assertEqual(len(items),2)
        decisions=[{'supplier_code':x['supplier_code'],'expected_revision':x['expected_revision'],'subject_type':'branch','residency':'UA'}for x in items]
        status,value=self.request('/api/supplier-classifications/bulk/apply','POST',{'decisions':decisions,'confirm_replace':True});self.assertEqual(status,200)
        for code in codes:self.assertEqual(self.detail(code),self.expected(code));self.assertEqual(self.detail(code)['effective']['subject_type'],'branch')
        for code in codes:self.assertEqual(self.mutate(code,'cancel',self.detail(code)['effective']['revision'])[0],200)

    def test_07_listing_and_type_filters_use_same_effective_result(self):
        status,data=self.request('/api/suppliers-registry?size=100');self.assertEqual(status,200)
        self.assertTrue(data.get('items'));bycode={x['code']:x for x in data['items']}
        for code in ['00135390','0012345678','DE-0009','99990000']:
            self.assertIn(code,bycode)
            expected=self.detail(code)['effective'];self.assertEqual(bycode[code]['effective_type_labels']['subject'],expected['subject_type_label'])
        status,filtered=self.request('/api/suppliers-registry?size=100&entity_type=individual_entrepreneur');self.assertEqual(status,200)
        self.assertTrue(filtered['items']);self.assertTrue(all(self.detail(x['code'])['effective']['google_group']=='fop'for x in filtered['items']))

    def test_08_clarity_csv_8_and_10_columns_preserve_prefix_and_identifiers(self):
        outputs=[]
        for width in [8,10]:
            status,raw=self.request('/api/supplier-edr-export?view=edr_monitoring&mode=filtered&type=ALL&columns='+str(width));self.assertEqual(status,200)
            rows=list(csv.reader(io.StringIO(raw.decode('utf-8-sig'))));self.assertTrue(rows);self.assertTrue(all(len(row)==width for row in rows));outputs.append(rows)
            self.assertTrue(any(row[0]=='00135390'for row in rows[1:]))
        self.assertEqual(outputs[0],[r[:8]for r in outputs[1]])

    def test_09_excel_keeps_type_and_zeroes(self):
        status,raw=self.request('/api/suppliers-registry/export.xlsx?registry_only=1&framework_id=fixture-framework');self.assertEqual(status,200)
        with zipfile.ZipFile(io.BytesIO(raw))as z:
            xml='\n'.join(''.join(ElementTree.fromstring(z.read(n)).itertext())for n in z.namelist()if n.startswith('xl/worksheets/')or n=='xl/sharedStrings.xml')
        self.assertIn('00135390',xml);self.assertTrue('Тип постачальника'in xml or 'Фактичний тип'in xml)

    def test_10_real_integration_route_returns_current_legacy_contract(self):
        if self.target=='sandbox':
            self.assertEqual(self.request('/api/integrations/suppliers/full-registry',role=None,bearer='synthetic-integration-token')[0],503)
            status,value=self.request('/diag/integration-projection')
            self.assertEqual(status,200);self.assertGreater(value['count'],0)
            self.assertIn('00135390',{x['supplier_code']for x in value['items']})
            return
        status,value=self.request('/api/integrations/suppliers/full-registry',role=None,bearer='synthetic-integration-token');self.assertEqual(status,200)
        self.assertIsInstance(value['items'],list);self.assertGreater(value['count'],0)
        bycode={x['supplier_code']:x for x in value['items']};self.assertIn('00135390',bycode)
        self.assertEqual(self.request('/api/integrations/suppliers/full-registry',role=None,bearer='invalid')[0],401)

    def test_11_same_id_primary_change_updates_real_modal_and_profile(self):
        code='00292333';old=self.detail(code);c=sqlite3.connect(self.dbpath);sid,raw=c.execute('SELECT id,raw_json FROM submissions WHERE supplier_code=?',(code,)).fetchone();payload=json.loads(raw);payload['tenderers'][0]['address']['countryCode']='DE';c.execute('UPDATE submissions SET raw_json=?WHERE id=?',(json.dumps(payload),sid));c.commit();c.close()
        changed=self.detail(code);self.assertNotEqual(changed['automatic'],old['automatic']);self.assertEqual(changed,self.expected(code))
        self.assertEqual(self.request('/api/supplier-profile/'+code)[1]['supplier_classification'],changed)

    def test_12_restart_first_profile_does_not_build_global_index(self):
        self.stop();self.start();self.request('/diag/reset-classification-stats?cold=1');status,profile=self.request('/api/supplier-profile/00135390');self.assertEqual(status,200)
        _,stats=self.request('/diag/classification-stats');self.assertEqual(stats['batchCalls'],0);self.assertEqual(stats['classifyCalls'],1);self.assertEqual(stats['classificationGlobalRank'],0)
        self.assertEqual(profile['supplier_classification'],self.expected('00135390'))

    def test_13_preserves_existing_integration_semantics_after_manual_override(self):
        code='00135390'
        def integration():
            if self.target=='sandbox':return self.request('/diag/integration-projection')[1]
            return self.request('/api/integrations/suppliers/full-registry',role=None,bearer='synthetic-integration-token')[1]
        before=integration();before_type={x['supplier_code']:x['entity_type']for x in before['items']}[code]
        csv_before=self.request('/api/supplier-edr-export?type=ALL&columns=8')[1]
        revision=self.detail(code)['effective']['revision'];status,result=self.mutate(code,'set',revision,'individual_entrepreneur');self.assertEqual(status,200)
        self.assertEqual(result['classification']['effective']['subject_type'],'individual_entrepreneur')
        after=integration();after_type={x['supplier_code']:x['entity_type']for x in after['items']}[code]
        if self.target=='production':
            before.pop('generated_at',None);after.pop('generated_at',None);self.assertEqual(after,before)
            self.assertEqual(self.request('/api/supplier-edr-export?type=ALL&columns=8')[1],csv_before);self.assertEqual(after_type,before_type)
        else:self.assertEqual(after_type,'individual_entrepreneur')
        self.assertEqual(self.mutate(code,'cancel',result['classification']['effective']['revision'])[0],200)

if __name__=='__main__':unittest.main(verbosity=2)
