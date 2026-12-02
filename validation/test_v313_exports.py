"""V31.3 synthetic export/UI contracts; no external network or Live database."""
import ast
import base64
import copy
import hashlib
import hmac
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from contextlib import contextmanager
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'validation/v31_1'))
from fixtures import server, sync, reset, supplier, row, snapshot, PASSWORD
import auth_access
import edr_review_exports as review
from openpyxl import load_workbook


def mixed(code='00000001'):
    return {'supplier_code':code, 'supplier_name':'Синтетична назва', 'matched':True,
            'existing_profile':True, 'bucket':'conflict', 'ready_to_apply':True,
            'blocking_conflicts':[], 'field_conflicts':{'full_name':'same_day_name_precision_conflict'},
            'conflicts':['same_day_name_precision_conflict'], 'planned_fields':['short_name'],
            'changes':[{'field':'full_name','action':'blocked', 'current_pqm_value':'Поточна',
                        'google_value':'Інша','planned_pqm_value':'Поточна',
                        'reason':'same_day_precision_mismatch'},
                       {'field':'short_name','action':'update','current_pqm_value':'',
                        'google_value':'Коротка','planned_pqm_value':'Коротка',
                        'reason':'approved_field_plan'},
                       {'field':'conflict','action':'blocked','reason':['same_day_verification_precision_conflict']}]}


