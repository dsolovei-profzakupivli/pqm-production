"""V31.3.2 current contract. Historical suites/files remain unchanged."""
import ast
import copy
import hashlib
import json
import os
from pathlib import Path
import random
import subprocess
import unittest
import zlib
from io import BytesIO
from unittest.mock import patch

from validation import test_v313_exports as base
from validation import test_v3131_resources as old
from validation import test_v313_followup as followup
import edr_json_stream as stream
import edr_resource_slot as slot
import edr_review_exports as review
from openpyxl import load_workbook
server, sync = base.server, base.sync
ROOT=Path(__file__).resolve().parents[1]
AUTHORIZED_WAL_REVISION_AST_SHA256='6d090e6063577d4ae9eeda03681b1870bd9c336a917e815bab30afc0c536f014'
BASELINES_SHA256='f48690d2d6e64dfb663a1338c01f115ccfd9761e88fb2bfa5073f0e77ad71d23'

def baselines():
    raw=(ROOT/'validation/v3132-baselines.json').read_text(encoding='utf-8').replace('\r\n','\n').encode('utf-8')
    if hashlib.sha256(raw).hexdigest()!=BASELINES_SHA256:raise AssertionError('V31.3.2 baseline fixture integrity')
    return json.loads(raw)


def actual_card(code='00000001'):
    card=base.mixed(code)
    for d in card['changes']:
        if d['action']=='update':
            d.update(action='applied',actual_value=d['planned_pqm_value'])
    return review.decorate([card],actual=True)[0]


