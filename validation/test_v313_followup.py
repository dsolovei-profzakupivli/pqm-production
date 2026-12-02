"""Independent-acceptance follow-up: native actual cards and administrator boundary."""
import copy
import ast
import json
from io import BytesIO
from pathlib import Path
import subprocess
import unittest
import urllib.request
from unittest.mock import patch

from validation import test_v313_exports as base
from openpyxl import load_workbook

server, sync, review = base.server, base.sync, base.review
ROOT = base.ROOT


class AcceptedStorageInvariant(unittest.TestCase):
    def test_storage_architecture_and_limits_are_unchanged(self):
        old=subprocess.check_output(['git','show','36143261ab0928168b2c6da3eadd380308e85935:edr_review_exports.py'],cwd=ROOT).decode()
        new=(ROOT/'edr_review_exports.py').read_text(encoding='utf-8')
        def normalized(text):
            cls=next(n for n in ast.parse(text).body if isinstance(n,ast.ClassDef) and n.name=='Snapshots')
            for node in ast.walk(cls):
                if isinstance(node,ast.Raise) and isinstance(node.exc,ast.Call) and isinstance(node.exc.func,ast.Name) and node.exc.func.id=='SnapshotUnavailable':
                    node.exc.args=[ast.Constant(value='user-facing message')]
            return ast.dump(cls,include_attributes=False)
        self.assertEqual(normalized(old),normalized(new))


def committed_outcomes():
    """Generate the browser's actual fixture using normal Apply and a real rollback."""
    con=base.reset()
    try:
        checked='2026-11-30T08:51:48+02:00'
        for code in ('51000001','51000002','51000003','51000005'):
            base.supplier(con,code,active=True,status='Зареєстровано',checked=checked,name='ПОТОЧНА ПОВНА')
        base.supplier(con,'51000004',active=True,profile=False)
        con.execute("UPDATE supplier_edr_profiles SET short_name='' WHERE supplier_code='51000001'")
        con.commit()
        source=base.snapshot(
            base.row('51000001',name='КОНФЛІКТНА ПОВНА',short='НОВА КОРОТКА',checked=checked),
            base.row('51000002',name='КОНФЛІКТНА ПОВНА',short='КОНФЛІКТНА КОРОТКА',checked=checked),
            base.row('51000003',name='НОВА ПОВНА',short='НОВА КОРОТКА',checked='2026-12-01T10:00:00+02:00'),
            base.row('51000004',name='ПЕРШІ ДАНІ',short='ПЕРША КОРОТКА',checked=checked),
            base.row('51000005',name='ПОТОЧНА ПОВНА',short='ПОТОЧНА ПОВНА',checked=checked),
            base.row('51000006',name='НЕЗІСТАВЛЕНИЙ',checked=checked))
        with patch.object(server,'SANDBOX_MODE',True):
            result=sync.apply(con,source,source['source_fingerprint'],confirmed=True,actor='synthetic-followup',
                              synced_at='2026-12-02T12:00:00+02:00',sandbox_mode=True)
        con.commit()
        cards=review.decorate(result['supplier_results'],actual=True)
        saved={r['supplier_code']:{'full_name':r['full_name'],'short_name':r['short_name']}
               for r in con.execute('SELECT supplier_code,full_name,short_name FROM supplier_edr_profiles')}
        assert saved['51000001']=={'full_name':'ПОТОЧНА ПОВНА','short_name':'НОВА КОРОТКА'}
        assert saved['51000002']=={'full_name':'ПОТОЧНА ПОВНА','short_name':'ПОТОЧНА ПОВНА'}
        assert saved['51000003']=={'full_name':'НОВА ПОВНА','short_name':'НОВА КОРОТКА'}
        partial=next(c for c in cards if c['supplier_code']=='51000001')
        assert partial['actual_result']=='partial_updated'
        assert 'field_conflicts' not in partial
        workbook_bytes=server.supplier_edr_preview_xlsx({'mode':'actual','suppliers':cards})
        workbook=load_workbook(BytesIO(workbook_bytes),read_only=True)
        summaries={r[0]:r[6] for r in list(workbook['Постачальники'].values)[1:]}
        assert summaries['51000001']=='Частково оновлено'
        assert summaries['51000002']=='Пропущено через конфлікт'
        assert summaries['51000003']=='Оновлено'
        assert summaries['51000004']=='Додано · Вперше отримано дані GOOGLE → PQM'
        assert summaries['51000005']=='Без змін'
        assert summaries['51000006']=='Не підлягає синхронізації'
        rows=list(workbook['Деталізація змін'].values)[1:]
        assert any(r[0]=='51000001' and r[2]=='Скорочена назва з ЄДР' and r[6]=='НОВА КОРОТКА' and r[7]=='Фактично збережено' for r in rows)
        assert any(r[0]=='51000001' and r[2]=='Повна назва з ЄДР' and r[6]=='ПОТОЧНА ПОВНА' and r[7]=='Заблоковано' for r in rows)
        workbook.close()
        rollback_source=base.snapshot(base.row('51000001',name='НЕ МОЖНА ЗБЕРЕГТИ',short='ВІДКОЧЕНА КОРОТКА',checked='2026-12-02T11:00:00+02:00'))
        real_apply=sync.apply
        def fail_after_writes(*args,**kwargs):
            real_apply(*args,**kwargs)
            raise RuntimeError('synthetic forced rollback after SQL writes')
        with patch.object(server,'SANDBOX_MODE',True),patch.object(server,'SUPPLIER_EDR_SYNC_STATE',{'running':False}), \
             patch.object(server,'supplier_edr_source_snapshot',return_value=rollback_source), \
             patch.object(sync,'apply',side_effect=fail_after_writes), \
             patch.object(review.SNAPSHOTS,'put',side_effect=AssertionError('rollback must not publish')):
            server.supplier_edr_sync_worker(rollback_source['source_fingerprint'],'synthetic-followup',export_owner=('fixture','synthetic'))
            failed=copy.deepcopy(server.SUPPLIER_EDR_SYNC_STATE)
        assert failed['last_result']=='failed' and failed['last_supplier_results']==[]
        assert failed.get('_export_snapshot_id') is None
        after={r['supplier_code']:{'full_name':r['full_name'],'short_name':r['short_name']}
               for r in con.execute('SELECT supplier_code,full_name,short_name FROM supplier_edr_profiles')}
        assert after==saved
        summary={'successful':result['received_suppliers'],'inserted':result['inserted'],
                 'updated':result['business_updated_profiles'],'unchanged':result['ready_unchanged'],
                 'skipped_conflicts':result['skipped_conflicts'],'partial_updated':sum(c['actual_result']=='partial_updated' for c in cards),'errors':0}
        return {'cards':cards,'saved':saved,'rollback_state':failed,'xlsx':workbook_bytes,'summary':summary}
    finally:con.close()