class SnapshotContracts(unittest.TestCase):
    def test_business_execution_and_monitoring_cache_are_unchanged(self):
        old=subprocess.check_output(['git','show','d457786dcd913e07f2624c06bd2f5e121771a0d8:edr_sync_v2.py'],cwd=ROOT).decode()
        new=(ROOT/'edr_sync_v2.py').read_text(encoding='utf-8')
        def execution(source):
            fn=next(n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name=='apply')
            boundary=next(i for i,n in enumerate(fn.body) if isinstance(n,ast.Assign) and
                          any(isinstance(t,ast.Name) and t.id=='ready' for t in n.targets))
            return ast.dump(ast.Module(body=fn.body[:boundary],type_ignores=[]),include_attributes=False)
        self.assertEqual(execution(old),execution(new))
        def sql(source):
            return [n.value for n in ast.walk(ast.parse(source)) if isinstance(n,ast.Constant) and isinstance(n.value,str)
                    and n.value.lstrip().upper().startswith(('SELECT ','UPDATE ','INSERT ','DELETE ','ALTER ','CREATE '))]
        self.assertEqual(sql(old),sql(new))
        old_server=subprocess.check_output(['git','show','d457786dcd913e07f2624c06bd2f5e121771a0d8:server.py'],cwd=ROOT).decode()
        new_server=(ROOT/'server.py').read_text(encoding='utf-8')
        for name in ('_edr_monitoring_rows','_edr_monitoring_revision','list_edr_monitoring','_filter_edr_monitoring_rows'):
            get=lambda text:ast.dump(next(n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef) and n.name==name),include_attributes=False)
            self.assertEqual(get(old_server),get(new_server),name)

    def test_immutable_scoped_expiring_and_bounded(self):
        clock=[0]
        store=review.Snapshots(ttl=3,max_items=2,max_bytes=20000,clock=lambda:clock[0])
        cards=review.decorate([mixed()]); original=copy.deepcopy(cards)
        token=store.put(cards,('user','session'))
        cards[0]['changes'].clear()
        self.assertEqual(store.get(token,('user','session'),'preview'),original)
        loaded=store.get(token,('user','session'),'preview');loaded[0]['supplier_code']='bad'
        self.assertEqual(store.get(token,('user','session'),'preview'),original)
        for owner,kind in [(('other','session'),'preview'),(('user','other'),'preview'),(('user','session'),'actual')]:
            with self.assertRaises(review.SnapshotUnavailable):store.get(token,owner,kind)
        with self.assertRaises(review.SnapshotUnavailable):store.get('missing',('user','session'),'preview')
        clock[0]=4
        with self.assertRaises(review.SnapshotUnavailable):store.get(token,('user','session'),'preview')
        first=store.put([],('u','s'));store.put([],('u','s'));store.put([],('u','s'))
        with self.assertRaises(review.SnapshotUnavailable):store.get(first,('u','s'),'preview')

    def test_six_available_seventy_one_blocked(self):
        cards=[]
        for i in range(77):
            c=mixed(str(i).zfill(8));c['changes']=c['changes'][:1]
            if i<6:c['changes'][0]['action']='update';c['conflicts']=[]
            cards.append(c)
        cards=review.decorate(cards)
        stats=review.metrics(cards,{})
        self.assertEqual(stats['full_name_change_suppliers'],6)
        for key,count in [('full_name__all',77),('full_name__available',6),('full_name__blocked',71),('full_name_change_suppliers',6)]:
            self.assertEqual(len(review.select(cards,key)),count)
        source=(ROOT/'app.js').read_text(encoding='utf-8')
        fn=source[source.index('function currentSupplierEdrReviewRows('):source.index('async function startSupplierEdrSync(')]
        script='const supplierEdrPreview='+json.dumps({'suppliers':cards})+';let supplierEdrReviewCategory="full_name_change_suppliers",supplierEdrReviewSearch="";'+fn+';console.log(currentSupplierEdrReviewRows().length);'
        proc=subprocess.run(['node','-'],input=script,text=True,capture_output=True,check=True)
        self.assertEqual(proc.stdout.strip(),'6')

    def test_partial_card_counts_and_ukrainian_xlsx(self):
        original=mixed();original['manager_change_kind']='real_identity_change'
        cards=review.decorate([original]);c=cards[0]
        self.assertEqual(len(original['changes']),3)
        self.assertEqual(c['review_counts'],{'available':1,'blocked':1,'skipped':0})
        self.assertEqual(c['result_label'],'Буде частково оновлено')
        self.assertEqual(len(c['changes']),2)
        for mode in ('filtered','planned','conflicts'):
            workbook=load_workbook(BytesIO(server.supplier_edr_preview_xlsx({'mode':mode,'suppliers':cards})))
            self.assertEqual(workbook.sheetnames,['Постачальники','Деталізація змін'])
            self.assertEqual(workbook['Постачальники'].cell(2,4).value,1)
            self.assertEqual(workbook['Постачальники'].cell(2,7).value,'Буде частково оновлено')
            self.assertEqual(workbook['Постачальники'].cell(2,1).number_format,'@')
            detail=list(workbook['Деталізація змін'].values)
            self.assertEqual(detail[2][3],'Бізнес-зміна')
            self.assertEqual(detail[2][7],'Зміна')
            self.assertIn(review.TIME_PRECISION_LABEL,detail[1][8])
            workbook.close()


class NativeRegistryPreview(unittest.TestCase):
    def test_native_preview_15227_unique_is_readonly_and_exceeds_old_transport_limit(self):
        con=reset();self.addCleanup(con.close)
        source_rows=[]
        for index in range(15227):
            code=str(20000000+index)
            supplier(con,code,active=True,name='ПОТОЧНА ПОВНА НАЗВА')
            source_rows.append(row(code,name='НОВА ПОВНА НАЗВА',short='НОВА КОРОТКА',
                                   checked='2026-11-30T08:51:48+02:00',note='x'*1500))
        con.commit();source=snapshot(*source_rows)
        original_db=server.db
        @contextmanager
        def readonly():
            with original_db() as connection:
                connection.execute('PRAGMA query_only=ON')
                yield connection
                self.assertEqual(connection.total_changes,0)
        with patch.object(server,'SANDBOX_MODE',True),patch.object(server,'db',readonly), \
             patch.object(server,'supplier_edr_source_snapshot',return_value=source):
            data=server.supplier_edr_sync_preview()
        self.assertEqual(len(data['suppliers']),15227)
        self.assertEqual(len({c['supplier_code'] for c in data['suppliers']}),15227)
        self.assertEqual(data['db_writes'],0);self.assertEqual(data['google_writes'],0)
        body_bytes=len(json.dumps({'suppliers':data['suppliers']},ensure_ascii=False).encode())
        self.assertGreater(body_bytes,20*1024*1024)
        print('V31.3 real synthetic native Preview:',json.dumps({'unique_suppliers':15227,'old_transport_bytes':body_bytes,'db_writes':0}))


