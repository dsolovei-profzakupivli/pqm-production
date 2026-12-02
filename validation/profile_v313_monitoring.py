"""Offline synthetic profiling. Never changes production SQL or cache implementation.

Run with PQM_V311_TEMP pointing to a private temp folder. All data is synthetic,
external sockets are blocked by fixtures. Results cannot prove a Live cache miss.
"""
import argparse
import ast
from collections import Counter
from contextlib import contextmanager
import json
import inspect
import os
from pathlib import Path
import re
import sys
import threading
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'validation/v31_1'))
from fixtures import server, reset, supplier
import edr_monitoring_projection as projection
import supplier_classification
import supplier_manual_classification


class SQLMeter:
    def __init__(self):
        self.count = 0
        self.seconds = 0
        self.queries = Counter()

    def call(self, sql, callback):
        started = time.perf_counter()
        try:
            return callback()
        finally:
            self.seconds += time.perf_counter()-started

    def execute(self, con, sql, parameters=()):
        self.count += 1
        self.queries[re.sub(r'\s+', ' ', sql).strip()] += 1
        return Cursor(self.call(sql, lambda:con.execute(sql, parameters)), self)


class Cursor:
    def __init__(self, cursor, meter):self.cursor,self.meter=cursor,meter
    def __iter__(self):return self
    def __next__(self):return self.meter.call('',lambda:next(self.cursor))
    def fetchall(self):return self.meter.call('',self.cursor.fetchall)
    def fetchone(self):return self.meter.call('',self.cursor.fetchone)
    def __getattr__(self,key):return getattr(self.cursor,key)


class Connection:
    def __init__(self, con, meter):self.con,self.meter=con,meter
    def execute(self, sql, parameters=()):return self.meter.execute(self.con,sql,parameters)
    def __getattr__(self,key):return getattr(self.con,key)


class Lock:
    def __init__(self, real, timings):self.real,self.timings=real,timings
    def __enter__(self):
        started=time.perf_counter();self.real.acquire()
        self.timings['cache_lock_wait_ms']=self.timings.get('cache_lock_wait_ms',0)+(time.perf_counter()-started)*1000
    def __exit__(self,*args):self.real.release()


