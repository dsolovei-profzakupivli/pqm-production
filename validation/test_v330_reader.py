import copy,json,time,unittest
from unittest.mock import patch
from v330_fixture import reader,server,memory,seed,cells,source,ready,apply,CALLBACKS,cleanup

class ReaderTests(unittest.TestCase):
    def setUp(self):self.con=memory();self.addCleanup(self.con.close)
    def profile(self,code='00123456'):
        return dict(self.con.execute('SELECT * FROM supplier_edr_profiles WHERE supplier_code=?',(code,)).fetchone())
    def test_noop_receipt_does_not_count_business_update(self):
        seed(self.con);before=self.profile();r=apply(self.con,source(cells()))
        self.assertEqual((r['successful'],r['updated'],r['unchanged']),(1,0,1))
        self.assertNotEqual(self.profile()['last_google_received_at'],before['last_google_received_at'])
        self.assertEqual(self.profile()['synced_at'],before['synced_at'])
    def test_partial_conflicts_and_independent_last_dates(self):
        for i in range(10):seed(self.con,f'{i:08}')
        src=source(*[cells(f'{i:08}',G='рішення',I='2026-12-16T12:00:00+02:00',L='' if i>=8 else 'ТЕСТОВА УО') for i in range(10)])
        r=apply(self.con,src);self.assertEqual((r['successful'],r['updated'],r['conflicts']),(8,8,2))
        self.assertIsNone(reader.status(self.con,'ФОП')['last_success'])
        last=reader.status(self.con,'ЮО')['last_success'];self.assertEqual(last['successful'],8)
        for i in range(10):
            p=self.profile(f'{i:08}');self.assertEqual(p['termination_decision_details'],'рішення' if i<8 else '')
            self.assertEqual(p['last_google_received_at']=='2026-12-15T13:00:00+02:00',i>=8)
    def test_newer_missing_required_unit_blocks_every_field(self):
        seed(self.con)
        for field in ('D','E','L'):
            with self.subTest(field=field):
                p=reader.preview(self.con,source(cells(I='2026-12-16T12:00:00+02:00',M='Нова примітка',**{field:''})))
                self.assertEqual(p['items'][0]['status'],'conflict');self.assertEqual(p['items'][0]['changes'],{})
    def test_equal_or_unknown_different_verification_conflicts(self):
        seed(self.con)
        for value in ('2026-12-15T12:00:00+02:00','2026-12-15','15.12.2026 00:00:00'):
            p=reader.preview(self.con,source(cells(I=value,E='Припинено',M='нове')))
            self.assertEqual(p['items'][0]['status'],'conflict')
    def test_older_keeps_facts_names_but_applies_authoritative_mirror_clear(self):
        seed(self.con,edr_notes='старе',termination_decision_details='старе')
        r=apply(self.con,source(cells(I='2026-12-14T12:00:00+02:00',D='Петренко Петро Петрович',N='СТАРА НАЗВА',O='СТАРА',G='',M='')))
        p=self.profile();self.assertEqual(r['updated'],1);self.assertEqual(p['full_name'],'СИНТЕТИЧНИЙ ПОСТАЧАЛЬНИК');self.assertEqual(p['edr_notes'],'');self.assertEqual(p['manager_name'],'Іваненко Іван Іванович')
    def test_name_clear_always_blocks_dash_is_meaningful(self):
        seed(self.con,short_name='—')
        p=reader.preview(self.con,source(cells(O='',I='2026-12-16T12:00:00+02:00')))
        self.assertEqual(p['items'][0]['status'],'conflict')
    def test_missing_name_can_fill_without_newer_verification(self):
        seed(self.con,full_name='',short_name='')
        r=apply(self.con,source(cells(N='НОВА НАЗВА',O='—',I='2026-12-14T12:00:00+02:00')))
        self.assertEqual(r['updated'],1);self.assertEqual(self.profile()['short_name'],'—')
    def test_literal_keys_leading_zeros_and_cross_sheet_duplicates(self):
        for code in ('00123456','123456','UA-123456'):seed(self.con,code)
        r=apply(self.con,source(cells('00123456',M='один')))
        self.assertEqual(r['updated'],1);self.assertEqual(self.profile('123456')['edr_notes'],'')
        for src in (source(cells(),cells()),source(cells(),opposite=['00123456'])):
            p=reader.preview(self.con,src);self.assertEqual(p['summary']['processed'],1);self.assertEqual(p['summary']['conflict'],1)
        p=reader.preview(self.con,source(cells(123456),cells(' 00123456')));self.assertEqual(p['summary']['invalid_rows'],2)
    def test_unknown_code_does_not_create_supplier_and_absence_does_not_clear(self):
        seed(self.con);before=self.profile();r=apply(self.con,source(cells('87654321'),cells()))
        self.assertEqual(r['successful'],1);self.assertIsNone(self.con.execute("SELECT 1 FROM supplier_edr_profiles WHERE supplier_code='87654321'").fetchone())
        self.assertEqual(self.profile()['manager_name'],before['manager_name'])
    def test_source_or_pqm_change_skips_supplier_without_replanning(self):
        for i in range(3):seed(self.con,f'{i:08}')
        src=source(*[cells(f'{i:08}',M='погоджено') for i in range(3)]);cycle,state=ready(self.con,src)
        self.con.execute("UPDATE supplier_edr_profiles SET edr_notes='ручна зміна' WHERE supplier_code='00000000'");self.con.commit()
        fresh=copy.deepcopy(src);fresh['rows'][1]['values'][12]='непогоджено'
        reader.claim(self.con,'ЮО',cycle,state['revision'],'v330.admin');self.con.commit();r=reader.execute(self.con,'ЮО',cycle,fresh,CALLBACKS)
        self.assertEqual((r['successful'],r['skipped_stale']),(1,2));self.assertEqual(self.profile('00000001')['edr_notes'],'');self.assertEqual(self.profile('00000002')['edr_notes'],'погоджено')
    def test_repeat_apply_and_wrong_revision_are_blocked(self):
        seed(self.con);src=source(cells(M='один'));cycle,state=ready(self.con,src)
        with self.assertRaises(ValueError):reader.claim(self.con,'ЮО',cycle,'wrong','v330.admin')
        with self.assertRaises(PermissionError):reader.claim(self.con,'ЮО',cycle,state['revision'],'someone')
        self.assertTrue(reader.claim(self.con,'ЮО',cycle,state['revision'],'v330.admin'));self.con.commit()
        self.assertEqual(reader.status(self.con,'ЮО')['processed'],0)
        self.assertFalse(reader.claim(self.con,'ЮО',cycle,state['revision'],'v330.admin'))
        reader.execute(self.con,'ЮО',cycle,src,CALLBACKS);self.assertFalse(reader.claim(self.con,'ЮО',cycle,state['revision'],'v330.admin'))
    def test_supplier_error_rolls_back_and_preserves_last_summary(self):
        seed(self.con);apply(self.con,source(cells()));last=reader.status(self.con,'ЮО')['last_success'];before=self.profile()
        callbacks={**CALLBACKS,'sync':lambda *args:(_ for _ in ()).throw(RuntimeError('synthetic failure'))}
        r=apply(self.con,source(cells(I='2026-12-16T12:00:00+02:00',D='Петренко Петро Петрович',M='не записувати')),callbacks=callbacks)
        self.assertEqual(r['errors'],1);self.assertEqual(self.profile(),before);self.assertEqual(reader.status(self.con,'ЮО')['last_success'],last)
    def test_all_stale_preserves_last_success(self):
        seed(self.con);apply(self.con,source(cells()));last=reader.status(self.con,'ЮО')['last_success']
        r=apply(self.con,source(cells(M='план')),source(cells(M='інше')));self.assertEqual(r['successful'],0);self.assertEqual(reader.status(self.con,'ЮО')['last_success'],last)
    def test_restart_marks_active_failed_preserves_committed_counters_no_replay(self):
        seed(self.con);src=source(cells());cycle,state=ready(self.con,src);reader.claim(self.con,'ЮО',cycle,state['revision'],'v330.admin');self.con.commit()
        with patch.object(reader,'PROCESS','different-process'):
            status=reader.status(self.con,'ЮО');self.assertEqual(status['phase'],'failed');self.assertFalse(reader.claim(self.con,'ЮО',cycle,state['revision'],'v330.admin'))
    def test_cancel_expiry_and_two_sheet_plans(self):
        seed(self.con);cycle,state=ready(self.con,source(cells()));other=reader.begin(self.con,'ФОП','v330.admin');self.con.commit()
        reader.cancel(self.con,'ЮО',cycle,'v330.admin');self.con.commit();self.assertEqual(reader.status(self.con,'ФОП')['phase'],'loading')
        self.con.execute("UPDATE google_reader_current SET expires=0 WHERE sheet='ЮО'");self.con.commit()
        self.assertEqual(reader.status(self.con,'ЮО')['phase'],'idle')
    def test_milliseconds_zone_and_google_serial(self):
        a=reader.date_info('2026-12-15T12:00:00.001+02:00');b=reader.date_info('2026-12-15T10:00:00.002Z');self.assertEqual(reader.relation(a,b),'older')
        self.assertEqual(reader.date_info(46371.5)['kind'],'datetime');self.assertFalse(reader.date_info('2026-12-15T00:00:00+02:00')['known'])
        self.assertEqual(reader.date_info('2026-03-29T03:30:00')['kind'],'invalid')
    def test_ignored_columns_do_not_invalidate_apply(self):
        seed(self.con);src=source(cells(M='план'));fresh=copy.deepcopy(src)
        for index in (0,2,5,7):fresh['rows'][0]['values'][index]='ігноровано'
        self.assertEqual(apply(self.con,src,fresh)['successful'],1)
    def test_incomplete_read_rejected(self):
        for field in ('complete','opposite_complete'):
            src=source();src[field]=False
            with self.assertRaises(ValueError):reader.preview(self.con,src)
    def test_nonexistent_manual_group_history_cancel_and_export_exclusion(self):
        seed(self.con);m=server.supplier_manual_classification
        decisions=m.preview_many(self.con,['00123456'],'nonexistent','UA')
        m.save_many(self.con,[{'supplier_code':'00123456','subject_type':'nonexistent','residency':'UA','expected_revision':0}],actor='v330.admin',officer_id=33000,officer_name='ТЕСТОВА УО')
        index=server.supplier_classification.resolve_many(self.con,['00123456']);effective=m.apply_effective(index['00123456'],m.build_index(self.con).get('00123456'))
        self.assertEqual(effective['entity_type'],'nonexistent');self.assertFalse(effective['append_allowed']);self.assertIsNone(effective['target_sheet'])
        self.assertEqual(reader.preview(self.con,source(cells()))['summary']['conflict'],1)
        m.save_many(self.con,[{'supplier_code':'00123456','expected_revision':1}],actor='v330.admin',officer_id=33000,officer_name='ТЕСТОВА УО',cancel=True)
        restored=m.apply_effective(index['00123456'],m.build_index(self.con).get('00123456'))
        self.assertEqual(restored['target_sheet'],'ЮО')
        events=list(self.con.execute('SELECT revision,action,changed_by FROM supplier_manual_classification_events'))
        self.assertEqual([tuple(row) for row in events],[(1,'set','v330.admin'),(2,'cancel','v330.admin')])
    def test_literal_manager_callbacks_and_representation_history(self):
        seed(self.con,'UA-123456');seed(self.con,'123456')
        first=CALLBACKS['establish'](self.con,'UA-123456','Іваненко І. І.','Google Sheets: ЮО','2026-12-15')
        self.assertTrue(first['established'])
        self.assertEqual(self.con.execute("SELECT supplier_code FROM supplier_managers").fetchone()[0],'UA-123456')
        CALLBACKS['enrich'](self.con,'UA-123456','Іваненко Іван Іванович','Google Sheets: ЮО','2026-12-16','2026-12-16T12:00:00+02:00')
        self.assertEqual(self.con.execute('SELECT COUNT(*) FROM supplier_managers').fetchone()[0],1)
        CALLBACKS['sync'](self.con,'UA-123456','Петренко Петро Петрович','Google Sheets: ЮО','2026-12-17','2026-12-17T12:00:00+02:00')
        self.assertEqual(self.con.execute('SELECT COUNT(*) FROM supplier_managers').fetchone()[0],2)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM supplier_managers WHERE supplier_code='123456'").fetchone()[0],0)
    def test_new_verification_event_and_no_repeat_business_change(self):
        seed(self.con);src=source(cells(I='2026-12-16T12:00:00.123+02:00',D='Петренко Петро Петрович',N='НОВА НАЗВА',O='—'))
        r=apply(self.con,src);self.assertEqual(r['updated'],1)
        event=dict(self.con.execute('SELECT * FROM supplier_edr_verification_events').fetchone())
        self.assertEqual(event['occurred_at'],'2026-12-16T12:00:00.123+02:00');self.assertEqual(event['officer'],'ТЕСТОВА УО')
        again=apply(self.con,src);self.assertEqual(again['updated'],0);self.assertEqual(again['unchanged'],1)
        self.assertEqual(self.con.execute('SELECT COUNT(*) FROM supplier_edr_verification_events').fetchone()[0],1)
    def test_manual_priority_and_classification_revision_invalidate_plan(self):
        seed(self.con);src=source(cells(M='план'));cycle,state=ready(self.con,src)
        m=server.supplier_manual_classification
        m.save_many(self.con,[{'supplier_code':'00123456','subject_type':'legal_entity','residency':'UA','expected_revision':0}],actor='v330.admin',officer_id=33000,officer_name='ТЕСТОВА УО');self.con.commit()
        reader.claim(self.con,'ЮО',cycle,state['revision'],'v330.admin');self.con.commit();r=reader.execute(self.con,'ЮО',cycle,src,CALLBACKS)
        self.assertEqual(r['skipped_stale'],1)
        CALLBACKS['establish'](self.con,'00123456','Іваненко Іван Іванович','Підтверджено УО','2026-12-17T12:00:00+02:00');self.con.commit()
        p=reader.preview(self.con,source(cells(I='2026-12-16T12:00:00+02:00',D='Петренко Петро Петрович')))
        self.assertEqual(p['summary']['conflict'],1)
    def test_fatal_error_after_committed_portion_reports_true_result(self):
        for i in range(51):seed(self.con,f'{i:08}')
        src=source(*[cells(f'{i:08}',M='план') for i in range(51)]);cycle,state=ready(self.con,src)
        reader.claim(self.con,'ЮО',cycle,state['revision'],'v330.admin');self.con.commit()
        original=reader.states;calls=0
        def failure(con,codes):
            nonlocal calls
            calls+=1
            if calls==2:raise RuntimeError('synthetic fatal interruption after first portion')
            return original(con,codes)
        with patch.object(reader,'states',failure):
            with self.assertRaises(RuntimeError):reader.execute(self.con,'ЮО',cycle,src,CALLBACKS)
        reader.fail(self.con,'ЮО',cycle,'synthetic interruption');self.con.commit()
        status=reader.status(self.con,'ЮО');self.assertEqual(status['result']['successful'],50);self.assertEqual(status['phase'],'failed');self.assertIsNone(status['last_success'])
        self.assertEqual(self.profile('00000050')['edr_notes'],'')
        self.assertFalse(reader.claim(self.con,'ЮО',cycle,state['revision'],'v330.admin'))
    def test_readback_failure_rolls_back_supplier(self):
        seed(self.con);before=self.profile()
        self.con.execute("CREATE TRIGGER v330_corrupt AFTER UPDATE OF edr_notes ON supplier_edr_profiles BEGIN UPDATE supplier_edr_profiles SET edr_notes='unexpected' WHERE supplier_code=NEW.supplier_code; END;")
        r=apply(self.con,source(cells(M='погоджено')))
        self.assertEqual(r['errors'],1);self.assertEqual(self.profile(),before)
    def test_both_sheets_replace_only_their_own_success_summary(self):
        seed(self.con);seed(self.con,'0012345678',sheet='ФОП')
        apply(self.con,source(cells()));legal=reader.status(self.con,'ЮО')['last_success']
        apply(self.con,source(cells('0012345678',M='ФОП'),sheet='ФОП'))
        self.assertEqual(reader.status(self.con,'ЮО')['last_success'],legal)
        self.assertEqual(reader.status(self.con,'ФОП')['last_success']['updated'],1)
        self.assertEqual(self.con.execute('SELECT COUNT(*) FROM google_reader_last').fetchone()[0],2)
    def test_literal_nazk_dependency_does_not_cancel_similar_supplier(self):
        for code in ('UA-123456','123456'):
            seed(self.con,code)
            CALLBACKS['establish'](self.con,code,'Іваненко Іван Іванович','Google Sheets: ЮО','2026-12-15')
            self.con.execute("INSERT INTO operational_tasks(id,task_key,task_type,supplier_code,status,priority,created_at,updated_at,source_context,document_context) VALUES(?,?,'nazk_check',?,'new','high','2026-12-15','2026-12-15','{}','{}')",('task-'+code,'key-'+code,code))
        CALLBACKS['sync'](self.con,'UA-123456','Петренко Петро Петрович','Google Sheets: ЮО','2026-12-16','2026-12-16T12:00:00+02:00')
        CALLBACKS['refresh'](self.con,'UA-123456');CALLBACKS['reconcile'](self.con,'UA-123456')
        self.assertEqual(self.con.execute("SELECT status FROM operational_tasks WHERE supplier_code='UA-123456'").fetchone()[0],'cancelled')
        self.assertEqual(self.con.execute("SELECT status FROM operational_tasks WHERE supplier_code='123456'").fetchone()[0],'new')
    def test_active_manager_dependents_share_supplier_savepoint(self):
        seed(self.con)
        CALLBACKS['establish'](self.con,'00123456','Іваненко Іван Іванович','Google Sheets: ЮО','2026-12-15')
        self.con.execute("UPDATE submissions SET qualification_id='v330-q' WHERE supplier_code='00123456'")
        self.con.execute("INSERT INTO qualifications(id,framework_id,submission_id,status,raw_json,synced_at) VALUES('v330-q','v330','v330-00123456','active','{}','2026-12-15')")
        self.con.execute("INSERT INTO registry_contracts(id,framework_id,qualification_id,supplier_code,status,raw_json,synced_at) VALUES('v330-rc','v330','v330-q','00123456','active','{}','2026-12-15')")
        self.con.execute("INSERT INTO supplier_registry_summary(supplier_code,supplier_name,active_count,refreshed_at) VALUES('00123456','СИНТЕТИЧНИЙ',1,'2026-12-15')")
        self.con.commit();before=self.profile()
        def rejected_after_dependents(*args):
            CALLBACKS['reconcile'](*args)
            raise RuntimeError('synthetic failure after actual NAZK dependent writes')
        src=source(cells(I='2026-12-16T12:00:00+02:00',D='Петренко Петро Петрович',M='Погоджена примітка'))
        r=apply(self.con,src,callbacks={**CALLBACKS,'reconcile':rejected_after_dependents})
        self.assertEqual(r['errors'],1);self.assertEqual(self.profile(),before)
        self.assertEqual(self.con.execute('SELECT COUNT(*) FROM supplier_managers').fetchone()[0],1)
        self.assertEqual(self.con.execute('SELECT COUNT(*) FROM submission_nazk_controls').fetchone()[0],0)
        r=apply(self.con,src);self.assertEqual(r['errors'],0,r);self.assertEqual(r['updated'],1)
        self.assertEqual(self.con.execute('SELECT COUNT(*) FROM supplier_managers').fetchone()[0],2)
        self.assertEqual(self.con.execute('SELECT COUNT(*) FROM submission_nazk_controls').fetchone()[0],1)

if __name__=='__main__':
    try:unittest.main(verbosity=2)
    finally:cleanup()
