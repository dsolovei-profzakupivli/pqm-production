"""Current source/cache contract; real SQLite, exact pinned previous oracle."""
from concurrent.futures import ThreadPoolExecutor
import hashlib,json,os,sqlite3,subprocess,sys,tempfile,threading,types,unittest
from pathlib import Path
from unittest.mock import patch
import supplier_classification as sc
import supplier_manual_classification as manual

ROOT=Path(__file__).resolve().parent
PREVIOUS_SHA256='26d328a28c487867745b09ca365a63c3cd87b48101d54ace2b411ca04b74b6c0'

def previous_oracle():
    raw=(ROOT/'supplier_classification_test_inputs/previous.txt').read_bytes()
    if hashlib.sha256(raw).hexdigest()!=PREVIOUS_SHA256:
        raise RuntimeError('Previous classification oracle identity mismatch')
    mod=types.ModuleType('exact_previous_classification')
    mod.__file__=str(ROOT/'supplier_classification.py')
    exec(compile(raw,'<exact pinned previous classifier>','exec'),mod.__dict__)
    return mod


class SupplierClassificationAccessTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='pqm-classification-current-')
        self.path=Path(self.tmp.name)/'synthetic.sqlite3'
        self.con=sqlite3.connect(self.path);self.con.row_factory=sqlite3.Row
        self.con.execute('PRAGMA journal_mode=WAL')
        self.con.executescript('''CREATE TABLE submissions(id TEXT PRIMARY KEY,supplier_code TEXT,
          supplier_name TEXT,raw_json TEXT,date_published TEXT,synced_at TEXT,qualification_id TEXT,status TEXT);
          CREATE INDEX ix_submissions_supplier ON submissions(supplier_code);
          CREATE INDEX ix_submissions_integration_latest ON submissions(supplier_code,date_published DESC,id DESC);
          CREATE TABLE qualifications(id TEXT PRIMARY KEY,status TEXT);
          CREATE TABLE supplier_edr_profiles(supplier_code TEXT PRIMARY KEY,full_name TEXT,source_sheet TEXT);
          CREATE TABLE supplier_registry_summary(supplier_code TEXT PRIMARY KEY);
          CREATE TABLE registry_contracts(supplier_code TEXT);
          CREATE TABLE authorized_officers(id INTEGER PRIMARY KEY,full_name TEXT,active INTEGER);
          INSERT INTO authorized_officers VALUES(7,'СИНТЕТИЧНА УО',1);
          CREATE TABLE auth_users(username TEXT PRIMARY KEY,last_seen_at TEXT);
          INSERT INTO auth_users VALUES('synthetic','initial');
          CREATE TABLE user_preferences(username TEXT PRIMARY KEY,display_name TEXT);
          INSERT INTO user_preferences VALUES('synthetic','initial');''')
        manual.ensure_schema(self.con)
        self.add('00132012','a','UA','legal_entity')
        self.add('0012345678','b','UA','individual_entrepreneur',name='ФОП СИНТЕТИЧНИЙ ТЕСТ')
        self.add('DE-0009','c','DE','legal_entity')
        self.add('99990000','d',None,None,name='СИНТЕТИЧНИЙ УЧАСНИК')
        self.add('00006666','e','UA','legal_entity')
        self.add('00 006666','f','UA','legal_entity')
        self.con.execute("INSERT INTO supplier_edr_profiles VALUES('profile-only','ТОВ ТЕСТ','ЮО')")
        self.con.execute("INSERT INTO supplier_registry_summary VALUES('summary-only')")
        self.con.execute("INSERT INTO registry_contracts VALUES('contract-only')")
        self.con.commit();sc._CACHE['records'].clear()

    def tearDown(self):
        self.con.close();self.tmp.cleanup()

    def add(self,code,sid,country,form,*,date='2026-12-01',name='ТОВ СИНТЕТИЧНИЙ ТЕСТ',raw=None):
        org={'identifier':{'id':code,'legalName':name},'name':name,'address':{}}
        if country is not None:org['address']['countryCode']=country
        if form is not None:org['legalForm']=form
        raw=raw if raw is not None else json.dumps({'tenderers':[org]},ensure_ascii=False)
        self.con.execute('INSERT INTO submissions VALUES(?,?,?,?,?,?,?,?)',(sid,code,name,raw,date,'2026-12-14',sid,'pending'))
        self.con.execute('INSERT INTO qualifications VALUES(?,?)',(sid,'pending'))

    def change(self,code='00132012',**updates):
        row=self.con.execute('SELECT id,raw_json FROM submissions WHERE supplier_code=? ORDER BY id DESC LIMIT 1',(code,)).fetchone()
        raw=json.loads(row['raw_json']);org=raw['tenderers'][0]
        for key,value in updates.items():
            if key=='country':org['address']['countryCode']=value
            else:org[key]=value
        self.con.execute('UPDATE submissions SET raw_json=? WHERE id=?',(json.dumps(raw,ensure_ascii=False),row['id']))
        self.con.commit()

    def oracle(self):return previous_oracle().build_index(self.con)
    def assert_equivalent(self):
        expected=self.oracle();self.assertEqual(sc.build_index(self.con),expected)
        for code,item in expected.items():self.assertEqual(sc.resolve_one(self.con,code),item)

    def test_all_fields_match_exact_previous_oracle(self):self.assert_equivalent()

    def test_bounded_batch_matches_full_oracle(self):
        old=self.oracle();codes=['00132012','DE-0009','missing','0012345678']
        self.assertEqual(sc.resolve_many(self.con,codes),{c:old.get(c)or sc.classify(c)for c in codes})

    def test_point_has_no_window_or_global_json_ranking(self):
        trace=[];self.con.set_trace_callback(trace.append);sc.resolve_one(self.con,'00132012');self.con.set_trace_callback(None)
        self.assertFalse(any('ROW_NUMBER' in q.upper()for q in trace))
        primary=[q for q in trace if 'json_extract' in q];self.assertEqual(len(primary),1)
        self.assertIn("supplier_code='00132012'",primary[0]);self.assertIn('LIMIT 1',primary[0])

    def test_warm_result_does_not_call_classify(self):
        sc.resolve_one(self.con,'00132012')
        with patch.object(sc,'classify',wraps=sc.classify)as classify:
            sc.resolve_one(self.con,'00132012');self.assertEqual(classify.call_count,0)

    def test_different_supplier_only_classifies_that_supplier(self):
        sc.resolve_one(self.con,'00132012')
        with patch.object(sc,'classify',wraps=sc.classify)as classify:
            sc.resolve_one(self.con,'DE-0009');self.assertEqual([c.args[0]for c in classify.call_args_list],['DE-0009'])

    def test_auth_and_preferences_do_not_reclassify(self):
        before=sc.resolve_one(self.con,'00132012')
        self.con.execute("UPDATE auth_users SET last_seen_at='changed'");self.con.execute("UPDATE user_preferences SET display_name='changed'");self.con.commit()
        with patch.object(sc,'classify',wraps=sc.classify)as classify:
            self.assertEqual(sc.resolve_one(self.con,'00132012'),before);self.assertEqual(classify.call_count,0)

    def test_same_id_changed_country_invalidates(self):
        sc.resolve_one(self.con,'00132012');self.change(country='DE')
        self.assertEqual(sc.resolve_one(self.con,'00132012')['registration_country'],'DE');self.assert_equivalent()

    def test_same_id_changed_name_and_form_invalidates(self):
        sc.resolve_one(self.con,'00132012');self.change(name='ФОП СИНТЕТИЧНИЙ ТЕСТ',legalForm='individual_entrepreneur',identifier={'id':'00132012','legalName':'ФОП СИНТЕТИЧНИЙ ТЕСТ'})
        self.assertEqual(sc.resolve_one(self.con,'00132012')['entity_type'],'individual_entrepreneur');self.assert_equivalent()

    def test_same_id_changed_primary_identifier_conflicts(self):
        sc.resolve_one(self.con,'00132012');self.change(identifier={'id':'OTHER','legalName':'ТОВ ТЕСТ'})
        self.assertEqual(sc.resolve_one(self.con,'00132012')['classification_reason'],'source_identifier_conflict');self.assert_equivalent()

    def test_later_pending_beats_older_decided(self):
        self.con.execute("UPDATE qualifications SET status='active'WHERE id='a'")
        self.add('00132012','latest','FR','legal_entity',date='2026-12-13');self.con.commit()
        self.assertEqual(sc.resolve_one(self.con,'00132012')['classification_source'],'submissions/latest/tenderers[0]');self.assert_equivalent()

    def test_status_only_does_not_reclassify(self):
        sc.resolve_one(self.con,'00132012');self.con.execute("UPDATE qualifications SET status='active'");self.con.execute("UPDATE submissions SET status='complete'");self.con.commit()
        with patch.object(sc,'classify',wraps=sc.classify)as classify:
            sc.resolve_one(self.con,'00132012');self.assertEqual(classify.call_count,0)

    def test_edr_only_does_not_reclassify(self):
        sc.resolve_one(self.con,'00132012');self.con.execute("INSERT INTO supplier_edr_profiles VALUES('00132012','ФОП НЕ ПЕРВИННЕ ДЖЕРЕЛО','ФОП')");self.con.commit()
        with patch.object(sc,'classify',wraps=sc.classify)as classify:
            sc.resolve_one(self.con,'00132012');self.assertEqual(classify.call_count,0)

    def test_unrelated_raw_document_fields_do_not_reclassify(self):
        sc.resolve_one(self.con,'00132012');row=self.con.execute("SELECT raw_json FROM submissions WHERE id='a'").fetchone()[0];raw=json.loads(row);raw['documents']=[{'title':'unrelated'}]
        self.con.execute("UPDATE submissions SET raw_json=?WHERE id='a'",(json.dumps(raw),));self.con.commit()
        with patch.object(sc,'classify',wraps=sc.classify)as classify:
            sc.resolve_one(self.con,'00132012');self.assertEqual(classify.call_count,0)

    def test_date_ties_and_null_empty_match_old_ordering(self):
        self.add('00132012','zz','FR','legal_entity');self.add('00132012','zzz','PL','legal_entity',date=None);self.add('00132012','zzzz','GB','legal_entity',date='');self.con.commit();self.assert_equivalent()
        self.assertEqual(sc.resolve_one(self.con,'00132012')['classification_source'],'submissions/zz/tenderers[0]')

    def test_changed_winner_and_deletion_restore_previous(self):
        before=sc.resolve_one(self.con,'00132012');self.add('00132012','next','FR','legal_entity',date='2026-12-12');self.con.commit()
        self.assertNotEqual(sc.resolve_one(self.con,'00132012'),before)
        self.con.execute("DELETE FROM submissions WHERE id='next'");self.con.commit();self.assertEqual(sc.resolve_one(self.con,'00132012'),before)

    def test_delete_reinsert_same_id_changed_input(self):
        sc.resolve_one(self.con,'00132012');self.con.execute("DELETE FROM submissions WHERE id='a'");self.con.execute("DELETE FROM qualifications WHERE id='a'");self.add('00132012','a','FR','legal_entity');self.con.commit();self.assert_equivalent()
        self.assertEqual(sc.resolve_one(self.con,'00132012')['registration_country'],'FR')

    def test_unicode_whitespace_conflict_added_and_removed(self):
        before=sc.resolve_one(self.con,'00132012');self.add('0013\u00a02012','nbsp','UA','legal_entity');self.con.commit()
        self.assertEqual(sc.resolve_one(self.con,'00132012')['classification_reason'],'identifier_text_conflict')
        self.con.execute("DELETE FROM submissions WHERE id='nbsp'");self.con.commit();self.assertEqual(sc.resolve_one(self.con,'00132012'),before)

    def test_unrelated_new_code_does_not_reclassify_target(self):
        sc.resolve_one(self.con,'00132012');self.add('87654321','unrelated','UA','legal_entity');self.con.commit()
        with patch.object(sc,'classify',wraps=sc.classify)as classify:
            sc.resolve_one(self.con,'00132012');self.assertEqual(classify.call_count,0)

    def test_policy_version_change_invalidates(self):
        sc.resolve_one(self.con,'00132012')
        with patch.object(sc,'VERSION',sc.VERSION+'-synthetic-policy'),patch.object(sc,'classify',wraps=sc.classify)as classify:
            self.assertTrue(sc.resolve_one(self.con,'00132012')['classification_version'].endswith('-synthetic-policy'));self.assertEqual(classify.call_count,1)

    def test_unknown_source_and_all_known_membership_sources(self):
        for code in ['profile-only','summary-only','contract-only']:
            self.assertTrue(manual.is_known(self.con,code));self.assertEqual(sc.resolve_one(self.con,code),sc.classify(code))
        self.assertFalse(manual.is_known(self.con,'missing'));self.assertFalse(manual.is_known(self.con,'132012'))

    def test_malformed_json_and_conflict_fields_match_old(self):
        self.add('11110000','bad','UA','legal_entity',raw='{bad')
        raw={'tenderers':[{'identifier':{'id':'11110001'},'address':{'countryCode':'UA','countryName':'Poland'},'legalForm':'legal_entity'}]}
        self.add('11110001','conflict','UA','legal_entity',raw=json.dumps(raw));self.con.commit();self.assert_equivalent()

    def test_multilingual_country_matches_old(self):
        self.change(address={'countryName':{'uk':'Україна','en':'Ukraine'}},legalForm='legal_entity');self.assert_equivalent()

    def test_results_do_not_share_mutable_lists_with_cache(self):
        a=sc.resolve_one(self.con,'00132012');a['subject_nature_sources'].append('corruption')
        self.assertNotIn('corruption',sc.resolve_one(self.con,'00132012')['subject_nature_sources'])

    def test_manual_set_change_cancel_reuses_automatic_and_preserves_audit(self):
        sc.resolve_one(self.con,'00132012')
        with patch.object(sc,'classify',wraps=sc.classify)as classify:
            for rev,kind,cancel in [(0,'branch',False),(1,'association',False),(2,None,True)]:
                d={'supplier_code':'00132012','expected_revision':rev,'subject_type':kind,'residency':'UA'}
                with self.con:manual.save_many(self.con,[d],actor='synthetic',officer_id=7,officer_name='СИНТЕТИЧНА УО',confirm_replace=True,cancel=cancel)
                result=manual.detail(sc.resolve_one(self.con,'00132012'),manual.current_record(self.con,'00132012'))
                self.assertEqual(result['effective']['revision'],rev+1)
            self.assertEqual(classify.call_count,0)
        self.assertEqual([x['action']for x in manual.history(self.con,'00132012')],['cancel','change','set'])

    def test_rollback_does_not_poison_cache(self):
        before=sc.resolve_one(self.con,'00132012');self.con.execute('BEGIN');self.con.execute("UPDATE submissions SET raw_json='{}'WHERE id='a'")
        self.assertNotEqual(sc.resolve_one(self.con,'00132012'),before);self.assertTrue(self.con.in_transaction)
        self.con.rollback();self.assertEqual(sc.resolve_one(self.con,'00132012'),before)

    def test_old_read_snapshot_then_new_committed_snapshot(self):
        before=sc.resolve_one(self.con,'00132012');self.con.execute('BEGIN');self.con.execute('SELECT COUNT(*)FROM submissions').fetchone()
        writer=sqlite3.connect(self.path);writer.execute("UPDATE submissions SET raw_json='{}'WHERE id='a'");writer.commit();writer.close()
        self.assertEqual(sc.resolve_one(self.con,'00132012'),before);self.con.rollback()
        self.assertNotEqual(sc.resolve_one(self.con,'00132012'),before)

    def test_owned_read_snapshot_closes_without_committing_callers_changes(self):
        self.assertFalse(self.con.in_transaction);sc.resolve_one(self.con,'00132012');self.assertFalse(self.con.in_transaction)
        self.con.execute("UPDATE auth_users SET last_seen_at='pending'");sc.resolve_one(self.con,'00132012');self.assertTrue(self.con.in_transaction);self.con.rollback()
        self.assertEqual(self.con.execute('SELECT last_seen_at FROM auth_users').fetchone()[0],'initial')

    def test_concurrent_readers_share_only_validated_pure_result(self):
        barrier=threading.Barrier(4)
        def read():
            c=sqlite3.connect(self.path);c.row_factory=sqlite3.Row;barrier.wait()
            try:return sc.resolve_one(c,'00132012')
            finally:c.close()
        with patch.object(sc,'classify',wraps=sc.classify)as classify,ThreadPoolExecutor(max_workers=4)as pool:
            values=list(pool.map(lambda _:read(),range(4)));self.assertEqual(classify.call_count,1)
        self.assertTrue(all(v==values[0]for v in values))

    def test_other_process_commit_is_seen_and_restart_has_no_global_ranking(self):
        before=sc.resolve_one(self.con,'00132012')
        text="import sqlite3,sys; c=sqlite3.connect(sys.argv[1]);c.execute(\"UPDATE submissions SET raw_json='{}' WHERE id='a'\");c.commit();c.close()"
        subprocess.run([sys.executable,'-B','-c',text,str(self.path)],check=True,capture_output=True)
        self.assertNotEqual(sc.resolve_one(self.con,'00132012'),before)
        text="import sqlite3,json,sys;import supplier_classification as s;c=sqlite3.connect(sys.argv[1]);c.row_factory=sqlite3.Row;q=[];c.set_trace_callback(q.append);r=s.resolve_one(c,'00132012');print(json.dumps({'result':r,'global':any('ROW_NUMBER'in x.upper()for x in q)}));c.close()"
        env=os.environ.copy();env['PYTHONPATH']=str(ROOT)
        p=subprocess.run([sys.executable,'-X','utf8','-B','-c',text,str(self.path)],env=env,cwd=ROOT,capture_output=True,check=True)
        v=json.loads(p.stdout);self.assertFalse(v['global']);self.assertEqual(v['result'],sc.resolve_one(self.con,'00132012'))

    def test_minimal_schema_without_publication_date(self):
        c=sqlite3.connect(':memory:');c.row_factory=sqlite3.Row
        try:
            c.execute('CREATE TABLE submissions(supplier_code TEXT,id TEXT,raw_json TEXT)');c.execute("INSERT INTO submissions VALUES('00000001','a','{}')")
            self.assertEqual(sc.build_index(c),previous_oracle().build_index(c));self.assertEqual(sc.resolve_one(c,'00000001'),sc.build_index(c)['00000001'])
        finally:c.close()

    def test_missing_submissions_schema_has_same_fallback(self):
        c=sqlite3.connect(':memory:')
        try:self.assertEqual(sc.build_index(c),{});self.assertEqual(sc.resolve_one(c,'00000001'),sc.classify('00000001'))
        finally:c.close()

    def test_unchanged_fresh_batch_reuses_verified_inputs_without_global_ranking(self):
        before=sc.build_index(self.con);trace=[];self.con.set_trace_callback(trace.append)
        try:self.assertEqual(sc.build_index(self.con),before)
        finally:self.con.set_trace_callback(None)
        self.assertFalse(any('ROW_NUMBER'in q.upper()for q in trace))

    def test_old_batch_transaction_cannot_borrow_newer_batch_cache(self):
        before=sc.build_index(self.con);self.con.execute('BEGIN');self.con.execute('SELECT COUNT(*)FROM submissions').fetchone()
        writer=sqlite3.connect(self.path);writer.row_factory=sqlite3.Row;writer.execute("UPDATE submissions SET raw_json='{}'WHERE id='a'");writer.commit()
        changed=sc.build_index(writer);writer.close();self.assertNotEqual(changed,before)
        self.assertEqual(sc.build_index(self.con),before);self.con.rollback();self.assertEqual(sc.build_index(self.con),changed)

    def test_batch_proof_rejects_same_transaction_uncommitted_update(self):
        before=sc.build_index(self.con)
        with sc._classification_snapshot(self.con)as snapshot:
            self.con.execute("UPDATE submissions SET raw_json='{}'WHERE id='a'")
            self.assertNotEqual(sc.resolve_many(self.con,_snapshot=snapshot),before)
        self.assertEqual(sc.build_index(self.con),before)

    def test_expired_snapshot_proof_cannot_return_cached_inputs(self):
        before=sc.build_index(self.con)
        with sc._classification_snapshot(self.con)as snapshot:pass
        self.change(country='DE');self.assertNotEqual(sc.resolve_many(self.con,_snapshot=snapshot),before)

    def test_manual_batch_resolver_uses_coherent_verified_snapshot(self):
        expected=manual.register_effective_entity_type_sql(self.con)('00132012')
        trace=[];self.con.set_trace_callback(trace.append)
        try:self.assertEqual(manual.register_effective_entity_type_sql(self.con)('00132012'),expected)
        finally:self.con.set_trace_callback(None)
        self.assertFalse(any('ROW_NUMBER'in q.upper()for q in trace))

if __name__=='__main__':unittest.main(verbosity=2)