class StreamTests(unittest.TestCase):
    def test_json_and_hash_exact_bytes_unicode_escapes_offsets_numbers(self):
        samples=[{},[],None,{'text':'ЄДР \"[]{}\\\n😀'*20000,'values':[None,True,False,1,1.5,-0.0]},
                 [{'nested':{'z':[1,2], 'a':'00123456'},'date':'2026-10-25T03:30:00+03:00'}]*100]
        for data in samples:
            for opts in ({'ensure_ascii':False}, {'ensure_ascii':False,'sort_keys':True,'default':str,'separators':(',',':')}):
                expected=json.dumps(data,**opts).encode()
                parts=list(stream.encode(data,**opts))
                self.assertEqual(b''.join(parts),expected)
                self.assertTrue(all(len(p)<=stream.CHUNK+65536 for p in parts))
                self.assertEqual(stream.digest(data,**opts),hashlib.sha256(expected).hexdigest())

    def test_native_digest_matches_previous_function(self):
        source=baselines()['digest_source']
        fn=next(n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name=='preview_state_digest')
        namespace={'hashlib':hashlib,'json':json}
        exec(compile(ast.Module(body=[fn],type_ignores=[]),'old-digest','exec'),namespace)
        con=base.reset();self.addCleanup(con.close)
        base.supplier(con,'00000001',active=True,status='Зареєстровано',checked='2026-11-30',name='Стара');con.commit()
        for source in (base.snapshot(base.row('00000001',name='Нова',checked='2026-11-30T12:00:00+02:00')),
                       base.snapshot(base.row('00000001',name='Нова',checked='2026-11-30'))):
            preview=sync.build_preview(con,source,sandbox_mode=True)
            self.assertEqual(sync.preview_state_digest(preview),namespace['preview_state_digest'](preview))

    def test_source_fingerprint_exact_bytes_and_full_normalization(self):
        namespace=dict(vars(sync))
        exec(compile(baselines()['source_snapshot_source'],'old-source','exec'),namespace)
        old=namespace['source_snapshot']
        for checked in ('2026-10-25T03:30:00+03:00','2026-10-25T03:30:00+02:00','2027-03-28',45946.125,''):
            values={'ЮО':[list(sync.HEADERS),base.row('00123456',checked=checked,note='ЄДР \"[]{}\\ 😀')], 'ФОП':[list(sync.HEADERS)]}
            self.assertEqual(sync.source_snapshot(values,spreadsheet_id='synthetic'),old(values,spreadsheet_id='synthetic'))
            truncated=copy.deepcopy(values);truncated['ЮО'][1]=truncated['ЮО'][1][:9]
            self.assertEqual(sync.source_snapshot(truncated),old(truncated))

    def test_receipt_bounded_decompression_and_overflow_fails_closed(self):
        gate=slot.Coordinator(cache_bytes=16384);owner=('a','b');lease=gate.acquire(owner,gate.key(),'preview',{})
        data={'huge':'абв'*200000}
        length,compressed=gate.save_chunks(lease,stream.encode(data,ensure_ascii=False),200,[])
        expected=json.dumps(data,ensure_ascii=False).encode()
        self.assertEqual(length,len(expected));parts=list(stream.decompress(compressed))
        self.assertEqual(b''.join(parts),expected);self.assertLessEqual(max(map(len,parts)),65536)
        lease.release();key=gate.key();lease=gate.acquire(owner,key,'preview',{})
        raw=random.Random(15).randbytes(100000)
        length,compressed=gate.save_chunks(lease,(raw[i:i+8192] for i in range(0,len(raw),8192)),200,[])
        self.assertIsNone(compressed);self.assertEqual(length,len(raw));lease.release()
        with self.assertRaises(slot.Rejected):gate.acquire(owner,key,'preview',{})
        self.assertLessEqual(sum(len(v.get('response',b'')) for v in gate.records.values()),16384)

    def test_snapshot_bytes_selection_isolation_and_quota(self):
        cards=review.decorate([base.mixed('00000001'),{**base.mixed('00000002'),'conflicts':[]}])
        cards[0]['nested']={'text':'\"\\}{][] ЄДР 😀','list':[{},[]]}
        store=review.Snapshots();owner=('a','b');token=store.put(cards,owner)
        self.assertEqual(store._raw(token,owner,'preview'),json.dumps(cards,ensure_ascii=False,separators=(',',':')).encode())
        self.assertEqual(list(stream.array_objects(store._raw(token,owner,'preview'))),cards)
        with patch.object(store,'get',side_effect=AssertionError('whole decode forbidden')):
            selected=store.for_export(token,owner,'conflicts')
        self.assertEqual([c['supplier_code'] for c in selected],['00000001'])
        selected[0]['changes'].clear();self.assertTrue(store.for_export(token,owner,'conflicts')[0]['changes'])
        with self.assertRaises(review.SnapshotUnavailable):store.for_export(token,('other','b'),'conflicts')
        with self.assertRaises(review.SnapshotUnavailable):review.Snapshots(max_bytes=10).put(cards,owner)

    def test_actual_requires_changed_supplier_field_not_status_or_technical(self):
        good=actual_card();self.assertTrue(review.export_includes(good,'actual'))
        for changes in ([],[{'field':'synced_at','action':'applied','current_pqm_value':'a','actual_value':'b'}],
                        [{'field':'short_name','action':'applied','current_pqm_value':'same','actual_value':'same'}],
                        [{'field':'short_name','action':'blocked','current_pqm_value':'a','actual_value':'b'}]):
            self.assertFalse(review.export_includes({**good,'actual_result':'updated','changes':changes},'actual'))
        cleared={**good,'changes':[{'field':'short_name','action':'applied','current_pqm_value':'old','actual_value':''}]}
        self.assertTrue(review.export_includes(cleared,'actual'))

    def test_ui_only_two_exports_other_filters_unchanged(self):
        html=(ROOT/'index.html').read_text(encoding='utf-8');js=(ROOT/'app.js').read_text(encoding='utf-8')
        for name in ('supplierEdrPlannedExport','supplierEdrFilteredExport'):
            self.assertNotIn(name,html);self.assertNotIn(name,js)
        self.assertIn('supplierEdrConflictExport',html);self.assertIn('supplierEdrApplyExport',html)
        self.assertIn('function currentSupplierEdrReviewRows(',js)

    def test_business_sql_monitoring_and_storage_limits_unchanged(self):
        expected=baselines()
        source=(ROOT/'edr_sync_v2.py').read_text(encoding='utf-8')
        fn=next(n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name=='apply')
        boundary=next(i for i,n in enumerate(fn.body) if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='ready' for t in n.targets))
        self.assertEqual(ast.dump(ast.Module(body=fn.body[:boundary],type_ignores=[]),include_attributes=False),expected['apply_execution_ast'])
        sql=[n.value for n in ast.walk(ast.parse(source)) if isinstance(n,ast.Constant) and isinstance(n.value,str) and n.value.lstrip().upper().startswith(('SELECT ','UPDATE ','INSERT ','DELETE ','ALTER ','CREATE '))]
        self.assertEqual(sql,expected['sql'])
        server_source=(ROOT/'server.py').read_text(encoding='utf-8')
        for name,tree in expected['monitoring'].items():
            node=next(n for n in ast.parse(server_source).body if isinstance(n,ast.FunctionDef) and n.name==name)
            actual=ast.dump(node,include_attributes=False)
            if name == '_edr_monitoring_revision':
                self.assertEqual(hashlib.sha256(actual.encode()).hexdigest(),AUTHORIZED_WAL_REVISION_AST_SHA256)
            else:
                self.assertEqual(actual,tree)
        store=review.Snapshots()
        for key,value in {'ttl':1800,'max_bytes':128*1024*1024,'max_items':8}.items():
            self.assertEqual(getattr(store,key),value)
        original=base.mixed();saved=copy.deepcopy(original)
        review.decorate([original]);self.assertEqual(original,saved)
        owned=[base.mixed()];self.assertIs(review.decorate(owned,owned=True),owned)


    def test_xlsx_cells_released_on_success_and_save_error(self):
        from openpyxl import Workbook
        import openpyxl
        books=[]
        def book():
            result=Workbook();books.append(result);return result
        with patch.object(server,'SANDBOX_MODE',True),patch.object(openpyxl,'Workbook',side_effect=book):
            server.supplier_edr_preview_xlsx({'mode':'conflicts','suppliers':review.decorate([base.mixed()])})
        self.assertTrue(books);self.assertTrue(all(not sheet._cells for sheet in books[0].worksheets))
        def failed_book():
            result=book()
            result.save=lambda out:(_ for _ in ()).throw(OSError('synthetic archive failure'))
            return result
        with patch.object(server,'SANDBOX_MODE',True),patch.object(openpyxl,'Workbook',side_effect=failed_book):
            with self.assertRaises(OSError):server.supplier_edr_preview_xlsx({'mode':'conflicts','suppliers':review.decorate([base.mixed()])})
        self.assertTrue(all(not sheet._cells for sheet in books[-1].worksheets))



