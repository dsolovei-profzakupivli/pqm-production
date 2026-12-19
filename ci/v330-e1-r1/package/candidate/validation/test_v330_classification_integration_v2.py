"""Owner-approved manual priority contract; real HTTP in both isolated modes.

Supersedes only historical test_13's Production projection-invariance expectation.
Primary-source, manager, security, CSV and independent integration fields remain
strictly checked. The known reason-label UI defect is recorded, not corrected.
"""
from contextlib import closing,contextmanager
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
import copy,csv,gc,io,json,os,sqlite3,unittest,urllib.parse
import edr_sync_v2 as edr
import google_reader_cycle as reader
import supplier_classification as automatic
import test_supplier_classification_http as historical_http

ROOT=Path(__file__).resolve().parents[1]
CODE='00135390'
PATH='/api/integrations/suppliers/full-registry'
PRIMARY=('submissions','qualifications','registry_contracts','frameworks',
         'application_fields','supplier_edr_profiles','supplier_managers')
CLASS_FIELDS={'entity_type','effective_subject_type','effective_subject_type_label',
 'subject_nature','target_sheet','google_sheet_group','google_sheet_group_label',
 'classification_source','classification_reason','classification_reason_label',
 'supplier_type_compact','manual_classification','manual_classification_revision'}
HEADERS=['Код ЄДРПОУ','Стара Назва','Старий Статус','Старий ПІБ Керівника',
 'Фактична дата перевірки ЄДР','Статус Prozorro','Дата останньої заявки','УО',
 'Повна назва з ЄДР','Скорочена назва з ЄДР']

@contextmanager
def owned(mode):
    Harness=historical_http.SupplierClassificationHttpTests
    start=Harness.start.__func__
    def observed_start(cls):
        cls.env.update(PQM_ENABLE_GOOGLE='0' if mode=='sandbox' else '1',PQM_SANDBOX_EDR_GOOGLE='1')
        cls.env['PQM_SANDBOX_EDR_REDIRECT_URI']='https://pqm-sandbox.onrender.com/api/google-oauth/callback'
        cls.cmd=[str(ROOT/'validation/v330_classification_fixture_v2.py')
                 if str(x).endswith('classification_http_fixture.py') else x for x in cls.cmd]
        start(cls)
    with patch.dict(os.environ,{'PQM_CLASSIFICATION_TEST_ENVIRONMENT':mode}),patch.object(Harness,'start',classmethod(observed_start)):
        Harness.setUpClass()
        try:yield Harness('test_13_preserves_existing_integration_semantics_after_manual_override')
        except BaseException:
            trace=os.environ.get('PQM_V330_CLASSIFICATION_TRACE')
            if trace:
                Harness.log.flush()
                Path(trace).with_suffix('.'+mode+'.server.log').write_bytes((Harness.data/'server.log').read_bytes())
            raise
        finally:
            gc.collect()
            Harness.tearDownClass()

