"""Independent negative probes; synthetic data and loopback HTTP only."""
import concurrent.futures
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import zlib

from validation import test_v3132_memory as accepted
stream, server, review = accepted.stream, accepted.server, accepted.review
ROOT=Path(__file__).resolve().parents[1]
CHILD=r"""
import hashlib,json,sys,zlib
import edr_json_stream as stream
from unittest.mock import patch
request=json.loads(sys.stdin.read())
raw=bytes.fromhex(request['hex'])
class Stuck:
 eof=False;unused_data=b''
 def decompress(self,pending,limit):self.unconsumed_tail=pending;return b''
try:
 context=patch.object(stream.zlib,'decompressobj',return_value=Stuck()) if request.get('stuck') else None
 if context:context.start()
 digest=hashlib.sha256();count=largest=0
 for part in stream.decompress(raw):
  digest.update(part);count+=len(part);largest=max(largest,len(part))
 print(json.dumps({'valid':True,'bytes':count,'largest':largest,'sha256':digest.hexdigest()}))
except ValueError as exc:print(json.dumps({'valid':False,'error':str(exc)}))
finally:
 if context:context.stop()
"""

class ReplayNegative(unittest.TestCase):
    def probe(self,raw,valid=False,stuck=False):
        try:
            proc=subprocess.run([sys.executable,'-B','-c',CHILD],input=json.dumps({'hex':raw.hex(),'stuck':stuck}),
                text=True,capture_output=True,cwd=ROOT,timeout=5,check=True)
        except subprocess.TimeoutExpired:
            self.fail('Replay decoder exceeded bounded wall time')
        result=json.loads(proc.stdout);self.assertEqual(result['valid'],valid,result)
        return result
    def test_trailing_bytes_after_eof_bounded(self):
        self.probe(zlib.compress(b'a'*200000)+b'bad tail')
    def test_second_stream_after_eof_rejected(self):
        self.probe(zlib.compress(b'a')+zlib.compress(b'b'))
    def test_partial_stream_rejected(self):
        self.probe(zlib.compress(b'a'*200000)[:-1])
    def test_corrupt_stream_rejected(self):
        raw=bytearray(zlib.compress(b'a'*200000));raw[-1]^=255;self.probe(bytes(raw))
    def test_no_progress_rejected(self):
        self.probe(b'not consumed',stuck=True)
    def test_valid_output_above_64k_exact_and_bounded(self):
        raw=random.Random(13).randbytes(3*stream.CHUNK+333)
        result=self.probe(zlib.compress(raw),valid=True)
        self.assertEqual(result['bytes'],len(raw));self.assertLessEqual(result['largest'],stream.CHUNK)
        self.assertEqual(result['sha256'],hashlib.sha256(raw).hexdigest())
    def test_eof_at_input_boundary_and_next_chunk(self):
        raw=random.Random(3).randbytes(3*stream.CHUNK)
        self.probe(zlib.compress(raw)+b'tail')
    def test_recorded_size_is_enforced(self):
        for expected in (1,300001):
            with self.assertRaises(ValueError):list(stream.decompress(zlib.compress(b'a'*300000),expected_size=expected))

INVALID=[b'[{},]',b'[{} {}]',b'[{',b'[{}',b'[{"a":[1,2} }]',b'[{}] junk',
         b'[{}, {"selected":false,"broken":[1,]}]',b'[{}/*comment*/]',b'[{},null]',
         b'[{"s":"unterminated}]',b'[{"s":"bad\\q"}]',b'[{}, {"s":"\xff"}]']