def measure(label, params, after_projection=None):
    meter=SQLMeter();timings={};original_db=server.db
    @contextmanager
    def db():
        with original_db() as con:
            # No changes are made by the profiled request, even inside a synthetic DB.
            con.execute('PRAGMA query_only=ON')
            yield Connection(con,meter)
    def timed(key,fn):
        def wrapped(*args,**kwargs):
            started=time.perf_counter()
            try:
                value=fn(*args,**kwargs)
                if key=='projection_build_ms' and after_projection:
                    after_projection()
                return value
            finally:timings[key]=timings.get(key,0)+(time.perf_counter()-started)*1000
        return wrapped
    revisions=[]
    revision=server._edr_monitoring_revision
    def record_revision():
        value=revision();revisions.append(value);return value
    before=server.EDR_MONITORING_CACHE['fingerprint']
    started=time.perf_counter()
    with patch.object(server,'db',db), \
         patch.object(server,'_edr_monitoring_revision',record_revision), \
         patch.object(server,'EDR_MONITORING_CACHE_LOCK',Lock(server.EDR_MONITORING_CACHE_LOCK,timings)), \
         patch.object(projection,'build',timed('projection_build_ms',projection.build)), \
         patch.object(supplier_classification,'build_index',timed('classification_ms',supplier_classification.build_index)), \
         patch.object(supplier_manual_classification,'build_index',timed('manual_classification_ms',supplier_manual_classification.build_index)), \
         patch.object(server,'_filter_edr_monitoring_rows',timed('filtering_ms',server._filter_edr_monitoring_rows)):
        # Instrument only the diagnostic in-memory copy, preserving every operation.
        node=ast.parse(inspect.getsource(server.list_edr_monitoring)).body[0]
        body=[]
        for statement in node.body:
            is_statistics=isinstance(statement,ast.For) and isinstance(statement.iter,ast.Name) and statement.iter.id=='kpi_population'
            is_sort=isinstance(statement,ast.Expr) and isinstance(statement.value,ast.Call) and isinstance(statement.value.func,ast.Attribute) and statement.value.func.attr=='sort'
            if is_statistics or is_sort:
                body.extend(ast.parse('_v313_started=time.perf_counter()').body)
            body.append(statement)
            if is_statistics or is_sort:
                key='statistics_ms' if is_statistics else 'sorting_ms'
                body.extend(ast.parse("_v313_timings[%r]=(time.perf_counter()-_v313_started)*1000"%key).body)
        node.body=body
        namespace={**server.__dict__,'_v313_timings':timings}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])),
                     '<offline-diagnostic-only>','exec'),namespace)
        invoked=time.perf_counter()
        payload=namespace['list_edr_monitoring'](params)
        request_ms=(time.perf_counter()-invoked)*1000
    harness_ms=(invoked-started)*1000
    started=time.perf_counter();raw=json.dumps(payload,ensure_ascii=False).encode()
    serialized_ms=(time.perf_counter()-started)*1000
    changed=[] if not before or not revisions else [name for index,name in enumerate(('db','wal')) if before[index]!=revisions[0][index]]
    return {'label':label,'population':payload['total'],'request_ms':round(request_ms,3),
        'api_elapsed_ms':payload['elapsed_ms'],'diagnostic_setup_ms':round(harness_ms,3),
        'pid':os.getpid(),'cache_object_id':id(server.EDR_MONITORING_CACHE),
        'invalidation_reason':'cold' if before is None else '+'.join(changed)+'_metadata_changed' if changed else 'unchanged',
        'serialization_ms':round(serialized_ms,3),'response_bytes':len(raw),
        'sql_count':meter.count,'sql_ms':round(meter.seconds*1000,3),
        'timings_inclusive_ms':{k:round(v,3) for k,v in timings.items()},
        'cache_built':'projection_build_ms' in timings,'cache_match_at_start':bool(revisions and before==revisions[0]),
        'fingerprint_stable_during_call':len(set(revisions))==1,
        'query_shapes':[{'sql':sql,'count':count} for sql,count in meter.queries.most_common(12)]}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sizes',default='250,2000,15603')
    parser.add_argument('--report',required=True,type=Path)
    args=parser.parse_args();reports=[]
    for count in map(int,args.sizes.split(',')):
        con=reset()
        try:
            for index in range(count):
                supplier(con,str(index+10000000),active=True,name='СИНТЕТИЧНИЙ ПОСТАЧАЛЬНИК')
            con.commit()
            server.EDR_MONITORING_CACHE.update(fingerprint=None,rows=[])
            reports.append(measure('cold',{'page':['1']}))
            reports.append(measure('repeat',{'page':['1']}))
            reports.append(measure('page_2',{'page':['2']}))
            reports.append(measure('filtered',{'search':['СИНТЕТИЧНИЙ'],'direction':['desc']}))
            reports.append(measure('dk_filtered',{'dk_code':['44530000-4']}))
            # Reproduce unrelated auth metadata writes in the TEST DB only.
            con.execute("UPDATE auth_users SET last_seen_at='synthetic-service-write' WHERE username='fixture'")
            con.commit()
            reports.append(measure('after_unrelated_auth_write',{'page':['1']}))
            # Demonstrate waiting independently from a miss, without modifying cache policy.
            real=server.EDR_MONITORING_CACHE_LOCK
            real.acquire();timer=threading.Timer(.08,real.release);timer.start()
            reports.append(measure('forced_lock_wait',{'page':['1']}));timer.join()
            if count==15603:
                server.EDR_MONITORING_CACHE.update(fingerprint=None,rows=[])
                def service_write_during_build():
                    con.execute("UPDATE auth_users SET last_seen_at='synthetic-concurrent-service-write' WHERE username='fixture'")
                    con.commit()
                concurrent=measure('service_write_during_build',{'page':['1']},service_write_during_build)
                reports.append(concurrent)
                assert not concurrent['fingerprint_stable_during_call']
                assert server.EDR_MONITORING_CACHE['fingerprint'] is None
                reports.append(measure('repeat_after_unpublished_build',{'page':['2']}))
                reports.append(measure('cached_after_stable_rebuild',{'page':['3']}))
        finally:con.close()
    args.report.write_text(json.dumps({'scope':'SYNTHETIC ONLY; not Live measurements',
        'cache_ttl':'none; exact DB/WAL stat fingerprint',
        'stage_times':'inclusive; SQL fetch/execute timings overlap projection/classification timings',
        'runs':reports},ensure_ascii=False,indent=2),encoding='utf-8')
    print('Synthetic profile:',args.report)


if __name__=='__main__':main()
