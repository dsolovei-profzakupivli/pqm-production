import unittest,sqlite3,threading,time,json
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from validation.v31_4.fixtures import f,reset,contract,registry,classification
import edr_monitoring_projection as projection
import supplier_classification as types

class CacheTests(unittest.TestCase):
    def setUp(self):self.c=reset();self.addCleanup(self.c.close)
    def bundle(self):return f.server._edr_monitoring_bundle()
    def oracle(self):
        with contract.snapshot(f.server.DB_PATH,f.server._edr_monitoring_read_setup) as (c,s):
            return sorted(projection.build(c)['rows'],key=lambda r:r['supplier_code'])
    def equal(self):self.assertEqual(sorted(registry.thaw(self.bundle().rows),key=lambda r:r['supplier_code']),self.oracle())
    def write(self,sql,args=()):self.c.execute(sql,args);self.c.commit()
    def test_committed_relevant_and_read_your_writes(self):
        old=self.bundle();self.write("UPDATE supplier_edr_profiles SET full_name='NEW' WHERE supplier_code='11111111'")
        new=self.bundle();self.assertIsNot(old,new);self.equal();self.assertEqual(next(r for r in new.rows if r['supplier_code']=='11111111')['supplier_name'],'NEW')
    def test_100_auth_commits_no_rebuild(self):
        old=self.bundle();builds=registry.CACHE.metrics['builds']
        for i in range(100):self.write('UPDATE auth_users SET last_seen_at=? WHERE username=?',(str(i),'fixture'));self.assertIs(old,self.bundle())
        self.assertEqual(builds,registry.CACHE.metrics['builds'])
    def test_noop_ignore_wal_checkpoint(self):
        old=self.bundle()
        self.write('UPDATE supplier_edr_profiles SET full_name=full_name')
        self.write("INSERT OR IGNORE INTO supplier_edr_profiles(supplier_code) VALUES('11111111')")
        self.c.execute('PRAGMA wal_checkpoint(TRUNCATE)');self.assertIs(old,self.bundle())
    def test_transaction_rollback_and_savepoint(self):
        old=self.bundle();self.c.execute('SAVEPOINT s');self.c.execute("UPDATE supplier_edr_profiles SET full_name='PRIVATE'")
        self.assertIs(old,self.bundle());self.c.execute('ROLLBACK TO s');self.c.execute('RELEASE s');self.assertIs(old,self.bundle())
    def test_twenty_parallel_misses_one_builder(self):
        start=threading.Barrier(20);count=0;guard=threading.Lock();native=registry.load
        entered=threading.Event();release=threading.Event();waits=registry.CACHE.metrics['waits']
        def load(*a):
            nonlocal count
            with guard:count+=1
            entered.set()
            if not release.wait(5):raise AssertionError('Missing coordinator release')
            return native(*a)
        def request(_):start.wait();return self.bundle()
        with patch.object(registry,'load',side_effect=load),ThreadPoolExecutor(max_workers=20) as ex:
            futures=[ex.submit(request,i) for i in range(20)]
            try:
                self.assertTrue(entered.wait(3));until=time.monotonic()+3
                while registry.CACHE.metrics['waits']-waits<19 and time.monotonic()<until:time.sleep(.001)
                self.assertGreaterEqual(registry.CACHE.metrics['waits']-waits,19)
                self.assertEqual(count,1)
            finally:release.set()
            result=[future.result(5) for future in futures]
        self.assertEqual(count,1);self.assertTrue(all(x is result[0] for x in result))
    def test_lagging_key_reader_joins_new_ready_without_duplicate_generation(self):
        self.bundle();before=registry.CACHE.metrics['builds'];read=threading.Event();release=threading.Event();native=contract.current;lagged=[]
        def current(*a,**kw):
            state=native(*a,**kw)
            if threading.current_thread().name=='lagging-key' and not lagged:
                lagged.append(1);read.set()
                if not release.wait(5):raise AssertionError('Unreleased key reader')
            return state
        output=[];errors=[]
        def delayed():
            try:output.append(self.bundle())
            except BaseException as e:errors.append(e)
        with patch.object(contract,'current',side_effect=current):
            thread=threading.Thread(target=delayed,name='lagging-key');thread.start();self.assertTrue(read.wait(3))
            try:
                self.write("UPDATE supplier_edr_profiles SET full_name='NEW GENERATION'")
                ready=self.bundle()
            finally:release.set()
            thread.join(5);self.assertFalse(thread.is_alive());self.assertEqual(errors,[])
        self.assertEqual(registry.CACHE.metrics['builds']-before,1)
        self.assertIs(output[0],ready)
    def test_relevant_commit_during_build_retries_coherent(self):
        native=registry.load;calls=[]
        def load(c,s,d):
            result=native(c,s,d);calls.append(s.key)
            if len(calls)==1:
                self.write("UPDATE supplier_edr_profiles SET full_name='DURING'")
                self.write("UPDATE frameworks SET dk_code='NEW-DK'")
            return result
        with patch.object(registry,'load',side_effect=load):bundle=self.bundle()
        self.assertEqual(len(calls),2);self.assertTrue(all(r['supplier_name']=='DURING' for r in bundle.rows));self.assertTrue(all(v==frozenset({'NEW-DK'}) for v in bundle.dk.values()));self.equal()
    def test_auth_commit_during_build_no_retry(self):
        native=registry.load;calls=[]
        def load(*a):
            calls.append(1);result=native(*a);self.write("UPDATE auth_users SET last_seen_at='during'");return result
        with patch.object(registry,'load',side_effect=load):self.bundle()
        self.assertEqual(len(calls),1)
    def test_continuous_changes_bounded_three_attempts(self):
        native=registry.load;calls=[]
        def load(*a):
            calls.append(1);result=native(*a);self.write('UPDATE supplier_edr_profiles SET full_name=?',(str(len(calls)),));return result
        with patch.object(registry,'load',side_effect=load),self.assertRaises(contract.Unavailable):self.bundle()
        self.assertEqual(len(calls),3);self.assertIsNone(registry.CACHE.flight);self.equal()
    def test_failure_no_stale_fallback_recovery(self):
        old=self.bundle();self.write("UPDATE supplier_edr_profiles SET full_name='CHANGED'")
        with patch.object(registry,'load',side_effect=ValueError('injected')),self.assertRaises(contract.Unavailable):self.bundle()
        self.assertIsNone(registry.CACHE.flight);self.assertIsNot(old,self.bundle())
    def test_wait_timeout_does_not_release_live_owner(self):
        entered=threading.Event();release=threading.Event();native=registry.load
        def load(*args):entered.set();release.wait(3);return native(*args)
        with patch.object(registry,'load',side_effect=load),ThreadPoolExecutor(2) as ex:
            future=ex.submit(self.bundle);self.assertTrue(entered.wait(2))
            with self.assertRaises(contract.Unavailable):registry.CACHE.get(f.server.DB_PATH,None,load,budget=.02)
            self.assertIsNotNone(registry.CACHE.flight)
            release.set();future.result(4)
        self.assertIsNone(registry.CACHE.flight)
    def test_missing_trigger_fails_closed_and_recovers(self):
        self.bundle();name=next(k for k in contract.PLAN['objects'] if k!=contract.TABLE)
        self.write('DROP TRIGGER '+name)
        with self.assertRaises(contract.Unavailable):self.bundle()
        self.write(contract.PLAN['objects'][name]);self.equal()
    def test_epoch_changes_generation(self):
        old=self.bundle();self.write('UPDATE '+contract.TABLE+" SET epoch='new-epoch'");self.assertIsNot(old,self.bundle())
    def test_immutable_cached_objects_and_pagination(self):
        bundle=self.bundle()
        with self.assertRaises(TypeError):bundle.rows[0]['supplier_name']='MUTATION'
        with self.assertRaises(TypeError):bundle.dk['11111111']=set()
        result=f.server.list_edr_monitoring({'sort':['supplier_name'],'direction':['desc']});json.dumps(result)
        result['items'][0]['supplier_name']='client';self.assertIs(bundle,self.bundle());self.equal()
    def test_dk_filter_uses_same_bundle(self):
        bundle=self.bundle()
        with patch.object(f.server,'_edr_monitoring_dk_map',side_effect=AssertionError('second generation')):
            result=f.server.list_edr_monitoring({'dk_code':['44530000-4']})
            codes=f.server.edr_monitoring_filtered_codes({'dk_code':['44530000-4']})
        self.assertEqual(result['total'],2);self.assertEqual(len(codes),2)
    def test_csv_filter_and_content_keep_same_generation(self):
        bundle=self.bundle();codes=f.server.edr_monitoring_filtered_codes({'dk_code':['44530000-4']},bundle=bundle)
        self.write("UPDATE supplier_edr_profiles SET full_name='AFTER-CSV-SELECTION'")
        with patch.object(f.server,'_edr_monitoring_bundle',side_effect=AssertionError('second generation')):
            body=f.server.edr_monitoring_export_csv(codes,bundle=bundle).decode('utf-8-sig')
        self.assertNotIn('AFTER-CSV-SELECTION',body);self.assertIn('11111111',body)
        self.assertTrue(all(r['supplier_name']=='AFTER-CSV-SELECTION' for r in self.bundle().rows))
    def test_preview_and_conflicts_xlsx_remain_frozen_after_registry_change(self):
        import copy
        from io import BytesIO
        from openpyxl import load_workbook
        import edr_review_exports as review
        source=f.snapshot(f.row('11111111',name='GOOGLE OTHER',checked='2026-09-02T00:00:00+03:00'))
        with patch.object(f.server,'SANDBOX_MODE',True),patch.object(f.server,'supplier_edr_source_snapshot',return_value=source):
            preview=f.server.supplier_edr_sync_preview()
        store=review.Snapshots();owner=('synthetic','session');token=store.put(preview['suppliers'],owner)
        original=copy.deepcopy(store.get(token,owner,'preview'))
        def workbook():
            data=f.server.supplier_edr_preview_xlsx({'mode':'conflicts','suppliers':store.for_export(token,owner,'conflicts')})
            book=load_workbook(BytesIO(data),read_only=True)
            try:return {sheet.title:list(sheet.values) for sheet in book}
            finally:book.close()
        before=workbook();self.bundle();self.write("UPDATE supplier_edr_profiles SET full_name='NEW COMMITTED VALUE'");self.bundle()
        self.assertEqual(store.get(token,owner,'preview'),original);self.assertEqual(workbook(),before)
    def test_api_filters_sorts_kpis_match_original_frozen_transform(self):
        import ast,copy
        from validation.v31_4.test_integrity import baseline
        tree=ast.parse(baseline('server.py'))
        names={'_filter_edr_monitoring_rows','list_edr_monitoring'}
        nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
        bundle=self.bundle();ns=dict(f.server.__dict__)
        ns['_edr_monitoring_rows']=lambda:registry.thaw(bundle.rows)
        ns['_edr_monitoring_dk_map']=lambda:registry.thaw(bundle.dk)
        exec(compile(ast.Module(nodes,type_ignores=[]),'frozen-original-api-transform','exec'),ns)
        params=[{}, {'page':['2'],'size':['10']}, {'size':['500']}]
        for sort in ['freshness','supplier_code','supplier_name','edr_full_name','edr_short_name','manager_name','edr_status','prozorro_status','termination_details','latest_application_date','verification_date','verification_officer','google_note']:
            for direction in ['asc','desc']:params.append({'sort':[sort],'direction':[direction]})
        for key,values in {'search':['11111111','ПРИКЛАД','absent'],'dk_code':['44530000-4','missing'],'entity_type':['legal_entity','unknown','invalid'],'freshness':['lt30','gt30','gt60','gt90','not_current','not_checked'],'edr_full_name':['filled','missing','invalid'],'edr_short_name':['filled','missing'],'edr_names':['complete','missing_any','missing_full','missing_short','invalid'],'verification_from':['2026-01-01','2027-01-01'],'verification_to':['2026-01-01','2027-01-01'],'application_from':['2026-01-01','2027-01-01'],'application_to':['2026-01-01','2027-01-01'],'prozorro_status':['Активний','Неактивний'],'edr_status':['Зареєстровано','unknown']}.items():
            params.extend({key:[value]} for value in values)
        for query in params:
            with self.subTest(query=query):
                try:expected=ns['list_edr_monitoring'](query)
                except ValueError as e:
                    with self.assertRaisesRegex(ValueError,str(e)):f.server.list_edr_monitoring(query)
                else:
                    actual=f.server.list_edr_monitoring(query);expected.pop('elapsed_ms');actual.pop('elapsed_ms');self.assertEqual(actual,expected)
        self.assertIs(bundle,self.bundle());print('ORIGINAL_API_TRANSFORM_CASES',len(params))
    def test_writer_classification_never_publishes_private(self):
        committed=types.build_index(self.c);old=classification._ready.copy()
        self.c.execute("UPDATE submissions SET raw_json='{}'")
        private=types.build_index(self.c);self.assertNotEqual(private,committed);self.assertEqual(old,classification._ready)
        self.c.rollback();self.assertEqual(committed,types.build_index(self.c))
    def test_non_registry_classification_guard_failure_uses_uncached_without_publication(self):
        expected=types.build_index(self.c);ready=dict(classification._ready)
        name=next(k for k in contract.PLAN['objects'] if k!=contract.TABLE)
        self.write('DROP TRIGGER '+name)
        self.assertEqual(types.build_index(self.c),expected);self.assertEqual(classification._ready,ready)
        with self.assertRaises(contract.Unavailable):self.bundle()
        self.write(contract.PLAN['objects'][name])
    def test_classification_scopes_separate(self):
        self.write("UPDATE qualifications SET status='pending'")
        all_rows=types.build_index(self.c);decided=types.build_index(self.c,qualification_statuses=('active','unsuccessful'))
        self.assertEqual(len(all_rows),2);self.assertEqual(len(decided),0);self.assertLessEqual(len(classification._ready),2)
    def test_classification_commit_mid_build_retries(self):
        native=types._build_index_uncached;calls=[]
        def build(*args,**kwargs):
            result=native(*args,**kwargs);calls.append(1)
            if len(calls)==1:self.write("UPDATE submissions SET raw_json='{}'")
            return result
        with patch.object(types,'_build_index_uncached',side_effect=build):self.bundle()
        self.assertEqual(len(calls),2);self.equal()
    def test_full_unchanged_summary_sync_one_extra_build(self):
        self.c.execute("INSERT INTO supplier_registry_summary(supplier_code,supplier_name,refreshed_at) VALUES('11111111','same','fixture')");self.c.commit()
        self.bundle();n=registry.CACHE.metrics['builds']
        self.write('DELETE FROM supplier_registry_summary');self.write("INSERT INTO supplier_registry_summary(supplier_code,supplier_name,refreshed_at) VALUES('11111111','same','fixture')")
        new=self.bundle()
        for _ in range(5):self.assertIs(new,self.bundle())
        self.assertEqual(registry.CACHE.metrics['builds']-n,1)

if __name__=='__main__':unittest.main()