class JsonNegative(unittest.TestCase):
    def test_all_invalid_root_gaps_nested_and_skipped_cards_rejected(self):
        for raw in INVALID:
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):list(stream.array_objects(raw))
    def test_boundary_errors_and_fragment_assembly(self):
        for offset in (-1,0,1):
            prefix=b'[{"padding":"'+b'x'*(stream.CHUNK+offset-15)+b'"}'
            for suffix in (b',]',b'{}]',b',{"nested":[1,]}]'):
                raw=prefix+suffix
                assembled=b''.join(raw[i:i+stream.CHUNK] for i in range(0,len(raw),stream.CHUNK))
                with self.assertRaises(ValueError):list(stream.array_objects(assembled))
    def test_valid_full_decoder_equivalence(self):
        values=[[],[{}],[{'nested':[{},[1,True,None]],'s':'ЄДР \"[]{}\\ 😀'}]*4,
                [{'text':'Ж'*stream.CHUNK+'\"\\'}, {'text':'next'}]]
        for value in values:
            raw=(' \n'+json.dumps(value,ensure_ascii=False)+'\t ').encode()
            self.assertEqual(list(stream.array_objects(raw)),json.loads(raw))
    def test_unselected_corruption_is_not_partial_export(self):
        good=accepted.actual_card()
        store=review.Snapshots();owner=('a','b');token=store.put([good],owner,'actual')
        previous=store._items[token]
        store._items[token]=(*previous[:3],json.dumps([good],ensure_ascii=False).encode()[:-1]+b',{"conflicts":[],"bad":[1,]}]')
        with self.assertRaises(ValueError):store.for_export(token,owner,'actual')

class CorruptionHTTP(unittest.TestCase):
    setUp=accepted.old.ResourceHTTP.setUp
    shutdown=accepted.base.ExportHTTP.shutdown
    call=accepted.old.ResourceHTTP.call
    def test_corrupt_replay_fails_before_headers_releases_slot_and_next_operation_works(self):
        for corrupt in (lambda b:b+b'tail',lambda b:b[:-1],lambda b:b'not-zlib'):
            key=self.gate.key();data={'suppliers':review.decorate([accepted.base.mixed()])}
            with patch.object(server,'supplier_edr_sync_preview',return_value=data) as build:
                self.assertEqual(self.call({},key=key)[0],200)
                self.gate.records[key]['response']=corrupt(self.gate.records[key]['response'])
                started=time.monotonic();status,raw=self.call({},key=key)
                self.assertEqual(status,409,raw);self.assertLess(time.monotonic()-started,3)
                self.assertEqual(json.loads(raw)['code'],'edr_replay_corrupt')
                self.assertEqual(build.call_count,1);self.assertIsNone(self.gate.active)
                self.assertEqual(self.call({})[0],200)
                self.assertEqual(build.call_count,2)
    def test_corrupt_snapshot_never_returns_xlsx_or_refetches(self):
        good=accepted.actual_card()
        with patch.object(server,'supplier_edr_source_snapshot',side_effect=AssertionError('no Google')), \
             patch.object(server,'supplier_edr_preview_xlsx',wraps=server.supplier_edr_preview_xlsx) as build:
            for mode in ('conflicts','actual'):
                for tail in (b',]',b'{}]',b',{"conflicts":[],"bad":[1,]}]'):
                    token=self.store.put([good],self.owner,'actual' if mode=='actual' else 'preview')
                    previous=self.store._items[token]
                    self.store._items[token]=(*previous[:3],previous[3][:-1]+tail)
                    status,raw=self.call({'snapshot_id':token,'mode':mode},'/api/supplier-edr-sync/conflicts.xlsx')
                    self.assertEqual(status,409,raw);self.assertFalse(raw.startswith(b'PK'))
                    self.assertIsNone(self.gate.active)
            self.assertEqual(build.call_count,0)
        token=self.store.put([good],self.owner,'actual')
        self.assertEqual(self.call({'snapshot_id':token,'mode':'actual'},'/api/supplier-edr-sync/conflicts.xlsx')[0],200)

