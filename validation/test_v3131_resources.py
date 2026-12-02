"""Real loopback HTTP + synthetic DB only; versioned infrastructure contract."""
import json
import socket
import threading
import time
import unittest
import urllib.error
import urllib.request
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

from validation import test_v313_exports as base
from validation import test_v313_followup as accepted
import edr_resource_slot as slot

server, review = base.server, base.review


class CoordinatorTests(unittest.TestCase):
    def test_hung_work_is_not_unlocked_by_clock_or_retry_timeout(self):
        clock=[1800000000];gate=slot.Coordinator(clock=lambda:clock[0])
        lease=gate.acquire(('a','s'),gate.key(),'preview',{})
        clock[0]+=7200
        with self.assertRaisesRegex(slot.Rejected,'Дочекайтеся'):
            gate.acquire(('a','s'),gate.key(),'preview',{})
        self.assertIs(gate.active,lease)
        lease.release();self.assertIsNone(gate.active)

    def test_fail_closed_expiry_restart_owner_payload_and_capacity(self):
        clock=[1800000000]; gate=slot.Coordinator(clock=lambda:clock[0],max_records=1)
        key=gate.key(); owner=('admin','session'); lease=gate.acquire(owner,key,'preview',{})
        with self.assertRaisesRegex(slot.Rejected,'Дочекайтеся'):gate.acquire(owner,key,'preview',{})
        with self.assertRaises(slot.Rejected):gate.acquire(('other','session'),key,'preview',{})
        gate.save(lease,b'{"ok":true}',200,[]);lease.release()
        with self.assertRaises(slot.Rejected):gate.acquire(owner,key,'xlsx',{})
        with self.assertRaises(slot.Rejected):gate.acquire(owner,gate.key(),'preview',{})
        with self.assertRaises(slot.Rejected):slot.Coordinator().acquire(owner,key,'preview',{})
        clock[0]+=1801
        with self.assertRaises(slot.Rejected):gate.acquire(owner,key,'preview',{})
        clock[0]+=61
        fresh=gate.acquire(owner,gate.key(),'preview',{});fresh.release()
        with patch.object(slot.os,'getpid',return_value=gate.pid+1):
            with self.assertRaises(slot.Rejected) as blocked:gate.acquire()
        self.assertEqual(blocked.exception.code,'edr_process_model')

    def test_receipt_budget_never_reruns_evicted_or_failed_operation(self):
        gate=slot.Coordinator(cache_bytes=100)
        owner=('a','s'); key=gate.key();lease=gate.acquire(owner,key,'preview',{})
        lease.release()
        with self.assertRaises(slot.Rejected):gate.acquire(owner,key,'preview',{})
        keys=[]
        for i in range(8):
            key=gate.key();keys.append(key);lease=gate.acquire(owner,key,'xlsx',{'i':i})
            gate.save(lease,bytes(range(100)),200,[]);lease.release()
        self.assertLessEqual(sum(len(r.get('response',b'')) for r in gate.records.values()),100)
        with self.assertRaises(slot.Rejected):gate.acquire(owner,keys[0],'xlsx',{'i':0})


