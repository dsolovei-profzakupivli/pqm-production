"""Test-only phase markers. No Mock argument retention, graph copies or forced GC."""
from contextlib import ExitStack, contextmanager
import contextvars
import uuid
import functools
import json
import os
import threading
import time
from unittest.mock import patch

@contextmanager
def phases(server, sync, review, output, memory):
    import edr_json_stream
    import edr_resource_slot
    from validation.v3132_completion import Completions
    from validation.v3132_evidence import CONTEXT
    completion=Completions(output, CONTEXT['id'])
    lock=threading.Lock()
    sequence=[0]
    request_context=contextvars.ContextVar("resource_request", default=None)
    with (output/'phase-markers.jsonl').open('w',encoding='utf-8') as log, ExitStack() as stack:
        def event(name,edge,span,extra=None):
            item={'phase':name,'edge':edge,'span_id':span,'request':request_context.get(),'at_ns':time.monotonic_ns(),**(extra or {}),'time':time.time(),'monotonic':time.monotonic(),
                  'identity_id':__import__('validation.v3132_evidence',fromlist=['CONTEXT']).CONTEXT['id'],'pid':os.getpid(),'thread':threading.get_ident(),'memory':memory()}
            with lock:
                sequence[0]+=1;item['sequence']=sequence[0]
                log.write(json.dumps(item)+'\n');log.flush()
        def instrument(fn,name):
            @functools.wraps(fn)
            def run(*args,**kwargs):
                # JSON diagnostics/health responses are excluded from HTTP phases.
                selected=name!='http_json' or args[0].path.split('?')[0].startswith('/api/supplier-edr-sync')
                if not selected or request_context.get() is None:return fn(*args,**kwargs)
                span=uuid.uuid4().hex;extra={}
                event(name,'begin',span)
                try:
                    result=fn(*args,**kwargs)
                    if name=='snapshot_encode_publish':extra['snapshot_id']=result
                    extra['completed']=True
                    return result
                finally:event(name,'end',span,extra)
            return run
        original_post=server.Handler.do_POST
        def post(handler):
            token=request_context.set({'request_id':handler.headers.get('X-PQM-Test-Request'),
                'operation_key':handler.headers.get('Idempotency-Key'),'path':handler.path.split('?')[0]})
            try:
                with completion.request(handler):return original_post(handler)
            finally:request_context.reset(token)
        stack.enter_context(patch.object(server.Handler,'do_POST',post))
        original_get=server.Handler.do_GET
        def get(handler):
            with completion.request(handler):return original_get(handler)
        stack.enter_context(patch.object(server.Handler,'do_GET',get))
        stack.enter_context(completion.observe_leases(edr_resource_slot.GATE,edr_resource_slot.Lease))
        # Copy only small correlation metadata into the asynchronous worker.
        original_init=threading.Thread.__init__
        def init(thread,*args,**kwargs):
            target=kwargs.get('target')
            if target is not None and request_context.get() is not None:
                if target is server.supplier_edr_sync_worker:target=completion.worker(target)
                copied=contextvars.copy_context()
                kwargs['target']=lambda *a,**k:copied.run(target,*a,**k)
            original_init(thread,*args,**kwargs)
        stack.enter_context(patch.object(threading.Thread,'__init__',init))
        for obj,attr,name in [
            (server,'supplier_edr_sync_preview','preview_execution'),
            (server,'supplier_edr_source_snapshot','source_snapshot'),
            (server,'_google_edr_sheet_values','grid_parse'),
            (sync,'source_snapshot','source_normalize_fingerprint'),
            (sync,'build_preview','plan_projection'),
            (sync,'preview_state_digest','state_digest'),
            (sync,'apply','apply_transaction'),
            (server,'supplier_edr_localize_review_details','localize_details'),
            (server,'supplier_edr_review_cards','review_cards'),
            (review,'decorate','decorate'),
            (review.Snapshots,'put','snapshot_encode_publish'),
            (review.Snapshots,'for_export','snapshot_select_decode'),
            (server,'supplier_edr_preview_xlsx','xlsx'),
            (server.Handler,'send_json','http_json')]:
            stack.enter_context(patch.object(obj,attr,instrument(getattr(obj,attr),name)))
        yield completion