class ManualPriorityIntegrationV330(unittest.TestCase):
    def ok(self,h,path,**kwargs):
        status,value=h.request(path,**kwargs);self.assertEqual(status,200,(path,status,value));return value

    def primary(self,h):
        with closing(sqlite3.connect(h.dbpath)) as con:
            return {t:sorted(con.execute('SELECT * FROM '+t).fetchall(),key=repr) for t in PRIMARY}

    def projection(self,h):
        return self.ok(h,PATH,role=None,bearer='synthetic-integration-token')

    def csvs(self,h):
        result={}
        for kind in ('ALL','ЮО','ФОП'):
            for width in (8,10):
                raw=self.ok(h,'/api/supplier-edr-export?'+urllib.parse.urlencode({'type':kind,'columns':width}))
                self.assertTrue(raw.startswith(b'\xef\xbb\xbf'))
                rows=list(csv.reader(io.StringIO(raw.decode('utf-8-sig'))))
                self.assertEqual(rows[0],HEADERS[:width]);self.assertTrue(all(len(r)==width for r in rows))
                result[kind,width]=(raw,rows)
            self.assertEqual(result[kind,8][1],[r[:8]for r in result[kind,10][1]])
        return result

    def membership(self,exports,kind):return {r[0]for r in exports[kind,8][1][1:]}

    def routing(self,h,sheet):
        with closing(sqlite3.connect(h.dbpath)) as con:
            con.row_factory=sqlite3.Row
            con.create_function('DIGITS',1,edr.normalize_code,deterministic=True)
            con.create_function('LITERAL_CODE',1,lambda v:str(v or ''),deterministic=True)
            edr.register_verification_sql_functions(con)
            before=con.total_changes
            states=reader.states(con,{CODE});self.assertEqual(states[CODE]['route']['target_sheet'],sheet)
            values=states[CODE]['values'];cells=['']*15;cells[1]=CODE
            for letter,value in values.items():cells[ord(letter)-65]=value
            for selected in ('ЮО','ФОП'):
                source={'sheet':selected,'headers':list(edr.HEADERS),'complete':True,'opposite_complete':True,
                        'opposite_codes':[],'rows':[{'row':2,'values':cells,'url':'synthetic-row'}]}
                row=reader.preview(con,source)['items'][0]
                reasons=[c['reason']for c in row['conflicts']]
                self.assertEqual('Аркуш не відповідає підсумковій класифікації постачальника' in reasons,selected!=sheet)
                self.assertEqual(row['status'],'unchanged' if selected==sheet else 'conflict',row)
            self.assertEqual(con.total_changes,before,'Reader Preview must remain read-only')

    def check_card_and_filters(self,h,subject,group):
        detail=h.detail(CODE)
        self.assertEqual(detail['effective']['subject_type'],subject)
        self.assertEqual(detail['effective']['google_group'],group)
        profile=self.ok(h,'/api/supplier-profile/'+CODE)
        self.assertEqual(profile['supplier_classification'],detail)
        for kind in ('legal_entity','individual_entrepreneur'):
            listing=self.ok(h,'/api/suppliers-registry?size=100&entity_type='+kind)
            codes={x['code']for x in listing['items']}
            self.assertEqual(CODE in codes,kind==subject)

    def security(self,h,revision):
        before=h.detail(CODE)
        body={'operation':'set','expected_revision':revision,'subject_type':'individual_entrepreneur','residency':'UA','confirm_replace':True}
        for role,status in ((None,401),('viewer',403)):
            # Anonymous dispatch rejects before body parsing. An empty body also
            # avoids Windows TCP reset from closing a socket with unread bytes.
            self.assertEqual(h.request('/api/suppliers/'+CODE+'/classification','POST',body if role else None,role=role)[0],status)
        self.assertEqual(h.request('/api/supplier-profile/'+CODE,role=None)[0],401)
        self.assertEqual(h.request(PATH,role=None)[0],401)
        self.assertEqual(h.request(PATH,role=None,bearer='wrong-synthetic-token')[0],401)
        self.assertEqual(h.request(PATH,role='admin')[0],401,'Basic must not replace Bearer')
        self.assertEqual(h.request(PATH,'POST',role=None,bearer='synthetic-integration-token')[0],405)
        self.assertEqual(h.detail(CODE),before,'Denied requests must not change decision/history')

    def test_manual_priority_full_registry_csv_google_and_audit_both_modes(self):
        completed=[];traces=[]
        for mode in ('sandbox','production'):
            with self.subTest(mode=mode),owned(mode) as h:
                if mode=='sandbox':
                    self.assertEqual(h.request(PATH,role=None,bearer='synthetic-integration-token')[0],503)
                    h.stop();h.env['PQM_SANDBOX_SUPPLIER_REGISTRY_TOKEN']='synthetic-integration-token';h.start()
                # Nonempty historical and current manager records prove preservation,
                # while the target's absent current manager exercises the FOP fallback.
                with closing(sqlite3.connect(h.dbpath)) as con:
                    for code,current in ((CODE,0),('12345678',1)):
                        con.execute("INSERT INTO supplier_managers(supplier_code,manager_name,normalized_name,is_current,source,created_at,updated_at)VALUES(?,?,?,?,?,?,?)",
                                    (code,'Історичний Тестовий Керівник','історичний тестовий керівник',current,'synthetic-preservation','2026-12-14','2026-12-14'))
                    con.commit()
                initial=h.detail(CODE);self.assertIsNone(initial['manual']);rev=initial['effective']['revision']
                self.assertEqual(initial['automatic']['subject_type'],'legal_entity')
                primary=self.primary(h);self.assertTrue(all(primary.values()))
                before=self.projection(h);old=next(x for x in before['items']if x['supplier_code']==CODE)
                self.assertEqual(old['entity_type'],'legal_entity');self.assertEqual(old['current_manager_name'],'')
                exports=self.csvs(h);self.assertIn(CODE,self.membership(exports,'ЮО'));self.assertNotIn(CODE,self.membership(exports,'ФОП'))
                google_before=self.ok(h,'/diag/classification-google-observer')
                self.assertTrue(google_before['googleConfigured']);self.assertEqual(google_before['availabilityRequested'],'0' if mode=='sandbox' else '1')
                self.assertEqual(google_before['sandboxReaderAvailable'],'1')
                self.check_card_and_filters(h,'legal_entity','legal_other');self.routing(h,'ЮО');self.security(h,rev)
                status,value=h.mutate(CODE,'set',rev,'individual_entrepreneur');self.assertEqual(status,200,value)
                changed=h.detail(CODE);self.assertEqual(changed,value['classification'])
                self.assertEqual(changed['automatic'],initial['automatic']);self.assertEqual(changed['effective']['revision'],rev+1)
                decision=changed['manual'];self.assertEqual(set(decision),{'subject_type','residency','google_group','revision','changed_by','changed_officer_id','changed_officer_name','changed_at'})
                for k,v in {'subject_type':'individual_entrepreneur','residency':'UA','google_group':'fop','revision':rev+1,
                            'changed_by':'fixture.admin','changed_officer_id':32999,'changed_officer_name':'ТЕСТОВА УО'}.items():self.assertEqual(decision[k],v)
                self.assertIsNotNone(datetime.fromisoformat(decision['changed_at']).tzinfo)
                event=changed['history'][0];self.assertEqual(event['action'],'set');self.assertEqual(event['revision'],rev+1)
                self.assertEqual(event['new_value'],decision);self.assertEqual(event['old_value']['subject_type'],'legal_entity')
                for key in ('changed_by','changed_officer_id','changed_officer_name','changed_at'):self.assertEqual(event[key],decision[key])
                after=self.projection(h);new=next(x for x in after['items']if x['supplier_code']==CODE)
                expected={'entity_type':'individual_entrepreneur','effective_subject_type':'individual_entrepreneur','effective_subject_type_label':'ФОП',
                  'subject_nature':'fop','target_sheet':'ФОП','google_sheet_group':'fop','google_sheet_group_label':'ФОП',
                  'classification_source':'manual','classification_reason':'manual_classification_confirmed',
                  'supplier_type_compact':'ФОП · UA','manual_classification':decision,'manual_classification_revision':rev+1,
                  'current_manager_name':'СИНТЕТИЧНИЙ ПОСТАЧАЛЬНИК 0'}
                for key,value in expected.items():self.assertEqual(new[key],value,(key,new[key]))
                self.assertEqual(new['classification_status'],'resolved');self.assertTrue(new['append_allowed'])
                # Exact independent-field comparison; no blanket relaxation of API equality.
                allowed=CLASS_FIELDS|{'current_manager_name'}
                self.assertEqual({k:v for k,v in new.items()if k not in allowed},{k:v for k,v in old.items()if k not in allowed})
                old_all=copy.deepcopy(before);new_all=copy.deepcopy(after)
                for payload in (old_all,new_all):
                    payload.pop('generated_at',None)
                    payload['items']=[x for x in payload['items']if x['supplier_code']!=CODE]
                self.assertEqual(new_all,old_all)
                new_exports=self.csvs(h)
                for width in (8,10):self.assertEqual(exports['ALL',width][0],new_exports['ALL',width][0])
                for kind in ('ЮО','ФОП'):
                    wanted=self.membership(exports,kind)-{CODE} if kind=='ЮО' else self.membership(exports,kind)|{CODE}
                    self.assertEqual(self.membership(new_exports,kind),wanted)
                    for width in (8,10):
                        self.assertEqual([r for r in exports[kind,width][1]if r[0]!=CODE],
                                         [r for r in new_exports[kind,width][1]if r[0]!=CODE])
                self.check_card_and_filters(h,'individual_entrepreneur','fop');self.routing(h,'ФОП')
                self.assertEqual(self.primary(h),primary)
                self.security(h,rev+1)
                self.assertEqual(h.mutate(CODE,'set',rev,'legal_entity')[0],409)
                self.assertEqual(h.detail(CODE),changed,'Stale revision must preserve decision and history')
                status,value=h.mutate(CODE,'cancel',rev+1);self.assertEqual(status,200,value)
                restored=h.detail(CODE);self.assertEqual(restored,value['classification'])
                self.assertIsNone(restored['manual']);self.assertEqual(restored['automatic'],initial['automatic'])
                self.assertEqual(restored['effective'],{**initial['effective'],'revision':rev+2})
                self.assertEqual(restored['history'][1:],changed['history'])
                cancel=restored['history'][0];self.assertEqual(cancel['action'],'cancel');self.assertEqual(cancel['revision'],rev+2)
                self.assertEqual(cancel['old_value'],decision);self.assertEqual(cancel['new_value'],{})
                for key in ('changed_by','changed_officer_id','changed_officer_name'):self.assertEqual(cancel[key],decision[key])
                self.assertIsNotNone(datetime.fromisoformat(cancel['changed_at']).tzinfo)
                final=self.projection(h);expected_final=copy.deepcopy(before)
                for payload in (final,expected_final):payload.pop('generated_at',None)
                next(x for x in expected_final['items']if x['supplier_code']==CODE)['manual_classification_revision']=rev+2
                self.assertEqual(final,expected_final)
                self.assertEqual(self.csvs(h),exports);self.check_card_and_filters(h,'legal_entity','legal_other');self.routing(h,'ЮО')
                self.assertEqual(self.primary(h),primary)
                self.assertEqual(self.ok(h,'/diag/classification-google-observer'),google_before)
                self.assertEqual(google_before['calls'],[],'No Google row move/read/write during classification')
                traces.append({'mode':mode,'primaryTablesUnchanged':list(PRIMARY),'managerRows':len(primary['supplier_managers']),
                    'publicBearerRoute':PATH,'missingSandboxToken503Verified':mode=='sandbox','before':old,'after':new,
                    'csvWidths':[8,10],'csvAllBytesUnchanged':True,'filteredMembershipChanged':True,
                    'readerSheetSequence':['ЮО','ФОП','ЮО'],'googleBoundaryCalls':[],
                    'manualHistory':restored['history'],'knownNoncriticalUiLabel':new['classification_reason_label']})
                completed.append(mode)
        self.assertEqual(completed,['sandbox','production'])
        output=os.environ.get('PQM_V330_CLASSIFICATION_TRACE')
        if output:Path(output).write_text(json.dumps({'status':'PASS','completedModes':completed,'cases':traces},ensure_ascii=False,indent=2),encoding='utf-8')
