"""Separate client-body, server-request and detached-worker completion clocks."""
import re
from validation.v3132_evidence import require, strict_json


def validate_completions(folder, events):
    records = {}; kinds = {}; sequence = 0
    client_finished=strict_json((folder/'client-result.json').read_text(encoding='utf-8'))['finished_ns']
    for line in (folder/'request-completions.jsonl').read_text(encoding='utf-8').splitlines():
        value = strict_json(line); r = value['completion']; rid = r['request_id']
        require(value['identity_id']==r['identity_id']==events[0]['identity_id'], 'completion origin mismatch')
        require(type(value['sequence']) is int and value['sequence']>sequence, 'completion sequence mismatch')
        sequence = value['sequence']
        require(value['at_ns']<=client_finished, 'completion after client final drain')
        require(value['kind'] in {'server_request_complete','worker_complete'}, 'unknown completion kind')
        seen = kinds.setdefault(rid, set())
        require(value['kind'] not in seen, 'completion event reused'); seen.add(value['kind'])
        for k,v in records.get(rid,{}).items():
            if v is not None and k not in {'worker_expected'}:
                require(r[k]==v, 'completion history changed')
        require(r['request_started_ns']<=value['at_ns'], 'completion precedes request')
        for k in ('request_end_ns','worker_end_ns','lease_released_ns'):
            if r[k] is not None:require(r[k]<=value['at_ns'], 'future completion event')
        records[rid]=r
    def check(h, ack, deadline, worker=False, no_lease=False):
        rid=h['request_id']; require(rid in records, 'missing server completion event')
        r=records[rid]; a=ack['record']
        require('server_request_complete' in kinds[rid], 'server request not complete')
        require(r['identity_id']==h['identity_id']==ack['provenance']['identity_id'], 'completion run identity mismatch')
        require(ack['provenance']==h['provenance'], 'completion process provenance mismatch')
        require(a.keys()==r.keys(), 'incomplete completion receipt')
        require(all(v==r[k] for k,v in a.items() if v is not None), 'completion receipt/log mismatch')
        require(all(r[k]==h[k] for k in ('request_id','operation_key','path')), 'completion request/key/path mismatch')
        require(all(type(v) is int for v in (r['request_started_ns'],r['request_end_ns'],ack['observed_ns'])), 'invalid completion clock')
        require(type(r['worker_expected']) is bool, 'invalid worker expectation')
        require(h['started_ns']<=r['request_started_ns']<=r['request_end_ns']<=ack['observed_ns']<=deadline,
                'server completion outside operation cycle')
        require(h['finished_ns']<=ack['observed_ns'], 'completion acknowledgment precedes body read')
        # Body receipt and server function return are intentionally NOT ordered.
        require(a['request_end_ns'] is not None, 'ack without server request end')
        if r['lease_id'] is not None:
            require(re.fullmatch('[0-9a-f]{32}',r['lease_id']) is not None and type(r['lease_acquired_ns']) is int and type(r['lease_released_ns']) is int, 'owned lease release evidence missing')
            require(r['request_started_ns']<=r['lease_acquired_ns']<=r['lease_released_ns'], 'owned lease not released')
            upper=r['worker_end_ns'] if r['worker_expected'] else r['request_end_ns']
            require(type(upper) is int, 'logical completion missing')
            require(r['lease_released_ns']<=upper, 'lease released after logical completion')
        else:require(r['lease_acquired_ns'] is None and r['lease_released_ns'] is None, 'release without owned lease')
        if no_lease:require(r['lease_id'] is None and not r['worker_expected'], 'rejected request owns foreign lease/worker')
        if worker:
            require(r['worker_expected'] is True and 'worker_complete' in kinds[rid], 'missing actual worker completion')
            require(r['worker_started_ns']<=r['worker_end_ns']<=ack['observed_ns']<=deadline, 'worker outside logical cycle')
            require(a['worker_end_ns']==r['worker_end_ns'], 'worker completion not acknowledged')
            require(r['lease_id'] is not None, 'worker missing owned lease')
        return r
    for event in events:
        for key in ('http','replay_http','duplicate_http'):
            if key not in event:continue
            h=event[key]
            if h['method']!='POST':continue
            r=check(h,h['completion'],event['started_ns'],no_lease=key=='duplicate_http')
            if h['status'] in {200,202}:require(r['lease_id'] is not None, 'successful resource request missing lease')
        for h in event.get('http_results',[])+event.get('busy_http_results',[]):
            check(h,h['completion'],event['started_ns'],no_lease=True)
        if event['name']=='apply_completed':
            check(event['http'],event['worker_completion'],event['started_ns'],worker=True)
    return records
