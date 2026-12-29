"""REG12 person-wide committed transitions and existing document-bound identity."""
import json,unittest
from unittest.mock import patch
from pathlib import Path
S=T=F=BASE=None
PERSON='Марченко Сергій Миколайович';TAX='1122334455';IDS=('125961','335325','37930')
def configure(server,case,fixture,base):
    global S,T,F,BASE
    S,T,F,BASE=server,case,fixture,base
    assert Path(S.DB_PATH).resolve().is_relative_to(Path(F.TEMP).resolve())

def refresh_owned_registry(case,mode):
    import test_v331r2_current as current
    parts=PERSON.split();raw=json.dumps([{'id':sid,'indLastNameOnOffenseMoment':parts[0],
        'indFirstNameOnOffenseMoment':parts[1],'indPatronymicOnOffenseMoment':parts[2],
        'sentenceDate':'2026-11-20','punishmentStart':'2025-12-01','courtCaseNumber':'case-'+sid,
        'decisionUrl':'https://example.invalid/court/'+sid}for sid in IDS],ensure_ascii=False).encode()
    target=S.sandbox_runtime if mode=='sandbox'else current.old_notice.refs
    with patch.object(target,'fetch_nazk_bytes'if mode=='sandbox'else'_fetch',lambda *args:raw):
        status,started=T.http('/api/nazk-registry/refresh',{'confirmed':True});case.assertEqual(status,202,started)
        result=T.wait_job();case.assertEqual(result['status'],'ok',result)
    with S.db()as con:
        case.assertEqual(con.execute('SELECT COUNT(*)FROM nazk_registry').fetchone()[0],3)
        return {'job':result,'scheduler':dict(con.execute("SELECT *FROM scheduler_job_state WHERE job_key='nazk_registry'").fetchone())}

