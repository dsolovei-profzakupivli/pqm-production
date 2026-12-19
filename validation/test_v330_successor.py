"""V33 successor business contract: actual HTTP + owned synthetic SQLite only."""
import json, sqlite3, unittest, urllib.request, urllib.error
from pathlib import Path
import v330_fixture as f
import nazk_v33 as v
import nazk_workflow as w
S=f.server; O=S.operational_tasks
CODE='00123456'; OLD='Іваненко Іван Іванович'; NEW='Петренко Петро Петрович'
DOC={'id':'certificate','url':'https://example.invalid/certificate','title':'Довідка НАЗК'}
(f.TEMP/'declension_overrides.csv').write_bytes((f.ROOT/'config/declension_overrides.csv').read_bytes())


class Successor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base=f.memory();cls.service,cls.thread,cls.url=f.http_service()

    @classmethod
    def tearDownClass(cls):
        cls.service.shutdown();cls.service.server_close();cls.thread.join(10);cls.base.close();f.cleanup()

    def setUp(self):
        with sqlite3.connect(str(S.DB_PATH)) as con:self.base.backup(con)
        self.cookie=''
        self.assertEqual(self.http('/api/login',{'username':'v330.admin','password':'LocalV330FixtureOnly!'})[0],200)

    def http(self,path,payload=None,method=None):
        req=urllib.request.Request(self.url+path,data=json.dumps(payload).encode() if payload is not None else None,
            method=method or ('POST' if payload is not None else 'GET'),headers={'Content-Type':'application/json','Cookie':self.cookie})
        try:
            with urllib.request.urlopen(req,timeout=20) as response:
                if path=='/api/login':self.cookie=response.headers['Set-Cookie'].split(';')[0]
                return response.status,json.load(response)
        except urllib.error.HTTPError as exc:return exc.code,json.load(exc)

    def fact(self,con,source,date='2025-01-01',person=OLD):
        con.execute("INSERT INTO nazk_registry(source_id,full_name,sentence_date,punishment_start,court_case_number,decision_url,raw_json)VALUES(?,?,?,'2025-12-01',?,?,'{}')",(source,person,date,'case-'+source,'https://example.invalid/court/'+source))

    def seed(self,*,code=CODE,count=1,identity='1234567890',active=True,current=True,sheet='ЮО'):
        with S.db() as con:
            f.seed(con,code,sheet,commit=False)
            con.execute('UPDATE submissions SET qualification_id=?,documents_json=? WHERE supplier_code=?',('q-'+code,json.dumps([DOC]),code))
            con.execute("INSERT INTO application_fields(submission_id,manager_name)VALUES(?,?)",('v330-'+code,OLD))
            con.execute("INSERT INTO qualifications(id,framework_id,submission_id,status,raw_json,synced_at)VALUES(?,'v330',?,?,'{}','2026-12-17')",('q-'+code,'v330-'+code,'active' if active else 'pending'))
            if active:con.execute("INSERT INTO registry_contracts(id,framework_id,qualification_id,supplier_code,status,raw_json,synced_at)VALUES(?,'v330',?,?,'active','{}','2026-12-17')",('rc-'+code,'q-'+code,code))
            if current:
                S.establish_current_supplier_manager(con,code,OLD,observed_at='2026-12-15T12:00:00+02:00',literal_code=True)
                con.execute('UPDATE supplier_managers SET manager_tax_id=?,manager_tax_id_verified_at=?,manager_tax_id_verified_by=? WHERE supplier_code=?',(identity,'2026-12-15','v330.admin',code))
            for i in range(count):self.fact(con,str(i),f'2025-01-{i+1:02}')
            if current:v.reconcile(con,code)
        return self.tasks(code)

    def tasks(self,code=CODE):
        with S.db() as con:return [dict(r) for r in con.execute('SELECT * FROM operational_tasks WHERE supplier_code=? ORDER BY created_at,id',(code,))]

    def card(self,tid=None,code=CODE):
        tid=tid or next(t['id'] for t in self.tasks(code) if t['status'] not in ('completed','cancelled'))
        status,data=self.http('/api/operational-tasks/'+tid);self.assertEqual(status,200,data);return data

    def proof(self,*,date='2025-02-01',kind='certificate',ids=(),missing=False,tid=None,code=CODE):
        item=self.card(tid,code)
        return self.http('/api/operational-tasks/'+item['id']+'/responses',{
            'source':'nazk','information_result':'refutes','proof_kind':kind,'certificate_date':date,
            'reference_url':DOC['url'],'comment':'Досліджено документальні відомості щодо особи',
            'record_ids':list(ids),'approve_missing_date':missing,'expected_version':item['version'],
            'record_fingerprints':{r['source_id']:r['fact_fingerprint'] for r in item['nazk_records']}})

    def pending(self):
        with S.db() as con:
            con.execute("INSERT INTO submissions(id,framework_id,supplier_code,qualification_id,documents_json,raw_json,synced_at)VALUES('pending','v330',?,'q-pending',?,'{}','2026-12-17')",(CODE,json.dumps([DOC])))
            con.execute("INSERT INTO qualifications(id,framework_id,submission_id,status,raw_json,synced_at)VALUES('q-pending','v330','pending','pending','{}','2026-12-17')")
            con.execute("INSERT INTO application_fields(submission_id,manager_name)VALUES('pending',?)",(OLD,))

    def test_primary_ten_records_one_task_and_links(self):
        self.seed(count=10);item=self.card()
        self.assertEqual(len(self.tasks()),1);self.assertEqual(len(item['nazk_records']),10)
        self.assertTrue(all(r['decision_url'] for r in item['nazk_records']))

    def test_strict_date_and_partial_then_combined_documentary_coverage(self):
        self.seed(count=10)
        status,item=self.proof(date='2025-01-05');self.assertEqual(status,200,item)
        self.assertNotEqual(item['status'],'completed')
        status,item=self.proof(kind='person_mismatch',ids=[str(i) for i in range(4,10)])
        self.assertEqual(status,200,item);self.assertEqual(item['status'],'completed')

    def test_equal_date_is_not_coverage(self):
        self.seed();status,item=self.proof(date='2025-01-01')
        self.assertEqual(status,200,item);self.assertNotEqual(item['status'],'completed')

    def test_earlier_date_does_not_close(self):
        self.seed();status,item=self.proof(date='2024-12-31')
        self.assertEqual(status,200,item);self.assertNotEqual(item['status'],'completed')

    def test_no_certificate_universal_requirement_for_other_documents(self):
        self.seed();status,item=self.proof(date='',kind='person_mismatch',ids=['0'])
        self.assertEqual(status,200,item);self.assertEqual(item['status'],'completed')

    def test_result_only_refutation_rejected(self):
        self.seed();item=self.card();status,data=self.http('/api/operational-tasks/'+item['id']+'/nazk-result',{'result':'refuted'})
        self.assertEqual(status,400,data);self.assertNotEqual(self.tasks()[0]['status'],'completed')

    def test_completion_holds_write_lease_while_validating_coverage(self):
        self.seed();tid=self.card()['id']
        with S.db() as con:
            with self.assertRaises(ValueError):O.set_nazk_result(con,tid,'refuted','v330.admin')
            self.assertTrue(con.in_transaction)
            other=sqlite3.connect(S.DB_PATH,timeout=.02)
            try:
                with self.assertRaises(sqlite3.OperationalError):other.execute('BEGIN IMMEDIATE')
            finally:other.rollback();other.close()
            con.rollback()

    def test_missing_date_requires_explicit_scoped_approval(self):
        self.seed()
        with S.db() as con:con.execute("UPDATE nazk_registry SET sentence_date='' WHERE source_id='0'");v.reconcile(con,CODE)
        status,item=self.proof();self.assertEqual(status,200,item);self.assertNotEqual(item['status'],'completed')
        status,item=self.proof(ids=['0'],missing=True);self.assertEqual(status,200,item);self.assertEqual(item['status'],'completed')

    def test_missing_approval_not_transferred_to_other_record(self):
        self.seed()
        with S.db() as con:con.execute("UPDATE nazk_registry SET sentence_date='' WHERE source_id='0'");v.reconcile(con,CODE)
        self.assertEqual(self.proof(ids=['0'],missing=True)[0],200)
        with S.db() as con:self.fact(con,'another','');v.reconcile(con,CODE)
        self.assertEqual(len([t for t in self.tasks() if t['status'] not in ('completed','cancelled')]),1)

    def test_new_older_id_covered_no_new_task(self):
        self.seed();self.assertEqual(self.proof()[1]['status'],'completed')
        with S.db() as con:self.fact(con,'new-covered','2025-01-15');v.reconcile(con,CODE)
        self.assertEqual(len(self.tasks()),1)

    def test_new_cycle_only_uncovered_and_no_key_collision(self):
        self.seed();self.proof()
        for source in ('Z-later','0-later'):
            with S.db() as con:self.fact(con,source,'2025-03-01');v.reconcile(con,CODE)
        item=self.card();self.assertEqual({r['source_id'] for r in item['nazk_records']},{'0-later','Z-later'})
        with S.db() as con:
            for _ in range(3):v.reconcile(con,CODE)
        self.assertEqual(len(self.tasks()),2)

    def test_open_task_absorbs_new_uncovered_fact(self):
        self.seed();tid=self.card()['id']
        with S.db() as con:self.fact(con,'new','2025-03-01');v.reconcile(con,CODE)
        self.assertEqual(len(self.tasks()),1);self.assertEqual({r['source_id'] for r in self.card(tid)['nazk_records']},{'0','new'})

    def test_same_source_material_change_reevaluated_and_history_frozen(self):
        self.seed();self.proof();old=self.tasks()[0];oldcard=self.card(old['id'])
        with S.db() as con:con.execute("UPDATE nazk_registry SET sentence_date='2025-03-01' WHERE source_id='0'");v.reconcile(con,CODE)
        self.assertEqual(len(self.tasks()),2);self.assertEqual(self.tasks()[0],old)
        self.assertEqual(self.card(old['id'])['nazk_records'],oldcard['nazk_records'])

    def test_stale_record_specific_approval_rejected(self):
        self.seed();card=self.card()
        with S.db() as con:con.execute("UPDATE nazk_registry SET court_case_number='changed' WHERE source_id='0'")
        status,data=self.http('/api/operational-tasks/'+card['id']+'/responses',{
            'source':'nazk','information_result':'refutes','proof_kind':'person_mismatch','reference_url':DOC['url'],
            'comment':'document reviewed','expected_version':card['version'],'record_ids':['0'],
            'record_fingerprints':{'0':card['nazk_records'][0]['fact_fingerprint']}})
        self.assertEqual(status,400,data)

    def test_pending_name_edit_clear_and_tax_do_not_change_current(self):
        self.seed();self.pending();before=self.tasks()
        for value in (NEW,'',OLD,NEW):
            status,data=self.http('/api/applications/pending',{'manager_name':value},'PATCH');self.assertEqual(status,200,data)
        status,data=self.http('/api/applications/pending/nazk-control',{'action':'save_manager_tax_id','manager_tax_id':'0987654321'},'PATCH')
        self.assertEqual(status,200,data)
        with S.db() as con:
            self.assertEqual(v.manager(con,CODE)['manager_name'],OLD)
            self.assertEqual(con.execute('SELECT COUNT(*) FROM supplier_managers').fetchone()[0],1)
        self.assertEqual(self.tasks(),before)

    def test_final_decision_arriving_before_edit_lease_blocks_stale_pending_edit(self):
        self.seed();self.pending();original=S.db;triggered=[];errors=[]
        def instrumented():
            con=original()
            def trace(sql):
                if sql=='BEGIN IMMEDIATE' and not triggered:
                    triggered.append(True)
                    try:
                        with sqlite3.connect(S.DB_PATH,timeout=1) as other:
                            other.execute("UPDATE qualifications SET status='active' WHERE id='q-pending'")
                    except Exception as exc:errors.append(str(exc))
            con.set_trace_callback(trace);return con
        S.db=instrumented
        try:status,data=self.http('/api/applications/pending',{'manager_name':NEW},'PATCH')
        finally:S.db=original
        self.assertTrue(triggered);self.assertFalse(errors,errors);self.assertEqual(status,409,data)
        with S.db() as con:
            self.assertEqual(con.execute("SELECT manager_name FROM application_fields WHERE submission_id='pending'").fetchone()[0],OLD)

    def test_decided_active_unsuccessful_same_adoption_and_no_date_substitution(self):
        self.seed();self.pending()
        for outcome in ('active','unsuccessful'):
            with self.subTest(outcome=outcome):
                with S.db() as con:
                    v.observe_application(con,'pending',NEW,'v330.admin','2026-12-16T14:00:00+02:00')
                    con.execute("UPDATE application_fields SET manager_name=? WHERE submission_id='pending'",(NEW,))
                    con.execute("UPDATE qualifications SET status=? WHERE id='q-pending'",(outcome,))
                    v.adopt_application(con,'pending',S.sync_current_supplier_manager)
                    current=v.manager(con,CODE)
                    self.assertEqual(current['manager_name'],NEW);self.assertEqual(current['valid_from'],'2026-12-16T14:00:00+02:00')

    def test_stale_application_preserves_newer_google(self):
        self.seed();self.pending()
        with S.db() as con:
            v.observe_application(con,'pending',NEW,'v330.admin','2026-12-14T14:00:00+02:00')
            con.execute("UPDATE application_fields SET manager_name=? WHERE submission_id='pending'",(NEW,))
            con.execute("UPDATE qualifications SET status='unsuccessful' WHERE id='q-pending'")
            v.adopt_application(con,'pending',S.sync_current_supplier_manager)
            self.assertEqual(v.manager(con,CODE)['manager_name'],OLD)

    def test_real_prozorro_ingestion_applies_both_decisions_once(self):
        for outcome in ('active','unsuccessful'):
            with self.subTest(outcome=outcome):
                self.setUp();self.seed();self.pending()
                self.assertEqual(self.http('/api/applications/pending',{'manager_name':NEW},'PATCH')[0],200)
                with S.db() as con:self.fact(con,'new-person','2025-01-01',NEW)
                framework={'id':'v330','prettyID':'UA-F-SYNTHETIC','status':'active','procuringEntity':{'identifier':{'id':S.ORGANIZER_EDRPOU}}}
                submission={'id':'pending','qualificationID':'q-pending','datePublished':'2026-12-17','tenderers':[{'identifier':{'id':CODE},'name':'Synthetic'}],'documents':[DOC]}
                qualification={'id':'q-pending','submissionID':'pending','status':outcome,'dateModified':'2026-12-17T23:59:00+02:00'}
                previous=(S.scoped_pages,S.enqueue_contract_experience_search)
                S.scoped_pages=lambda fid,kind,offset=None:iter([[submission] if kind=='submissions' else [qualification]])
                S.enqueue_contract_experience_search=lambda *args:None
                try:
                    S.sync_one_framework('v330',framework);S.sync_one_framework('v330',framework)
                finally:S.scoped_pages,S.enqueue_contract_experience_search=previous
                with S.db() as con:
                    current=v.manager(con,CODE)
                    diagnostic={table:[dict(r) for r in con.execute('SELECT * FROM '+table)] for table in ('application_manager_observations_v33','application_manager_adoptions_v33','application_fields')}
                    self.assertEqual(current['manager_name'],NEW,diagnostic)
                    self.assertNotEqual(current['valid_from'],qualification['dateModified'])
                    self.assertEqual(con.execute('SELECT COUNT(*) FROM supplier_managers').fetchone()[0],2)
                self.assertEqual(len([t for t in self.tasks() if t['status'] not in ('completed','cancelled')]),1)

    def test_verified_pair_can_cover_another_supplier_but_other_tax_cannot(self):
        self.seed();self.proof()
        self.seed(code='00123457',current=False,count=0)
        with S.db() as con:S.sync_current_supplier_manager(con,'00123457',OLD,source='Підтверджено УО',person_tax_id='1234567890')
        self.assertEqual(self.tasks('00123457'),[])
        self.seed(code='00123458',current=False,count=0)
        with S.db() as con:S.sync_current_supplier_manager(con,'00123458',OLD,source='Підтверджено УО',person_tax_id='0987654321')
        self.assertEqual(len(self.tasks('00123458')),1)

    def test_first_manager_active_supplier_runs_nazk(self):
        self.seed(current=False)
        with S.db() as con:S.establish_current_supplier_manager(con,CODE,OLD,literal_code=True)
        self.assertEqual(len(self.tasks()),1)

    def test_same_name_different_verified_tax_is_new_person(self):
        self.seed();item=self.card()
        status,data=self.http('/api/operational-tasks/'+item['id']+'/manager-tax-id',{
            'manager_tax_id':'0987654321','expected_manager_id':item['current_manager']['id'],
            'expected_version':item['version'],'expected_tax_id':'1234567890','reason':'УО встановила іншу фізичну особу за документами','identity_verified':True})
        self.assertEqual(status,200,data);self.assertEqual(data['resolution_code'],'manager_changed')
        with S.db() as con:self.assertEqual(con.execute('SELECT COUNT(*) FROM supplier_managers').fetchone()[0],2)

    def test_return_known_person_reuses_proof_only_with_verified_pair(self):
        self.seed();self.proof()
        with S.db() as con:
            S.sync_current_supplier_manager(con,CODE,NEW,source='Підтверджено УО',person_tax_id='0987654321')
            S.sync_current_supplier_manager(con,CODE,OLD,source='Підтверджено УО',person_tax_id='1234567890')
        self.assertEqual(len(self.tasks()),1)

    def test_unknown_tax_no_transfer_to_another_history_row(self):
        self.seed(identity='');self.proof()
        with S.db() as con:
            S.sync_current_supplier_manager(con,CODE,NEW,source='Підтверджено УО')
            S.sync_current_supplier_manager(con,CODE,OLD,source='Підтверджено УО')
        self.assertEqual(len(self.tasks()),2)

    def test_return_identity_verification_reconciles_existing_task(self):
        self.seed();self.proof()
        with S.db() as con:
            S.sync_current_supplier_manager(con,CODE,NEW,source='Підтверджено УО',person_tax_id='0987654321')
            S.sync_current_supplier_manager(con,CODE,OLD,source='Підтверджено УО')
        item=self.card()
        status,data=self.http('/api/operational-tasks/'+item['id']+'/manager-tax-id',{
            'manager_tax_id':'1234567890','unknown':False,'expected_manager_id':item['current_manager']['id'],
            'expected_version':item['version'],'expected_tax_id':'','expected_manager_tax_id':'','source':'Документально перевірено УО'})
        self.assertEqual(status,200,data);self.assertEqual(data['status'],'completed')

    def test_four_match_combinations_old_task_cancelled_independently(self):
        for old_match in (False,True):
            for new_match in (False,True):
                with self.subTest(old=old_match,new=new_match):
                    self.setUp();self.seed(count=int(old_match))
                    with S.db() as con:
                        if new_match:self.fact(con,'new','2025-03-01',NEW)
                        S.sync_current_supplier_manager(con,CODE,NEW,source='Підтверджено УО')
                    tasks=self.tasks();self.assertEqual(sum(t['status'] not in ('completed','cancelled') for t in tasks),int(new_match))
                    if old_match:self.assertTrue(any(t['resolution_code']=='manager_changed' for t in tasks))

    def test_fop_same_shared_person_rules(self):
        self.seed(code='1234567890',sheet='ФОП',count=2)
        self.assertEqual(len(self.card(code='1234567890')['nazk_records']),2)
        self.assertEqual(self.proof(code='1234567890')[1]['status'],'completed')

    def test_summary_zero_does_not_hide_effective_active_qualification(self):
        self.seed(count=0)
        with S.db() as con:
            self.fact(con,'new');con.execute('DELETE FROM supplier_registry_summary');v.reconcile(con,CODE)
        self.assertEqual(len(self.tasks()),1)

    def test_literal_person_and_activity_lookup_do_not_merge_similar_keys(self):
        self.seed(code='passport:AA7');self.seed(code='7',count=0)
        item=self.card(code='passport:AA7')
        with S.db() as con:self.assertEqual(item['current_manager']['id'],v.manager(con,'passport:AA7')['id'])
        self.assertEqual(item['effective_active_count'],1)

    def test_microsecond_manual_observation_is_protected_in_preview(self):
        self.seed()
        with S.db() as con:
            con.execute("UPDATE supplier_managers SET updated_at='2026-12-17T12:00:00.123456+02:00',source='Підтверджено УО' WHERE is_current=1")
            preview=f.reader.preview(con,f.source(f.cells(D=NEW,I='2026-12-16T12:00:00+02:00')))
            self.assertEqual(preview['items'][0]['status'],'conflict')

    def test_no_active_qualifications_no_task(self):
        self.seed(active=False);self.assertEqual(self.tasks(),[])

    def test_qualification_certificate_reused_but_new_application_guard_independent(self):
        self.seed();self.pending()
        status,data=self.http('/api/applications/pending',{'compliance_status':'approved'},'PATCH');self.assertEqual(status,409,data)
        status,data=self.http('/api/applications/pending/nazk-control',{'action':'complete_refuted',
            'selected_document_id':DOC['id'],'selected_document_url':DOC['url'],'evidence_date':'2025-02-01',
            'manager_tax_id':'1234567890'},'PATCH');self.assertEqual(status,200,data)
        with S.db() as con:v.reconcile(con,CODE)
        self.assertEqual(self.tasks()[0]['status'],'completed')
        # Another pending application cannot inherit the previous application control.
        with S.db() as con:
            con.execute("INSERT INTO submissions(id,framework_id,supplier_code,raw_json,synced_at)VALUES('other-pending','v330',?,'{}','2026-12-17')",(CODE,))
            con.execute("INSERT INTO application_fields(submission_id,manager_name)VALUES('other-pending',?)",(OLD,))
        status,data=self.http('/api/applications/other-pending',{'compliance_status':'approved'},'PATCH');self.assertEqual(status,409,data)

    def test_supplier_route_same_coverage_validation(self):
        self.seed();check=self.card()['nazk_check_id']
        status,data=self.http('/api/suppliers/'+CODE+'/nazk-check',{'action':'request_sent','check_id':check},'PATCH');self.assertEqual(status,200,data)
        status,data=self.http('/api/suppliers/'+CODE+'/nazk-check',{'action':'complete','check_id':check,'result':'refuted',
            'proof_kind':'certificate','evidence_date':'2025-01-01','document_url':DOC['url']},'PATCH');self.assertEqual(status,400,data)

    def test_confirmed_lifecycle_not_replaced_by_refutation(self):
        self.seed();item=self.card()
        status,data=self.http('/api/operational-tasks/'+item['id']+'/nazk-result',{'result':'confirmed'});self.assertEqual(status,200,data)
        with S.db() as con:
            for _ in range(2):v.reconcile(con,CODE)
        self.assertEqual(len(self.tasks()),1);self.assertEqual(self.tasks()[0]['status'],'ready_for_document')

    def test_savepoint_rollback_includes_identity_tasks_proofs(self):
        self.seed();before=self.tasks()
        with S.db() as con:
            con.execute('SAVEPOINT scenario')
            S.sync_current_supplier_manager(con,CODE,NEW,source='Підтверджено УО')
            con.execute('ROLLBACK TO scenario');con.execute('RELEASE scenario')
            self.assertEqual(v.manager(con,CODE)['manager_name'],OLD)
        self.assertEqual(self.tasks(),before)

    def test_multiple_materializations_no_typeerror_or_duplicates(self):
        self.seed();self.seed(code='00123457',count=0)
        with S.db() as con:
            O.materialize_nazk_tasks(con)
            O.materialize_nazk_tasks(con)
        self.assertEqual(len(self.tasks())+len(self.tasks('00123457')),2)


if __name__=='__main__':unittest.main(verbosity=2)