class ActualSemantics(unittest.TestCase):
    def test_native_apply_cards_database_xlsx_and_rollback(self):
        native=committed_outcomes()
        app=(ROOT/'app.js').read_text(encoding='utf-8')
        helper=app[app.index('function supplierEdrActualPresentation('):app.index('function renderSupplierEdrApplyDetails(')]
        script=helper+'\nconsole.log(JSON.stringify('+json.dumps(native['cards'],ensure_ascii=False)+'.map(supplierEdrActualPresentation)));'
        r=subprocess.run(['node','-'],input=script,text=True,encoding='utf-8',capture_output=True,check=True)
        items=json.loads(r.stdout)
        self.assertEqual(items[0]['label'],'Частково оновлено')
        self.assertNotIn('Запис пропущено',items[0]['conflictNote'])
        self.assertIn('Запис пропущено',items[1]['conflictNote'])
        self.assertEqual(items[2]['label'],'Оновлено')
        self.assertIn('Додано',items[3]['label'])
        self.assertEqual(items[4]['label'],'Без змін')
        self.assertEqual(items[5]['label'],'Не підлягає синхронізації')


class AdminAccess(unittest.TestCase):
    setUp=base.ExportHTTP.setUp
    shutdown=base.ExportHTTP.shutdown
    request=base.ExportHTTP.request

    def get(self,path,cookie=None):
        req=urllib.request.Request(f'http://127.0.0.1:{self.http.server_port}'+path,
            headers={'Cookie':server.AUTH_COOKIE+'='+(cookie or self.cookie)})
        try:r=urllib.request.urlopen(req,timeout=20)
        except base.urllib.error.HTTPError as e:r=e
        with r:return r.status,r.read()

    def test_officer_direct_calls_tokens_and_ordinary_registry(self):
        officer_cookie='synthetic-officer-session'
        server.AUTH_SESSIONS[officer_cookie]={'username':'sandbox.officer','expires_at':base.time.time()+600,
            'last_seen':base.time.time(),'last_seen_persisted':base.time.time()}
        self.addCleanup(server.AUTH_SESSIONS.pop,officer_cookie,None)
        token=self.store.put(review.decorate([base.mixed()]),self.owner)
        with patch.object(server,'supplier_edr_source_snapshot',side_effect=AssertionError('unauthorized source read')), \
             patch.object(sync,'build_preview',side_effect=AssertionError('unauthorized plan')):
            for mode in ('conflicts','planned','filtered','actual'):
                status,_,_=self.request({'snapshot_id':token,'mode':mode},cookie=officer_cookie)
                self.assertEqual(status,403)
            for path in ('/api/supplier-edr-sync/preview','/api/supplier-edr-sync'):
                status,_,_=self.request({},path,cookie=officer_cookie);self.assertEqual(status,403)
            self.assertEqual(self.get('/api/supplier-edr-sync-status',officer_cookie)[0],403)
        self.assertEqual(self.get('/api/edr-monitoring?page=1&size=100',officer_cookie)[0],200)
        self.assertEqual(self.get('/api/supplier-edr-export?type=ALL&mode=filtered',officer_cookie)[0],200)
        self.con.execute("INSERT INTO auth_users(username,password_hash,role,active,created_at,updated_at,created_by) SELECT 'synthetic.viewer',password_hash,'viewer',1,'fixture','fixture','fixture' FROM auth_users WHERE username='fixture'")
        self.con.commit()
        viewer_cookie='synthetic-viewer-session'
        server.AUTH_SESSIONS[viewer_cookie]={'username':'synthetic.viewer','expires_at':base.time.time()+600,
            'last_seen':base.time.time(),'last_seen_persisted':base.time.time()}
        self.addCleanup(server.AUTH_SESSIONS.pop,viewer_cookie,None)
        for path in ('/api/supplier-edr-sync/preview','/api/supplier-edr-sync'):
            self.assertEqual(self.request({},path,cookie=viewer_cookie)[0],403)
        for mode in ('conflicts','planned','filtered','actual'):
            self.assertEqual(self.request({'snapshot_id':token,'mode':mode},cookie=viewer_cookie)[0],403)
        self.assertEqual(self.get('/api/supplier-edr-sync-status',viewer_cookie)[0],403)

    def test_role_revocation_blocks_own_valid_snapshot_and_configurable_grants(self):
        token=self.store.put(review.decorate([base.mixed()]),self.owner)
        self.con.execute("UPDATE auth_users SET role='officer',officer_id=NULL WHERE username='fixture'")
        self.con.commit()
        # Even a broad configurable non-admin grant cannot override the hard admin boundary.
        with patch.object(base.auth_access,'permission_key',return_value='suppliers.classification'), \
             patch.object(review.SNAPSHOTS,'get',side_effect=AssertionError('revoked role cannot read snapshot')):
            for mode in ('conflicts','planned','filtered','actual'):
                status,_,_=self.request({'snapshot_id':token,'mode':mode});self.assertEqual(status,403)
            self.assertEqual(self.get('/api/supplier-edr-sync-status')[0],403)

    def test_admin_preview_exports_and_apply_entrypoint_still_work(self):
        token=self.store.put(review.decorate([base.mixed()]),self.owner)
        for mode in ('conflicts','planned','filtered'):
            status,_,_=self.request({'snapshot_id':token,'mode':mode});self.assertEqual(status,200)
        actual=review.decorate([{**base.mixed(),'changes':[{**d,'action':'applied','actual_value':d.get('planned_pqm_value')}
                                if d['action']=='update' else d for d in base.mixed()['changes']]}],actual=True)
        actual_token=self.store.put(actual,self.owner,'actual')
        self.assertEqual(self.request({'snapshot_id':actual_token,'mode':'actual'})[0],200)
        with patch.object(server,'supplier_edr_sync_preview',return_value={'suppliers':review.decorate([base.mixed()])}):
            self.assertEqual(self.request({},'/api/supplier-edr-sync/preview')[0],200)
        source=base.snapshot(base.row('00000001'))
        with patch.object(server,'supplier_edr_source_snapshot',return_value=source), \
             patch.object(sync,'build_preview',return_value={'summary':{'eligible':1,'total_rows':1},'conflicts':[]}), \
             patch.object(sync,'preview_state_digest',return_value='b'*64),patch.object(server,'supplier_edr_sync_worker'):
            status,body,_=self.request({'confirmed':True,'source_fingerprint':source['source_fingerprint'],'state_digest':'b'*64},'/api/supplier-edr-sync')
        self.assertEqual(status,202,body)


if __name__=='__main__':unittest.main()