class PersonWide(unittest.TestCase):
    def setUp(self):
        assert S is not None
        old=BASE.OLD;BASE.OLD=PERSON;self.addCleanup(setattr,BASE,'OLD',old);T.setUp()

    def seed(self,pair='fop-legal',partial=False,target_identity='same',registry=True):
        source_kind,target_kind=pair.split('-');source='1122334455'if source_kind=='fop'else'00123456';target='1122334455'if target_kind=='fop'else'38602052'
        if registry:
            with S.db()as con:
                for i,sid in enumerate(IDS):T.fact(con,sid,'2026-12-01'if partial and i==2 else'2026-11-20',PERSON)
        for code,kind,is_target in[(source,source_kind,False),(target,target_kind,True)]:
            ident=''if kind=='fop'else('2233445566'if is_target and target_identity=='different'else TAX)
            T.seed(code=code,count=0,identity=ident,sheet='ФОП'if kind=='fop'else'ЮО')
            with S.db()as con:
                con.execute('UPDATE supplier_edr_profiles SET manager_name=?,source_sheet=?WHERE supplier_code=?',(PERSON,'ФОП'if kind=='fop'else'ЮО',code))
                if kind=='fop':
                    con.execute("UPDATE supplier_managers SET manager_tax_id_verified_at='',manager_tax_id_verified_by=''WHERE supplier_code=?",(code,))
                    self.assertEqual(S.nazk_v33.trusted_person_tax(con,S.nazk_v33.manager(con,code)),TAX)
                if is_target and target_identity=='unverified':con.execute("UPDATE supplier_managers SET manager_tax_id_verified_at='',manager_tax_id_verified_by=''WHERE supplier_code=?",(code,))
        return T.card(code=source),T.card(code=target)

    def data(self,item,result='refutes'):
        return {'information_source':'certificate'if result=='refutes'else'other','information_result':result,'source':'nazk','certificate_date':'2026-11-25','response_date':'2026-11-25','incoming_number':'OWN-person-proof','reference_url':'https://example.invalid/own-person-proof','document_reference':'Власна довідка НАЗК','summary':'Власне документальне підтвердження','comment':'Власний контроль особи','record_ids':[],'supporting_documents':[],'document_verified':True,'identity_verified':True,'expected_version':item['version'],'expected_manager_id':item['current_manager']['id'],'expected_tax_id':item['nazk_current_state']['person_tax_id']or'','expected_manager_tax_id':item['identity_edit_context']['manager_value']or'','record_fingerprints':{r['source_id']:r['fact_fingerprint']for r in item['nazk_records']}}

    def add(self,item,result='refutes'):
        code,saved=T.http('/api/operational-tasks/'+item['id']+'/responses',self.data(item,result));self.assertEqual(code,200,saved);return saved

    def complete(self,item):
        code,done=T.http('/api/operational-tasks/'+item['id']+'/nazk-result',{'result':'refuted'});self.assertEqual(code,200,done);return done

    def test_P01_fop_legal_and_legal_pairs_cancel_related_not_origin(self):
        for pair in('fop-legal','legal-fop','legal-legal'):
            with self.subTest(pair=pair):
                T.setUp();source,target=self.seed(pair);saved=self.add(source);other=T.card(target['id'])
                self.assertNotIn(saved['status'],('completed','cancelled'));self.assertEqual(other['status'],'cancelled');self.assertEqual(saved['save_result']['reconciliation']['cancelled'],[target['id']])
                with S.db()as con:
                    coverage=S.nazk_v33.coverage(con,target['supplier_code'],S.nazk_v33.manager(con,target['supplier_code']),S.nazk_v33.matches(con,PERSON));self.assertEqual(set(coverage),set(IDS));self.assertTrue(all(coverage.values()))
                self.assertEqual(set(other['source_context']['historical_coverage']['records']),set(IDS));done=self.complete(source);self.assertEqual(done['status'],'completed');self.assertEqual(T.card(target['id'])['status'],'cancelled')
                with S.db()as con:
                    self.assertEqual(con.execute('SELECT COUNT(*)FROM operational_tasks').fetchone()[0],2)
                    self.assertEqual(con.execute('SELECT COUNT(*)FROM supplier_nazk_check_evidence WHERE check_id=?',(target['nazk_check_id'],)).fetchone()[0],0)
                    self.assertEqual(con.execute("SELECT COUNT(*)FROM operational_task_events WHERE task_id=?AND event_type='covered_by_historical_evidence'",(target['id'],)).fetchone()[0],1)

    def test_P02_partial_coverage_or_untrusted_identity_does_not_cancel(self):
        for partial,identity in[(True,'same'),(False,'different'),(False,'unverified')]:
            with self.subTest(partial=partial,identity=identity):
                T.setUp();source,target=self.seed(partial=partial,target_identity=identity);self.add(source);self.assertNotIn(T.card(target['id'])['status'],('completed','cancelled'))
                if partial:self.assertEqual(T.http('/api/operational-tasks/'+source['id']+'/nazk-result',{'result':'refuted'})[0],400)

    def test_P03_target_manual_review_remains_protected(self):
        source,target=self.seed();self.add(target,'neutral');saved=self.add(source);other=T.card(target['id']);self.assertNotIn(other['status'],('completed','cancelled'));self.assertTrue(all(other['nazk_record_coverage'].values()))
        reasons=saved['save_result']['reconciliation']['remaining'];self.assertTrue(any(r['reason']=='explicit_completion_required'for r in reasons))
        self.complete(source);self.assertNotIn(T.card(target['id'])['status'],('completed','cancelled'))

    def test_P04_document_bound_historical_fop_identity_not_requested_again(self):
        source,target=self.seed();self.add(source);done=self.complete(source);doc=done['responses'][0];self.assertEqual(doc['canonical_edit_context']['person_tax_id'],'')
        bound=doc['canonical_edit_context']['historical_identity'];self.assertTrue(bound['confirmed']);self.assertEqual(bound['value'],TAX)
        with S.db()as con:
            raw=dict(con.execute('SELECT *FROM supplier_managers WHERE id=?',(source['current_manager']['id'],)).fetchone());self.assertEqual(raw['manager_tax_id'],'');self.assertFalse(raw['manager_tax_id_verified_at']);self.assertFalse(raw['manager_tax_id_verified_by'])
            historical=dict(con.execute('SELECT *FROM supplier_nazk_checks WHERE id=?',(source['nazk_check_id'],)).fetchone())
        p=self.data(done);p.update(expected_manager_id=doc['canonical_edit_context']['manager_id'],expected_tax_id='',expected_manager_tax_id='',canonical_root_key=doc['canonical_root_key'],canonical_version=doc['canonical_version'])
        url='/api/operational-tasks/'+source['id']+'/responses/'+doc['canonical_root_key'].replace(':','');code,preview=T.http(url+'/preview',p);self.assertEqual(code,200,preview)
        p.update(impact_token=preview['impact_token'],impact_confirmed=True,protected_reason='Повторне уточнення відомої історичної особи');code,saved=T.http(url,p,'PATCH');self.assertEqual(code,200,saved)
        with S.db()as con:self.assertEqual(historical,dict(con.execute('SELECT *FROM supplier_nazk_checks WHERE id=?',(source['nazk_check_id'],)).fetchone()))

    def test_P05_withdrawal_preserves_terminal_history_and_creates_required_cycles(self):
        source,target=self.seed();self.add(source);done=self.complete(source);doc=done['responses'][0]
        with S.db()as con:before=dict(con.execute('SELECT *FROM operational_tasks WHERE id=?',(target['id'],)).fetchone())
        p=self.data(done);p.update(certificate_date='2020-01-01',canonical_root_key=doc['canonical_root_key'],canonical_version=doc['canonical_version'],expected_manager_id=doc['canonical_edit_context']['manager_id'],expected_tax_id=doc['canonical_edit_context']['person_tax_id'],expected_manager_tax_id=doc['canonical_edit_context']['manager_tax_id'])
        url='/api/operational-tasks/'+source['id']+'/responses/'+doc['canonical_root_key'].replace(':','');code,preview=T.http(url+'/preview',p);self.assertEqual(code,200,preview);self.assertTrue(any(x['lost_record_ids']for x in preview['impacts']))
        p.update(impact_token=preview['impact_token'],impact_confirmed=True,protected_reason='Власний контроль F51 втрати охоплення');code,saved=T.http(url,p,'PATCH');self.assertEqual(code,200,saved)
        with S.db()as con:
            self.assertEqual(before,dict(con.execute('SELECT *FROM operational_tasks WHERE id=?',(target['id'],)).fetchone()))
            for code in(source['supplier_code'],target['supplier_code']):self.assertEqual(con.execute("SELECT COUNT(*)FROM operational_tasks WHERE supplier_code=?AND status NOT IN('completed','cancelled')",(code,)).fetchone()[0],1)

    def test_P06_single_supplier_repeat_and_no_extra_cycles(self):
        source,target=self.seed('legal-legal');source=self.add(source,'neutral')
        with S.db()as con:
            con.execute("UPDATE operational_tasks SET status='completed',resolved_at='2026-12-01T10:00:00Z',resolution_code='nazk_refuted'WHERE id=?",(source['id'],))
            con.execute("UPDATE supplier_nazk_checks SET workflow_status='completed',result='refuted',completed_at='2026-12-01T10:00:00Z'WHERE id=?",(source['nazk_check_id'],))
            S.nazk_v33.reconcile(con,source['supplier_code'],'own legacy repeat preparation')
        repeat=next(x['id']for x in T.tasks(source['supplier_code'])if x['status']not in('completed','cancelled'))
        code,c=T.http('/api/operational-tasks/'+source['id']+'/historical-proof');self.assertEqual(code,200)
        p={'expected_version':c['version'],'expected_manager_id':c['manager_id'],'expected_tax_id':c['historical_tax_id'],'expected_manager_tax_id':c['manager_tax_snapshot'],'historical_tax_id':TAX,'same_person_confirmed':True,'identity_verified':True,'reason':'Власне документальне історичне уточнення','original_evidence_id':c['evidence'][0]['id'],'identity_source_kind':'existing','identity_evidence_id':c['evidence'][0]['id'],'proof_kind':'certificate','certificate_date':'2026-11-25','document_number':'OWN-person-proof','reference_url':'https://example.invalid/own-person-proof','record_ids':[],'record_fingerprints':{r['source_id']:r['fact_fingerprint']for r in c['records']}}
        code,done=T.http('/api/operational-tasks/'+source['id']+'/historical-proof',p);self.assertEqual(code,200,done);self.assertEqual(T.card(repeat)['status'],'cancelled')
        with S.db()as con:
            before=con.execute('SELECT COUNT(*)FROM operational_tasks').fetchone()[0]
            result=S.nazk_v33.reconcile_historical_task(con,source['nazk_check_id'],'own repeat control')
            self.assertEqual(result['status'],'no_active_repeats');self.assertEqual(con.execute('SELECT COUNT(*)FROM operational_tasks').fetchone()[0],before)
        self.assertEqual(done['status'],'completed')

    def test_P07_explicit_historical_identity_confirmation_reconciles(self):
        source,target=self.seed('legal-legal')
        with S.db()as con:
            con.execute("UPDATE supplier_managers SET manager_tax_id='',manager_tax_id_verified_at='',manager_tax_id_verified_by=''WHERE id=?",(source['current_manager']['id'],))
            con.execute("UPDATE supplier_nazk_checks SET person_tax_id=''WHERE id=?",(source['nazk_check_id'],))
        source=T.card(source['id']);self.add(source);done=self.complete(source);self.assertNotIn(T.card(target['id'])['status'],('completed','cancelled'))
        ctx=done['identity_edit_context'];document=done['identity_documents'][0]
        p={'manager_tax_id':TAX,'expected_version':done['version'],'expected_manager_id':ctx['manager_id'],'expected_tax_id':ctx['value'],'expected_manager_tax_id':ctx['manager_value'],'reason':'Власне документальне підтвердження історичної особи','same_person_confirmed':True,'proof_identity_confirmed':True,'identity_verified':True,'identity_source_kind':'existing','identity_evidence_id':document['id'],'identity_document_url':document['url']}
        status,result=T.http('/api/operational-tasks/'+source['id']+'/manager-tax-correction',p);self.assertEqual(status,200,result)
        self.assertEqual(T.card(target['id'])['status'],'cancelled');self.assertEqual(result['status'],'completed')

    def test_P09_registry_refresh_cancels_covered_duplicate_and_protects_primary(self):
        mode='sandbox'if S.SANDBOX_MODE else'production'
        refresh_owned_registry(self,mode);source,target=self.seed(registry=False)
        # Own fixture recreates the pre-successor un-reconciled state. Only the
        # immediate callback is bypassed; HTTP save/finish, proofs and refresh
        # worker, lease, commit and batch reconciliation all run normally.
        with patch.object(S.nazk_v33,'reconcile_historical_task',return_value={'status':'own_legacy_state'}):
            self.add(source);self.complete(source)
        self.assertNotIn(T.card(target['id'])['status'],('completed','cancelled'))
        with S.db()as con:
            primary=dict(con.execute('SELECT *FROM operational_tasks WHERE id=?',(source['id'],)).fetchone())
            registry=[tuple(r)for r in con.execute('SELECT *FROM nazk_registry ORDER BY source_id')]
            count=con.execute('SELECT COUNT(*)FROM operational_tasks').fetchone()[0]
        refresh_owned_registry(self,mode);other=T.card(target['id']);self.assertEqual(other['status'],'cancelled')
        self.assertEqual(other['resolution_code'],'covered_by_historical_evidence')
        with S.db()as con:
            self.assertEqual(primary,dict(con.execute('SELECT *FROM operational_tasks WHERE id=?',(source['id'],)).fetchone()))
            self.assertEqual(registry,[tuple(r)for r in con.execute('SELECT *FROM nazk_registry ORDER BY source_id')])
            self.assertEqual(con.execute('SELECT COUNT(*)FROM operational_tasks').fetchone()[0],count)
            self.assertEqual(con.execute("SELECT COUNT(*)FROM operational_task_events WHERE task_id=?AND event_type='covered_by_historical_evidence'",(target['id'],)).fetchone()[0],1)
        # Idempotent next refresh; no fabricated completed decision or new cycle.
        with S.db()as con:terminal=dict(con.execute('SELECT *FROM operational_tasks WHERE id=?',(target['id'],)).fetchone())
        refresh_owned_registry(self,mode)
        with S.db()as con:self.assertEqual(terminal,dict(con.execute('SELECT *FROM operational_tasks WHERE id=?',(target['id'],)).fetchone()))

    def test_P10_registry_refresh_preserves_explicit_manual_review(self):
        mode='sandbox'if S.SANDBOX_MODE else'production'
        refresh_owned_registry(self,mode);source,target=self.seed(registry=False);self.add(target,'neutral');self.add(source)
        refresh_owned_registry(self,mode)
        for item in(source,target):
            card=T.card(item['id']);self.assertNotIn(card['status'],('completed','cancelled'));self.assertTrue(card['source_context']['manual_completion_pending'])

    def test_P08_reconciliation_failure_rolls_back_proof_and_task_states(self):
        from unittest.mock import patch
        source,target=self.seed()
        def snapshot():
            with S.db()as con:return{n:[tuple(r)for r in con.execute('SELECT *FROM '+n+' ORDER BY rowid')]for n in('operational_tasks','supplier_nazk_checks','nazk_v33_proofs','supplier_nazk_check_evidence','operational_task_events','supplier_nazk_check_events')}
        before=snapshot()
        with patch.object(S.nazk_v33,'transition_task',side_effect=RuntimeError('OWN_PERSON_RECONCILIATION_FAILURE')):
            status,error=T.http('/api/operational-tasks/'+source['id']+'/responses',self.data(source));self.assertGreaterEqual(status,500,error)
        self.assertEqual(snapshot(),before)