class ResourceHTTP(unittest.TestCase):
    shutdown=base.ExportHTTP.shutdown

    def setUp(self):
        base.ExportHTTP.setUp(self)
        self.gate=slot.Coordinator()
        self.enterContext(patch.object(slot,'GATE',self.gate))

    def call(self,payload,path='/api/supplier-edr-sync/preview',key=None,cookie=None,raw_key=False):
        key=key if raw_key else key or self.gate.key()
        headers={'Content-Type':'application/json','Cookie':server.AUTH_COOKIE+'='+(cookie or self.cookie)}
        if key:headers['Idempotency-Key']=key
        req=urllib.request.Request(f'http://127.0.0.1:{self.http.server_port}'+path,
                                   data=json.dumps(payload).encode(),headers=headers)
        try:response=urllib.request.urlopen(req,timeout=120)
        except urllib.error.HTTPError as exc:response=exc
        with response:return response.status,response.read()

    def test_preview_exact_replay_no_google_no_snapshot_duplication(self):
        key=self.gate.key()
        with patch.object(server,'supplier_edr_sync_preview',return_value={'suppliers':review.decorate([base.mixed()])}) as build:
            status,body=self.call({},key=key);self.assertEqual(status,200)
            token=json.loads(body)['export_snapshot_id'];before=dict(self.store._items)
            self.assertEqual(self.call({},key=key),(status,body))
            self.assertEqual(build.call_count,1);self.assertEqual(before,self.store._items)
        self.store._items.clear()
        self.assertEqual(self.call({},key=key)[0],404)
        self.assertEqual(self.call({},key=key,cookie=self.other_cookie)[0],404)

    def test_all_xlsx_modes_exact_replay_and_different_selection_rejected(self):
        for mode in ('conflicts','planned','filtered','actual'):
            kind='actual' if mode=='actual' else 'preview'
            token=self.store.put(review.decorate([base.mixed()]),self.owner,kind)
            payload={'mode':mode,'snapshot_id':token};key=self.gate.key()
            with patch.object(server,'supplier_edr_preview_xlsx',wraps=server.supplier_edr_preview_xlsx) as build:
                original=self.call(payload,'/api/supplier-edr-sync/conflicts.xlsx',key)
                self.assertEqual(original[0],200)
                self.assertEqual(self.call(payload,'/api/supplier-edr-sync/conflicts.xlsx',key),original)
                self.assertEqual(build.call_count,1)
            self.assertEqual(self.call({**payload,'search':'other'},'/api/supplier-edr-sync/conflicts.xlsx',key)[0],409)

    def test_held_slot_rejects_other_tabs_before_build_or_decode_but_registry_works(self):
        entered=threading.Event();finish=threading.Event();results=[]
        def slow():
            entered.set();self.assertTrue(finish.wait(10))
            return {'suppliers':review.decorate([base.mixed()])}
        with patch.object(server,'supplier_edr_sync_preview',side_effect=slow) as build:
            first=threading.Thread(target=lambda:results.append(self.call({})));first.start()
            self.assertTrue(entered.wait(5))
            try:
                for path,payload in [('/api/supplier-edr-sync/preview',{}),
                                     ('/api/supplier-edr-sync/conflicts.xlsx',{'snapshot_id':'missing','mode':'filtered'}),
                                     ('/api/supplier-edr-sync',{})]:
                    status,body=self.call(payload,path)
                    self.assertEqual(status,409);self.assertEqual(json.loads(body)['error'],slot.BUSY)
                with patch.object(review.SNAPSHOTS,'get',side_effect=AssertionError('must not decode')):
                    self.assertEqual(self.call({'snapshot_id':'missing','mode':'planned'},'/api/supplier-edr-sync/conflicts.xlsx')[0],409)
                self.assertEqual(accepted.AdminAccess.get(self,'/api/edr-monitoring?page=1&size=100',self.cookie)[0],200)
                self.assertEqual(build.call_count,1)
            finally:finish.set();first.join(10)
        self.assertEqual(results[0][0],200);self.assertIsNone(self.gate.active)

    def test_missing_key_and_revoked_role_never_get_slot(self):
        self.assertEqual(self.call({},key=None,raw_key=True)[0],409)
        self.con.execute("UPDATE auth_users SET role='viewer',officer_id=NULL WHERE username='fixture'");self.con.commit()
        with patch.object(self.gate,'acquire',side_effect=AssertionError('role check first')):
            self.assertEqual(self.call({})[0],403)
            self.assertEqual(accepted.AdminAccess.get(self,'/api/supplier-edr-sync/resource-status',self.cookie)[0],403)

    def test_error_receipt_and_new_operation_after_error(self):
        key=self.gate.key()
        with patch.object(server,'supplier_edr_sync_preview',side_effect=ValueError('synthetic fault')) as build:
            original=self.call({},key=key);self.assertEqual(original[0],409)
            self.assertEqual(self.call({},key=key),original);self.assertEqual(build.call_count,1)
        self.assertIsNone(self.gate.active)
        with patch.object(server,'supplier_edr_sync_preview',return_value={'suppliers':[]}):
            self.assertEqual(self.call({})[0],200)

    def test_client_disconnect_does_not_release_while_work_runs_and_retry_replays(self):
        entered=threading.Event();finish=threading.Event();key=self.gate.key()
        def slow():
            entered.set();self.assertTrue(finish.wait(10))
            return {'suppliers':review.decorate([base.mixed()])}
        with patch.object(server,'supplier_edr_sync_preview',side_effect=slow) as build:
            sock=socket.create_connection(('127.0.0.1',self.http.server_port))
            sock.sendall(('POST /api/supplier-edr-sync/preview HTTP/1.0\r\nHost: localhost\r\n'
                          'Content-Type: application/json\r\nContent-Length: 2\r\n'
                          f'Cookie: {server.AUTH_COOKIE}={self.cookie}\r\nIdempotency-Key: {key}\r\n\r\n{{}}').encode())
            self.assertTrue(entered.wait(5))
            sock.close()
            self.assertIsNotNone(self.gate.active)
            self.assertEqual(self.call({})[0],409)
            finish.set()
            for _ in range(200):
                if self.gate.active is None:break
                time.sleep(.01)
            self.assertIsNone(self.gate.active)
            self.assertEqual(self.call({},key=key)[0],200)
            self.assertEqual(build.call_count,1)

    def test_socket_write_timeout_releases_only_after_computation_and_keeps_receipt(self):
        key=self.gate.key();handler=server.Handler.__new__(server.Handler)
        handler.headers={'Content-Length':'2','Idempotency-Key':key}
        handler.rfile=BytesIO(b'{}');handler.edr_export_owner=lambda:self.owner
        handler.connection=SimpleNamespace(settimeout=lambda value:None)
        handler.request_version='HTTP/1.0';handler.path='/api/supplier-edr-sync/preview';handler.log_request=lambda *args:None
        handler.wfile=SimpleNamespace(write=lambda value:(_ for _ in ()).throw(TimeoutError('synthetic socket write timeout')))
        def computed():
            self.assertIsNotNone(self.gate.active)
            handler.send_json({'finished':True})
        self.assertIsNone(handler._edr_resource_operation(computed,'/api/supplier-edr-sync/preview'))
        self.assertIsNone(self.gate.active)
        with patch.object(server,'supplier_edr_sync_preview',side_effect=AssertionError('no retry computation')):
            status,raw=self.call({},key=key)
        self.assertEqual(status,200);self.assertTrue(json.loads(raw)['finished'])

    def test_large_actual_status_cannot_serialize_beside_heavy_operation(self):
        server.SUPPLIER_EDR_SYNC_STATE['last_supplier_results']=[{'synthetic':True}]
        lease=self.gate.acquire()
        try:
            self.assertEqual(accepted.AdminAccess.get(self,'/api/supplier-edr-sync-status',self.cookie)[0],409)
            status,raw=accepted.AdminAccess.get(self,'/api/supplier-edr-sync/resource-status',self.cookie)
            self.assertEqual(status,200);self.assertLess(len(raw),1024)
            self.assertNotIn('last_supplier_results',json.loads(raw))
        finally:lease.release()
        self.assertEqual(accepted.AdminAccess.get(self,'/api/supplier-edr-sync-status',self.cookie)[0],200)

    def test_background_apply_owns_slot_until_real_worker_exit(self):
        entered=threading.Event();finish=threading.Event()
        @slot.coordinated_worker
        def slow(*args,**kwargs):
            entered.set();finish.wait(10)
        slow.__wrapped__.__globals__['SANDBOX_MODE']=True
        source=base.snapshot(base.row('00000001'))
        payload={'confirmed':True,'source_fingerprint':source['source_fingerprint'],'state_digest':'b'*64}
        try:
            with patch.object(server,'supplier_edr_source_snapshot',return_value=source), \
                 patch.object(base.sync,'build_preview',return_value={'summary':{'eligible':1,'total_rows':1},'conflicts':[]}), \
                 patch.object(base.sync,'preview_state_digest',return_value='b'*64), \
                 patch.object(server,'supplier_edr_sync_worker',slow):
                key=self.gate.key();status,body=self.call(payload,'/api/supplier-edr-sync',key)
                self.assertEqual(status,202,body);self.assertTrue(entered.wait(5))
                self.assertIsNotNone(self.gate.active)
                self.assertEqual(self.call({})[0],409)
                self.assertEqual(self.call(payload,'/api/supplier-edr-sync',key)[0],409)
        finally:
            finish.set()
            for _ in range(100):
                if self.gate.active is None:break
                time.sleep(.01)
        self.assertIsNone(self.gate.active)
        status,body=self.call(payload,'/api/supplier-edr-sync',key)
        self.assertEqual(status,409)
        self.assertEqual(json.loads(body)['code'],'edr_apply_already_started')


if __name__=='__main__':unittest.main()