class WalRevision(unittest.TestCase):
    def test_stat_disappearance_without_exists_race(self):
        db=Path('synthetic.sqlite');wal=Path(str(db)+'-wal');calls=[]
        state=SimpleNamespace(st_mtime_ns=10,st_size=20,st_dev=1,st_ino=2,st_ctime_ns=11)
        def stat(path,*args,**kw):
            calls.append(path)
            if path==wal:raise FileNotFoundError('WAL unlinked concurrently')
            return state
        with patch.object(server,'DB_PATH',db),patch.object(Path,'exists',side_effect=AssertionError('exists/stat race')),patch.object(Path,'stat',stat):
            revision=server._edr_monitoring_revision()
        self.assertEqual(calls,[db,wal]);self.assertEqual(revision,((10,20,1,2,11),(0,0,0,0,0)))
    def test_replacement_identity_changes_even_same_time_size(self):
        db=Path('synthetic.sqlite');counter=[2]
        def stat(path,*args,**kw):return SimpleNamespace(st_mtime_ns=10,st_size=20,st_dev=1,st_ino=counter[0],st_ctime_ns=11)
        with patch.object(server,'DB_PATH',db),patch.object(Path,'stat',stat):
            before=server._edr_monitoring_revision();counter[0]=3;after=server._edr_monitoring_revision()
        self.assertNotEqual(before,after)
    def test_other_fs_errors_and_missing_database_are_not_hidden(self):
        db=Path('synthetic.sqlite')
        state=SimpleNamespace(st_mtime_ns=1,st_size=1,st_dev=1,st_ino=1,st_ctime_ns=1)
        for error in (PermissionError('denied'),OSError('filesystem failure')):
            def stat(path,*a,**kw):
                if path==db:return state
                raise error
            with patch.object(server,'DB_PATH',db),patch.object(Path,'stat',stat):
                with self.assertRaises(type(error)):server._edr_monitoring_revision()
        with patch.object(server,'DB_PATH',db),patch.object(Path,'stat',side_effect=FileNotFoundError('DB missing')):
            with self.assertRaises(FileNotFoundError):server._edr_monitoring_revision()
    def test_concurrent_create_delete_replace(self):
        with tempfile.TemporaryDirectory() as directory:
            db=Path(directory)/'db';db.write_bytes(b'db');wal=Path(str(db)+'-wal');errors=[]
            def writer():
                try:
                    for i in range(150):
                        tmp=Path(directory)/'next';tmp.write_bytes(bytes([i%256])*20);tmp.replace(wal);wal.unlink()
                except Exception as exc:errors.append(repr(exc))
            with patch.object(server,'DB_PATH',db),concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
                future=pool.submit(writer)
                for _ in range(400):
                    value=server._edr_monitoring_revision();self.assertEqual(len(value),2)
                future.result(timeout=10)
            self.assertEqual(errors,[])
    def test_changes_during_build_are_not_published_as_current(self):
        import edr_monitoring_projection
        @contextmanager
        def db():yield None
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'db';path.write_bytes(b'db');wal=Path(str(path)+'-wal')
            cache={'fingerprint':None,'rows':[]}
            with patch.object(server,'DB_PATH',path),patch.object(server,'db',db),patch.object(server,'EDR_MONITORING_CACHE',cache):
                with patch.object(edr_monitoring_projection,'build',return_value={'rows':['old']}):
                    self.assertEqual(server._edr_monitoring_rows(),['old'])
                old_revision=cache['fingerprint']
                wal.write_bytes(b'new revision')
                def changed(_):wal.write_bytes(b'newer revision changed during build');return {'rows':['intermediate']}
                with patch.object(edr_monitoring_projection,'build',side_effect=changed):
                    self.assertEqual(server._edr_monitoring_rows(),['intermediate'])
                self.assertEqual(cache['fingerprint'],old_revision)
                with patch.object(edr_monitoring_projection,'build',return_value={'rows':['fresh']}) as build:
                    self.assertEqual(server._edr_monitoring_rows(),['fresh']);self.assertEqual(build.call_count,1)
                wal.unlink()
                with patch.object(edr_monitoring_projection,'build',return_value={'rows':['checkpointed']}) as build:
                    self.assertEqual(server._edr_monitoring_rows(),['checkpointed']);self.assertEqual(build.call_count,1)

if __name__=='__main__':unittest.main()