class HTTP(old.ResourceHTTP):
    def test_all_xlsx_modes_exact_replay_and_different_selection_rejected(self):
        for mode in ('conflicts','actual'):
            cards=review.decorate([base.mixed()]) if mode=='conflicts' else [actual_card()]
            token=self.store.put(cards,self.owner,'actual' if mode=='actual' else 'preview')
            payload={'snapshot_id':token,'mode':mode};key=self.gate.key()
            with patch.object(server,'supplier_edr_preview_xlsx',wraps=server.supplier_edr_preview_xlsx) as build:
                first=self.call(payload,'/api/supplier-edr-sync/conflicts.xlsx',key)
                self.assertEqual(first[0],200,first[1][:200]);self.assertEqual(self.call(payload,'/api/supplier-edr-sync/conflicts.xlsx',key),first)
                self.assertEqual(build.call_count,1)
            self.assertEqual(self.call({**payload,'search':'other'},'/api/supplier-edr-sync/conflicts.xlsx',key)[0],409)

    def test_receipt_overflow_first_body_exact_retry_never_reexecutes(self):
        self.gate.cache_bytes=64
        data={'suppliers':review.decorate([base.mixed()]),'payload':'ЄДР'*1000}
        key=self.gate.key()
        with patch.object(server,'supplier_edr_sync_preview',return_value=data) as build:
            status,raw=self.call({},key=key)
            self.assertEqual(status,200)
            self.assertEqual(raw,json.dumps(data,ensure_ascii=False).encode())
            self.assertEqual(self.call({},key=key)[0],409)
            self.assertEqual(build.call_count,1)
        self.assertIsNone(self.gate.active)

    def test_removed_modes_rejected_before_decode_and_no_refetch(self):
        token=self.store.put(review.decorate([base.mixed()]),self.owner)
        with patch.object(self.store,'for_export',side_effect=AssertionError('must reject before decode')), \
             patch.object(server,'supplier_edr_source_snapshot',side_effect=AssertionError('no Google')):
            for mode in ('planned','filtered','unknown',''):
                status,raw=self.call({'snapshot_id':token,'mode':mode},'/api/supplier-edr-sync/conflicts.xlsx')
                self.assertEqual(status,409,raw)

    def test_selected_export_formats_dates_and_full_mixed_details(self):
        card=base.mixed();card['changes'][0]['google_value']='2026-10-25T03:30:00+03:00';card['supplier_code']='00000001'
        token=self.store.put(review.decorate([card]),self.owner)
        with patch.object(self.store,'get',side_effect=AssertionError('no complete decode')):
            status,raw=self.call({'snapshot_id':token,'mode':'conflicts'},'/api/supplier-edr-sync/conflicts.xlsx')
        self.assertEqual(status,200,raw[:200]);wb=load_workbook(BytesIO(raw));self.addCleanup(wb.close)
        self.assertEqual(wb.sheetnames,['Постачальники','Деталізація змін'])
        self.assertEqual(wb.worksheets[0].cell(2,1).value,'00000001');self.assertEqual(wb.worksheets[0].cell(2,1).data_type,'s')
        rows=list(wb.worksheets[1].values);self.assertEqual(len(rows),3)
        self.assertTrue(any('2026-10-25T03:30:00+03:00' in str(row) for row in rows))
        self.assertEqual(wb.worksheets[0].freeze_panes,'A2');self.assertEqual(wb.worksheets[0].cell(1,1).fill.fgColor.rgb,'00245B74')

    def test_native_partial_apply_committed_actual_and_rollback(self):
        code='41988921';checked='2026-11-30T08:51:48+02:00'
        base.supplier(self.con,code,active=True,status='Зареєстровано',checked=checked,name='Поточна назва')
        self.con.execute("UPDATE supplier_edr_profiles SET full_name='Поточна назва',short_name='' WHERE supplier_code=?",(code,));self.con.commit()
        source=base.snapshot(base.row(code,name='Конфліктна повна',short='Коротка',checked=checked))
        before=[tuple(row) for row in self.con.execute('SELECT * FROM supplier_edr_profiles')]
        self.con.execute('BEGIN IMMEDIATE')
        result=sync.apply(self.con,source,source['source_fingerprint'],confirmed=True,actor='synthetic',synced_at=checked,sandbox_mode=True)
        self.con.rollback()
        self.assertEqual([tuple(row) for row in self.con.execute('SELECT * FROM supplier_edr_profiles')],before)
        # Only the real worker can publish a committed actual token.
        preview=sync.build_preview(self.con,source,sandbox_mode=True)
        with patch.object(server,'supplier_edr_source_snapshot',return_value=source):
            server.supplier_edr_sync_worker(source['source_fingerprint'],'fixture',sync.preview_state_digest(preview),export_owner=self.owner)
        self.assertEqual(server.SUPPLIER_EDR_SYNC_STATE['stage'],'completed',server.SUPPLIER_EDR_SYNC_STATE)
        token=server.SUPPLIER_EDR_SYNC_STATE['_export_snapshot_id']
        status,raw=self.call({'snapshot_id':token,'mode':'actual'},'/api/supplier-edr-sync/conflicts.xlsx')
        self.assertEqual(status,200,raw[:200]);wb=load_workbook(BytesIO(raw));self.addCleanup(wb.close)
        rows=list(wb.worksheets[1].values)[1:]
        self.assertTrue(any(row[2]=='Скорочена назва з ЄДР' and row[7]=='Фактично збережено' for row in rows))
        self.assertTrue(any(row[2]=='Повна назва з ЄДР' and row[7]=='Заблоковано' for row in rows))
        saved=self.con.execute('SELECT full_name,short_name FROM supplier_edr_profiles WHERE supplier_code=?',(code,)).fetchone()
        self.assertEqual(tuple(saved),('Поточна назва','Коротка'))
        self.assertEqual(server.SUPPLIER_EDR_SYNC_STATE['last_supplier_results'][0]['result_label'],'Частково оновлено')

    def test_actual_excludes_noops_skips_and_technical_receipts(self):
        changed=actual_card('00000001');unchanged={**changed,'supplier_code':'00000002','changes':[],'actual_result':'unchanged'}
        technical={**changed,'supplier_code':'00000003','changes':[{'field':'synced_at','action':'applied','current_pqm_value':'a','actual_value':'b'}]}
        token=self.store.put([changed,unchanged,technical],self.owner,'actual')
        status,raw=self.call({'snapshot_id':token,'mode':'actual'},'/api/supplier-edr-sync/conflicts.xlsx')
        self.assertEqual(status,200);wb=load_workbook(BytesIO(raw));self.addCleanup(wb.close)
        self.assertEqual(wb.worksheets[0].max_row,2)

    def test_typical_15227_selection(self):
        preview=[];actual=[]
        for i in range(15227):
            code=str(20000000+i);card=base.mixed(code)
            if i>=332:card['conflicts']=[]
            preview.append(card)
            result=actual_card(code)
            if not 332<=i<1524:result['changes']=[]
            actual.append(result)
        for mode,cards,expected in [('conflicts',preview,332),('actual',actual,1192)]:
            token=self.store.put(cards,self.owner,'preview' if mode=='conflicts' else 'actual')
            with patch.object(self.store,'get',side_effect=AssertionError('no full decode')):
                status,raw=self.call({'snapshot_id':token,'mode':mode},'/api/supplier-edr-sync/conflicts.xlsx')
            self.assertEqual(status,200,raw[:100]);wb=load_workbook(BytesIO(raw),read_only=True)
            self.assertEqual(wb.worksheets[0].max_row,expected+1);wb.close()



if __name__=='__main__':unittest.main()
