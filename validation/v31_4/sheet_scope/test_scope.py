"""Scoped-source negatives and native-equivalence proofs, synthetic only."""
import gzip,json,os,unittest
from pathlib import Path
from unittest.mock import patch
import core as c
import evidence as proof

class ScopeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root=c.ROOT/'evidence'/os.environ.get('PQM_SCOPE_TEST_LABEL','unit-1');cls.root.mkdir(parents=True,exist_ok=False)
        c.bootstrap(cls.root/'work')
    def setUp(self):
        self.out=self.root/self._testMethodName;self.out.mkdir()
        self.book=c.Book(self.out/'fixture',fop=10,legal=12,scenario='conflicts',unmatched=1)
        self.con,self.counts=c.fixture(self.book,warm=40);self.book.generate(1);self.s=c.Session(self.book)
    def tearDown(self):self.con.close()
    def rows(self):return list(proof.db_rows(self.con))
    def plans(self,scope):
        capture={}
        p=self.s.preview(scope,observe=lambda data:capture.update(items=data['items'],summary=data['summary']))
        return p,capture
    def test_exact_selected_plans_match_global_and_input_coverage_is_bounded(self):
        _,global_=self.plans('all');self.book.trace.clear()
        for scope in c.engine.SHEETS:
            _,selected=self.plans(scope)
            self.assertEqual([x for x in global_['items'] if x['source_sheet']==scope],selected['items'])
        self.assertEqual([(x['sheet'],x['range']) for x in self.book.trace],
            [('ФОП','A:O'),('ЮО','B:B'),('ЮО','A:O'),('ФОП','B:B')])
    def test_zeros_passport_unknown_other_and_manual_mismatch_are_preserved(self):
        _,g=self.plans('all');items={x['supplier_code']:x for x in g['items']}
        for value in ('0012345678','00123456','МС123456'):
            self.assertIn(value,items);self.assertTrue(items[value]['matched'])
        self.assertTrue(self.counts['routing_mismatches']);self.assertTrue(self.counts['unknown']);self.assertTrue(self.counts['other_types'])
        _,f=self.plans('ФОП');self.assertEqual(len(f['items']),10)
        unmatched=c.Book.code(self.book,'ФОП',9)
        item=next(x for x in f['items'] if x['supplier_code']==unmatched)
        self.assertFalse(item['apply_allowed']);self.assertEqual(item['row_state'],'skipped')
    def test_inside_and_cross_sheet_duplicates_are_global_native_conflicts(self):
        code=self.book.code('ФОП',0)
        f=self.book.values('ФОП',2,1);f[1]=code;self.book.overrides[('ФОП',3)]=f
        j=self.book.values('ЮО',2,1);j[1]=code;self.book.overrides[('ЮО',3)]=j;self.book.generate(1)
        _,g=self.plans('all');_,fop=self.plans('ФОП');_,legal=self.plans('ЮО')
        for scope,p in [('ФОП',fop),('ЮО',legal)]:
            self.assertEqual([x for x in g['items'] if x['source_sheet']==scope],p['items'])
        dupe=[x for x in fop['items'] if x['supplier_code']==code]
        self.assertEqual(len(dupe),2);self.assertTrue(all('duplicate_supplier_code' in x['conflicts'] for x in dupe))
    def test_scoped_plans_preserve_native_date_officer_and_manager_rules(self):
        dates=['','2026-11-29','2026-11-30','2026-11-30T08:51:48+02:00','2026-12-01T08:51:48+02:00','bad-date']
        for sheet in c.engine.SHEETS:
            for index,date in enumerate(dates):
                row=self.book.values(sheet,index,1);row[8]=date
                row[11]='' if index%2 else 'Інша УО';row[3]='ТЕСТОВИЙ КЕРІВНИК' if index%3 else ''
                self.book.overrides[(sheet,index+1)]=row
        self.book.generate(1);_,global_=self.plans('all')
        for sheet in c.engine.SHEETS:
            _,scoped=self.plans(sheet)
            self.assertEqual([r for r in global_['items'] if r['source_sheet']==sheet],scoped['items'])
    def test_foreign_column_uses_native_formatted_text_decoder(self):
        path=self.book.path/'legal-ids.json';data=json.loads(path.read_bytes())
        cell=data['sheets'][0]['data'][0]['rowData'][1]['values'][0]
        cell['effectiveValue']={'numberValue':123456};cell['formattedValue']='00123456'
        path.write_text(json.dumps(data,ensure_ascii=False),encoding='utf8')
        source,_=c.load_source(self.book,'ФОП')
        self.assertTrue(source['source_fingerprint'])
        with patch.object(c.server,'google_edr_effective_enabled',new=lambda:True),patch.object(c.server,'_google_access_token',new=lambda:'synthetic'),patch.object(c.server.urllib.request,'urlopen',new=self.book.opener):
            decoded=c.id_reader()('ЮО')
        self.assertEqual(decoded[1][0],'00123456')
    def test_new_cross_sheet_duplicate_after_preview_blocks_before_writes(self):
        p,_=self.plans('ФОП');before=self.rows()
        extra=self.book.values('ЮО',1,1);extra[1]=self.book.code('ФОП',0)
        self.book.extra_rows['ЮО']=[extra];self.book.generate(1)
        with self.assertRaisesRegex(RuntimeError,'Source changed'):self.s.apply('ФОП',p)
        self.assertEqual(before,self.rows());self.assertIsNone(self.s.gate.active)
    def test_cross_sheet_duplicate_excel_details_union_matches_global(self):
        from collections import Counter
        row=self.book.values('ЮО',2,1);row[1]=self.book.code('ФОП',0);row[13]='ІНША НАЗВА ДУБЛІКАТА'
        self.book.overrides[('ЮО',3)]=row;self.book.generate(1)
        details={}
        for scope,name in [('all','global'),('ФОП','fop'),('ЮО','legal')]:
            p,_=self.plans(scope);path=self.out/(name+'.xlsx');self.s.export(scope,p['snapshot_id'],'conflicts',path)
            data=list(proof.workbook_rows(path));sheets=list(dict.fromkeys(r['sheet'] for r in data))
            self.assertEqual(len(sheets),2)
            details[scope]=Counter(c.digest(r) for r in data if r['sheet']==sheets[1] and not r['header'])
        self.assertEqual(details['all'],details['ФОП']+details['ЮО'])
    def test_source_change_blocks_selected_but_unselected_non_id_data_is_independent(self):
        p,_=self.plans('ФОП')
        foreign=self.book.values('ЮО',1,1);foreign[13]='foreign value changed'
        self.book.overrides[('ЮО',2)]=foreign;self.book.generate(1)
        self.s.apply('ФОП',p)
        p,_=self.plans('ЮО');before=self.rows()
        foreign[13]='own value changed';self.book.generate(1)
        with self.assertRaisesRegex(RuntimeError,'Source changed'):self.s.apply('ЮО',p)
        self.assertEqual(before,self.rows())
    def test_first_group_committed_second_stale_preserves_first(self):
        fop,_=self.plans('ФОП');self.s.apply('ФОП',fop)
        legal,_=self.plans('ЮО');first=[r for r in self.rows() if r['supplier_code'] in {self.book.code('ФОП',i) for i in range(10)}]
        self.con.execute('UPDATE supplier_edr_profiles SET full_name=? WHERE supplier_code=?',('manual change',self.book.code('ЮО',0)));self.con.commit()
        before=self.rows()
        with self.assertRaisesRegex(RuntimeError,'PQM state changed'):self.s.apply('ЮО',legal)
        self.assertEqual(before,self.rows())
        self.assertEqual(first,[r for r in self.rows() if r['supplier_code'] in {self.book.code('ФОП',i) for i in range(10)}])
    def test_second_group_sql_error_rolls_back_only_its_business_transaction(self):
        fop,_=self.plans('ФОП');self.s.apply('ФОП',fop)
        legal,_=self.plans('ЮО');before=self.rows()
        def fail(con):
            con.execute("CREATE TEMP TRIGGER scope_test_fail BEFORE UPDATE ON main.supplier_edr_profiles WHEN NEW.supplier_code='21000002' BEGIN SELECT RAISE(ABORT,'synthetic second group failure'); END")
        with self.assertRaisesRegex(Exception,'synthetic second group'):self.s.apply('ЮО',legal,fault=fail)
        self.assertEqual(before,self.rows());self.assertIsNone(self.s.gate.active)
        statuses=[r[0] for r in self.con.execute('SELECT status FROM supplier_edr_sync_log ORDER BY id')]
        self.assertEqual(statuses,['completed','failed'])
    def test_replay_never_fetches_or_applies_and_scope_key_mismatch_is_rejected(self):
        p,_=self.plans('ФОП');calls=len(self.book.trace)
        self.assertEqual(p,self.s.preview_replay('ФОП',p['key']));self.assertEqual(calls,len(self.book.trace))
        with self.assertRaises(c.slot.Rejected):self.s.preview('ЮО',key=p['key'])
        result=self.s.apply('ФОП',p);before=self.rows();calls=len(self.book.trace)
        self.assertEqual(result,self.s.apply('ФОП',p,key=result['key']))
        self.assertEqual(before,self.rows());self.assertEqual(calls,len(self.book.trace))
    def test_admin_scope_snapshot_and_removed_export_modes(self):
        p,_=self.plans('ФОП');calls=len(self.book.trace)
        self.s.role='officer'
        with self.assertRaises(PermissionError):self.s.preview('ФОП')
        self.s.role='admin'
        with self.assertRaises(c.review.SnapshotUnavailable):self.s.export('ЮО',p['snapshot_id'],'conflicts')
        for mode in ('planned','filtered'):
            with self.assertRaises(ValueError):self.s.export('ФОП',p['snapshot_id'],mode)
        self.assertEqual(calls,len(self.book.trace));self.assertIsNone(self.s.gate.active)
    def test_corrupt_snapshot_fails_without_google_and_slot_is_released(self):
        p,_=self.plans('ФОП');item=self.s.snapshots._items[p['snapshot_id']]
        self.s.snapshots._items[p['snapshot_id']]=(*item[:3],b'corrupt')
        calls=len(self.book.trace)
        with self.assertRaises(ValueError):self.s.export('ФОП',p['snapshot_id'],'conflicts')
        self.assertEqual(calls,len(self.book.trace));self.assertIsNone(self.s.gate.active)
    def test_native_slot_is_shared_between_scopes_and_facades(self):
        second=c.Session(self.book)
        self.assertIs(second.gate,self.s.gate)
        self.assertIs(second.snapshots,self.s.snapshots)
        with self.s.operation('ФОП',self.s.gate.key(),'preview',{}):
            with self.assertRaises(c.slot.Rejected):second.preview('ЮО')
        self.assertIsNone(self.s.gate.active)
        second.preview('ЮО')
    def test_partial_apply_excludes_unmatched_and_has_independent_audits(self):
        for scope in c.engine.SHEETS:
            p,_=self.plans(scope);result=self.s.apply(scope,p)
            cards=self.s.last['supplier_results']
            self.assertTrue(any(x.get('actual_result')=='partial_updated' for x in cards))
            self.assertTrue(any(not c.review.export_includes(x,'actual') for x in cards))
            self.assertFalse(result['export_error'])
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM supplier_edr_sync_log WHERE status='completed'").fetchone()[0],2)
        self.assertEqual(len(self.rows()),len(list(proof.db_rows(self.con))))

if __name__=='__main__':unittest.main(verbosity=2)