class ExportHTTP(unittest.TestCase):
    def setUp(self):
        self.con=reset();self.addCleanup(self.con.close)
        auth_access.migrate(self.con);self.con.commit()
        for key,value in [('SANDBOX_MODE',True),('SAFE_MODE',True),('AUTH_ENABLED',True)]:
            self.enterContext(patch.object(server,key,value))
        self.enterContext(patch.object(server,'google_edr_effective_enabled',return_value=True))
        self.enterContext(patch.object(server,'sandbox_runtime',SimpleNamespace(attest_internal_target=lambda path,**kw:path),create=True))
        self.enterContext(patch.object(server,'SUPPLIER_EDR_SYNC_STATE',{'running':False}))
        self.store=review.Snapshots(max_bytes=128*1024*1024)
        self.enterContext(patch.object(review,'SNAPSHOTS',self.store))
        self.http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
        self.thread=threading.Thread(target=self.http.serve_forever,daemon=True);self.thread.start()
        self.addCleanup(self.shutdown)
        self.cookie='synthetic-v313-session'
        self.other_cookie='synthetic-v313-other-session'
        for token in (self.cookie,self.other_cookie):
            server.AUTH_SESSIONS[token]={'username':'fixture','expires_at':time.time()+600,
                'last_seen':time.time(),'last_seen_persisted':time.time()}
            self.addCleanup(server.AUTH_SESSIONS.pop,token,None)
        self.owner=('fixture',hmac.new(review.SESSION_SECRET,self.cookie.encode(),hashlib.sha256).hexdigest())

    def shutdown(self):
        self.http.shutdown();self.http.server_close();self.thread.join(3)

    def request(self,payload,path='/api/supplier-edr-sync/conflicts.xlsx',cookie=None):
        raw=json.dumps(payload,ensure_ascii=False).encode()
        req=urllib.request.Request(f'http://127.0.0.1:{self.http.server_port}'+path,data=raw,
            headers={'Content-Type':'application/json','Cookie':server.AUTH_COOKIE+'='+(cookie or self.cookie)},method='POST')
        try:r=urllib.request.urlopen(req,timeout=120)
        except urllib.error.HTTPError as e:r=e
        with r:return r.status,r.read(),len(raw)

    def test_preview_registration_and_short_export_do_not_refetch(self):
        data={'suppliers':review.decorate([mixed()]),'source_fingerprint':'a'*64}
        with patch.object(server,'supplier_edr_sync_preview',return_value=data):
            status,raw,_=self.request({},'/api/supplier-edr-sync/preview')
        self.assertEqual(status,200,raw)
        token=json.loads(raw)['export_snapshot_id']
        before=self.store.get(token,self.owner,'preview')
        with patch.object(server,'supplier_edr_source_snapshot',side_effect=AssertionError('Google fetch forbidden')), \
             patch.object(sync,'build_preview',side_effect=AssertionError('Preview rebuild forbidden')):
            for mode in ('filtered','planned','conflicts'):
                status,raw,size=self.request({'snapshot_id':token,'mode':mode})
                self.assertEqual(status,200,raw[:200]);self.assertLess(size,4096)
        self.assertEqual(self.store.get(token,self.owner,'preview'),before)
        for payload,cookie in [({'mode':'filtered'},self.cookie),({'snapshot_id':'bad','mode':'filtered'},self.cookie),
                              ({'snapshot_id':token,'mode':'filtered'},self.other_cookie),
                              ({'snapshot_id':token,'mode':'actual'},self.cookie),
                              ({'mode':'filtered','suppliers':[]},self.cookie)]:
            status,_,_=self.request(payload,cookie=cookie);self.assertEqual(status,404)
        status,_,_=self.request({'snapshot_id':token,'mode':'filtered','search':'x'*5000})
        self.assertEqual(status,413)
        self.store.ttl=-1
        token=self.store.put([],self.owner)
        status,_,_=self.request({'snapshot_id':token,'mode':'filtered'});self.assertEqual(status,404)

    def test_large_registry_all_modes_use_short_payload(self):
        raw_cards=[]
        for i in range(15227):
            c=mixed(str(i).zfill(8));c['diagnostic_padding']='x'*1500;raw_cards.append(c)
        cards=review.decorate(raw_cards)
        self.assertGreater(len(json.dumps(cards,ensure_ascii=False).encode()),20*1024*1024)
        token=self.store.put(cards,self.owner)
        with patch.object(server,'supplier_edr_source_snapshot',side_effect=AssertionError('Google forbidden')), \
             patch.object(sync,'build_preview',side_effect=AssertionError('Preview forbidden')):
            for mode in ('planned','conflicts','filtered'):
                status,body,size=self.request({'snapshot_id':token,'mode':mode})
                self.assertEqual(status,200,body[:100]);self.assertLess(size,256)
                workbook=load_workbook(BytesIO(body),read_only=True)
                self.assertEqual(workbook['Постачальники'].max_row,15228)
                self.assertEqual(workbook['Деталізація змін'].max_row,30455)
                workbook.close()
        # Actual evidence is generated only by confirmed synthetic Apply in a separate test.
        actual=review.decorate([{**c,'changes':[{**d,'action':'applied','actual_value':d['planned_pqm_value']}
                                 if d['action']=='update' else d for d in c['changes']]} for c in raw_cards],actual=True)
        actual_token=self.store.put(actual,self.owner,'actual')
        status,body,size=self.request({'snapshot_id':actual_token,'mode':'actual'})
        self.assertEqual(status,200,body[:100]);self.assertLess(size,256)
        workbook=load_workbook(BytesIO(body),read_only=True)
        self.assertEqual(workbook['Постачальники'].max_row,15228);workbook.close()

    def test_real_isolated_partial_apply_keeps_blocked_value_and_actual_report(self):
        checked='2026-11-30T08:51:48+02:00';code='41988921'
        supplier(self.con,code,active=True,status='Зареєстровано',checked=checked,name='Поточна назва')
        self.con.execute("UPDATE supplier_edr_profiles SET full_name='Поточна назва',short_name='' WHERE supplier_code=?",(code,))
        self.con.commit()
        source=snapshot(row(code,name='Конфліктна повна',short='Заповнена коротка',checked=checked))
        result=sync.apply(self.con,source,source['source_fingerprint'],confirmed=True,actor='synthetic-v313',
                          synced_at='2026-12-02T12:00:00+02:00',sandbox_mode=True)
        self.con.commit()
        saved=self.con.execute('SELECT full_name,short_name FROM supplier_edr_profiles WHERE supplier_code=?',(code,)).fetchone()
        self.assertEqual(tuple(saved),('Поточна назва','Заповнена коротка'))
        cards=review.decorate(result['supplier_results'],actual=True)
        self.assertEqual(cards[0]['result_label'],'Частково оновлено')
        self.assertEqual(cards[0]['actual_bucket'],'business_changes')
        token=self.store.put(cards,self.owner,'actual')
        status,body,_=self.request({'snapshot_id':token,'mode':'actual'})
        self.assertEqual(status,200,body[:200])
        workbook=load_workbook(BytesIO(body));detail=list(workbook['Деталізація змін'].values)
        actual_short=next(r for r in detail[1:] if r[2]=='Скорочена назва з ЄДР')
        self.assertEqual(actual_short[6],'Заповнена коротка');self.assertEqual(actual_short[7],'Фактично збережено')
        workbook.close()

    def test_authenticated_read_can_invalidate_cache_without_business_change(self):
        import edr_monitoring_projection
        supplier(self.con,'00000071',active=True)
        self.con.commit()
        server.EDR_MONITORING_CACHE.update(fingerprint=None,rows=[])
        server.list_edr_monitoring({})
        before=server._edr_monitoring_revision()
        server.AUTH_SESSIONS[self.cookie]['last_seen_persisted']=0
        req=urllib.request.Request(f'http://127.0.0.1:{self.http.server_port}/api/auth/me',
            headers={'Cookie':server.AUTH_COOKIE+'='+self.cookie})
        with urllib.request.urlopen(req,timeout=20) as response:self.assertEqual(response.status,200)
        after=server._edr_monitoring_revision()
        self.assertNotEqual(before,after)
        with patch.object(edr_monitoring_projection,'build',wraps=edr_monitoring_projection.build) as build:
            server.list_edr_monitoring({});self.assertEqual(build.call_count,1)
            server.list_edr_monitoring({'page':['2']});self.assertEqual(build.call_count,1)

    def test_worker_publishes_only_committed_actual_snapshot(self):
        checked='2026-11-30T08:51:48+02:00';code='41988929'
        supplier(self.con,code,active=True,status='Зареєстровано',checked=checked,name='Збережена повна')
        self.con.execute("UPDATE supplier_edr_profiles SET short_name='' WHERE supplier_code=?",(code,))
        self.con.commit()
        source=snapshot(row(code,name='Конфліктна повна',short='Підтверджена коротка',checked=checked))
        digest=sync.preview_state_digest(sync.build_preview(self.con,source,sandbox_mode=True))
        real_put=self.store.put
        def committed(cards,owner,kind='preview'):
            # A separate connection must already see the committed value.
            with server.db() as other:
                self.assertEqual(other.execute('SELECT short_name FROM supplier_edr_profiles WHERE supplier_code=?',(code,)).fetchone()[0], 'Підтверджена коротка')
            return real_put(cards,owner,kind)
        with patch.object(server,'supplier_edr_source_snapshot',return_value=source),patch.object(self.store,'put',side_effect=committed):
            server.supplier_edr_sync_worker(source['source_fingerprint'],'fixture',digest,export_owner=self.owner)
        state=server.SUPPLIER_EDR_SYNC_STATE
        self.assertEqual(state['last_result'],'completed',state.get('error'))
        self.assertEqual(state['last_result_summary']['partial_updated'],1)
        self.assertEqual(state['last_result_summary']['updated'],1)
        self.assertEqual(state['last_result_summary']['actual']['conflicts_unique_suppliers'],1)
        token=state['_export_snapshot_id']
        self.assertEqual(self.store.get(token,self.owner,'actual')[0]['result_label'],'Частково оновлено')
        status,body,_=self.request({'snapshot_id':token,'mode':'actual'});self.assertEqual(status,200,body[:200])
        with patch.object(server,'supplier_edr_source_snapshot',return_value=source), \
             patch.object(sync,'apply',side_effect=RuntimeError('synthetic rollback')), \
             patch.object(self.store,'put',side_effect=AssertionError('failed transaction cannot publish')):
            server.supplier_edr_sync_worker(source['source_fingerprint'],'fixture',export_owner=self.owner)
        self.assertEqual(state['last_result'],'failed')
        self.assertIsNone(state.get('_export_snapshot_id'))

    def test_basic_identity_cannot_borrow_browser_session_export(self):
        token=self.store.put(review.decorate([mixed()]),self.owner)
        payload={'snapshot_id':token,'mode':'filtered'}
        req=urllib.request.Request(f'http://127.0.0.1:{self.http.server_port}/api/supplier-edr-sync/conflicts.xlsx',
            data=json.dumps(payload).encode(),headers={'Content-Type':'application/json',
                'Authorization':'Basic '+base64.b64encode(('fixture:'+PASSWORD).encode()).decode()},method='POST')
        with self.assertRaises(urllib.error.HTTPError) as error:urllib.request.urlopen(req,timeout=20)
        self.assertEqual(error.exception.code,404);error.exception.close()


if __name__=='__main__':unittest.main()