def run_browser(page,S0,T0,F0,base,R,mode,save):
    configure(S0,T0,F0,base);helper=PersonWide(methodName='runTest');original=BASE.OLD;BASE.OLD=PERSON;results=[]
    try:
        for theme in('light','dark'):
            T.setUp();source,target=helper.seed();page.evaluate('t=>PqmThemeUI.apply(t)',theme);page.evaluate('async id=>await openOperationalTask(id)',source['id'])
            page.locator('.operational-add-response').click();form=page.locator('.v332-information-form');form.locator('[data-op=information_source]').select_option('certificate');form.locator('[data-op=information_result]').select_option('refutes');form.locator('[data-op=certificate_date]').fill('2026-11-25');form.locator('[data-op=incoming_number]').fill('OWN-person-proof');form.locator('[data-op=reference_url]').fill('https://example.invalid/own-person-proof');form.locator('[data-information-document]').check()
            with page.expect_response(lambda r:r.request.method=='POST'and r.url.endswith('/responses'))as rr:form.locator('[data-inline-save]').click()
            assert rr.value.status==200,rr.value.text();page.wait_for_function('!document.querySelector(".v332-information-form")')
            assert T.card(target['id'])['status']=='cancelled'and T.card(source['id'])['status']not in('completed','cancelled')
            finish=page.get_by_role('button',name='Завершити перевірку',exact=True)
            with page.expect_response(lambda r:r.request.method=='POST'and r.url.endswith('/nazk-result'))as completed:finish.click()
            assert completed.value.status==200;page.wait_for_timeout(100);page.evaluate('async id=>await openOperationalTask(id)',source['id']);page.locator('.operational-edit-response').first.click();form=page.locator('.v332-information-form');assert form.locator('[data-edit-historical-tax]').count()==0
            page.screenshot(path=str(R/('person-wide-'+theme+'.png')));results.append({'id':'REG12.person-wide-fop-to-legal.'+theme,'outcome':'PASS','details':{'sourceSavedThenExplicitlyCompleted':True,'targetCancelledCommitted':True,'historicalFOPIdentityNotRequestedAgain':True,'noDuplicatedManagerTax':True,'mode':mode}});save('PERSON-BROWSER-OUTCOMES.json',results)
            page.locator('#operationalTaskDialog').evaluate('(e)=>e.close()')
        return results
    finally:BASE.OLD=original
