"""Test-only execution proof: cycle -> HTTP request -> actual instrumented calls."""
import re
from collections import defaultdict
from validation.v3132_evidence import require, strict_json

PREVIEW = {'preview_execution', 'source_snapshot', 'grid_parse',
           'source_normalize_fingerprint', 'plan_projection', 'state_digest',
           'localize_details', 'review_cards', 'decorate',
           'snapshot_encode_publish', 'http_json'}
APPLY = {'source_snapshot', 'grid_parse', 'source_normalize_fingerprint',
         'plan_projection', 'state_digest', 'apply_transaction', 'decorate',
         'snapshot_encode_publish', 'http_json'}
XLSX = {'snapshot_select_decode', 'xlsx'}


def validate_operations(folder, events):
    from validation.v3132_completion_contract import validate_completions
    completions=validate_completions(folder,events)
    requests = {}
    for event in events:
        for key in ('http', 'replay_http', 'duplicate_http', 'status_http'):
            if key in event:
                h = event[key]
                require(h['request_id'] not in requests, 'HTTP evidence reused between operations')
                requests[h['request_id']] = (event, key, h)
        for h in event.get('http_results', [])+event.get('busy_http_results', []):
            require(h['request_id'] not in requests, 'HTTP evidence reused between operations')
            requests[h['request_id']] = (event, 'rejection', h)
    last_sequence=0
    spans = {}; completed = defaultdict(lambda: defaultdict(list)); stacks = {}
    for line in (folder/'phase-markers.jsonl').read_text(encoding='utf-8').splitlines():
        p = strict_json(line); r = p['request']; rid = r['request_id']
        require(rid in requests, 'internal phase belongs to unknown HTTP operation')
        event, kind, h = requests[rid]
        require(type(p['sequence']) is int and p['sequence']>last_sequence, 'internal phase sequence invalid')
        last_sequence=p['sequence']
        require(r == {k: h[k] for k in ('request_id', 'operation_key', 'path')},
                'internal phase request/key/path mismatch')
        ns = p['at_ns']; sid = p['span_id']
        require(type(ns) is int and re.fullmatch('[0-9a-f]{32}', sid) is not None,
                'invalid internal span identity/clock')
        record=completions[rid]
        upper=record['worker_end_ns'] if record['worker_expected'] else record['request_end_ns']
        require(record['request_started_ns'] <= ns <= upper, 'internal phase outside its server lifecycle')
        require(ns <= p['memory']['read_started_ns'], 'phase clock precedes measurement incorrectly')
        stack = stacks.setdefault((rid, p['thread']), [])
        if p['edge'] == 'begin':
            require(sid not in spans, 'internal span reused')
            spans[sid] = p; stack.append(sid)
        else:
            require(stack and stack.pop()==sid, 'operation phase nesting mismatch')
            begin = spans[sid]
            require(begin['request']==r and begin['phase']==p['phase'] and begin['at_ns']<=ns,
                    'operation phase begin/end mismatch')
            if p.get('completed') is True:
                completed[rid][p['phase']].append((begin['at_ns'], ns, p, begin['sequence'], p['sequence']))
    require(all(not stack for stack in stacks.values()), 'unfinished operation phases')
    keys = set(); tokens = set(); previous = 0; fresh = 0
    for event in events:
        name = event['name']; h = event.get('http')
        if h is not None:
            kind = ('preview' if h['path'].endswith('/preview') and h['status']==200 else
                    'xlsx' if h['path'].endswith('.xlsx') and h['status']==200 else
                    'apply' if name=='apply_completed' else None)
            if kind:
                start = event['operation_started_ns']
                require(type(start) is int and start<=h['started_ns']<h['finished_ns']<=event['started_ns'],
                        'HTTP operation outside declared cycle window')
                if name!='held_preview':
                    require(previous<=start, 'sequential operation begins before previous cycle completes')
                require(h['operation_key'] not in keys, 'fresh operation reuses idempotency key/replay')
                keys.add(h['operation_key']); fresh += 1
                calls = completed[h['request_id']]
                required = {'preview':PREVIEW, 'xlsx':XLSX, 'apply':APPLY}[kind]
                require(required <= set(calls), 'missing resource phases for '+name+': '+','.join(sorted(required-set(calls))))
                def ordered(left, right):
                    require(min(v[4] for v in calls[left]) < max(v[3] for v in calls[right]),
                            'internal operation phase order invalid: '+left+' -> '+right)
                if kind=='preview':
                    require(len(calls['preview_execution'])==1, 'Preview must execute exactly once')
                    for left,right in [('source_snapshot','plan_projection'),('plan_projection','state_digest'),('state_digest','localize_details'),
                                       ('localize_details','review_cards'),('review_cards','decorate'),
                                       ('preview_execution','snapshot_encode_publish'),('snapshot_encode_publish','http_json')]:
                        ordered(left,right)
                    b,e,_,bs,es=calls['preview_execution'][0]
                    for phase in PREVIEW-{'preview_execution','snapshot_encode_publish','http_json'}:
                        require(all(b<=x[0]<=x[1]<=e and bs<x[3]<x[4]<es for x in calls[phase]), 'Preview phase outside actual execution')
                if kind=='xlsx':ordered('snapshot_select_decode','xlsx')
                else:
                    token = event['snapshot_id'] if kind=='preview' else event['actual_snapshot_id']
                    pubs = calls['snapshot_encode_publish']
                    require(len(pubs)==1 and pubs[0][2]['snapshot_id']==token and token not in tokens,
                            'new server snapshot publication not proven')
                    tokens.add(token)
                    if kind=='apply':ordered('apply_transaction','snapshot_encode_publish')
        previous = event['finished_ns']
    # Replay and controlled refusal are not required to execute heavy phases.
    # In particular an XLSX retry must NOT execute the workbook builder again.
    for rid,(event,kind,h) in requests.items():
        calls=set(completed[rid])
        if kind=='replay_http':
            require(not (calls & ((PREVIEW|APPLY|XLSX)-{'http_json'})),
                    'replay unexpectedly executed resource phases')
        if kind in {'rejection','duplicate_http'}:
            require(not (calls-{'http_json'}), 'rejected request executed heavy phases')
        if event['name']=='all_conflicts_apply_correctly_blocked':
            require({'source_snapshot','grid_parse','source_normalize_fingerprint','plan_projection','state_digest','http_json'} <= calls,
                    'blocked Apply preflight execution missing')
            require(not (calls & {'apply_transaction','snapshot_encode_publish'}), 'blocked Apply performed writes')
    return {'fresh_operations':fresh, 'published_snapshots':len(tokens), 'bound_spans':len(spans)}
