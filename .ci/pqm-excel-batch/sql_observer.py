"""Service-only observation. No replacement resolver results or snapshot tokens.

Function profiling reads existing frame locals. It never invokes a product guard,
starts a transaction, primes a cache or issues diagnostic SQL during the scenario.
EXPLAIN runs only after the scenario, before synthetic storage cleanup.
"""
from pathlib import Path
import copy,hashlib,json,re,sqlite3,sys,time,urllib.parse,urllib.request
from contextlib import contextmanager,closing
from unittest.mock import patch

def literal(value):
    if isinstance(value,sqlite3.Connection):return {'connectionID':id(value)}
    if isinstance(value,Path):return str(value)
    if isinstance(value,dict):return {str(k):literal(v) for k,v in value.items()}
    if isinstance(value,(tuple,list)):return [literal(v) for v in value]
    if value is None or isinstance(value,(str,int,float,bool)):return value
    if isinstance(value,bytes):return {'bytesHex':value.hex()}
    return {'type':type(value).__name__}


# These are full SQL statements emitted by the frozen AS/AP functions. Exact
# token equality proves the positive WHERE and the complete CTE dataflow. This
# is deliberately not SQL inference or a general SQL parser. Unknown shapes
# fail closed; new product SQL requires explicit review of this small allowlist.
_LEX = re.compile(r"(?P<space>\s+)|(?P<string>'(?:''|[^'])*')|(?P<line>--[^\r\n]*)|(?P<block>/\*.*?\*/)|(?P<identifier>[A-Za-z_][A-Za-z_0-9]*)|(?P<number>[0-9]+)|(?P<operator><>|!=|<=|>=|\|\|)|(?P<punct>[(),.*?=+\-/<>;])", re.S)

def _sql_tokens(sql):
    if not isinstance(sql,str):return None
    tokens=[];pos=0
    while pos<len(sql):
        match=_LEX.match(sql,pos)
        if match is None:return None
        kind=match.lastgroup;value=match.group();pos=match.end()
        if kind in {'space','line','block'}:
            # SQLite's OVER lookahead does not treat comments before '(' like
            # whitespace. Such a variant is not harmless formatting.
            if kind in {'line','block'} and tokens and tokens[-1]=='over':return None
            continue
        # String contents (notably JSON paths) are never case-folded or stripped.
        tokens.append(value.lower() if kind=='identifier' else value)
    if tokens and tokens[-1]==';':tokens.pop()
    return tuple(tokens)

def normalized(sql):
    tokens=_sql_tokens(sql)
    return ' '.join(tokens) if tokens is not None else ''

_CANONICAL_RAW = (('classification-primary-point-v1', 'supplier_classification.py', '_primary_records', 'point', "SELECT supplier_code,id,json_extract(payload,'$.tenderers[0].identifier.id'),\n      json_extract(payload,'$.tenderers[0].address.countryName'),\n      json_extract(payload,'$.tenderers[0].address.countryName_en'),\n      json_extract(payload,'$.tenderers[0].address.countryName_uk'),\n      json_extract(payload,'$.tenderers[0].address.countryName_ru'),\n      json_extract(payload,'$.tenderers[0].address.countryCode'),\n      json_extract(payload,'$.tenderers[0].legalForm'),\n      json_extract(payload,'$.tenderers[0].legalFormCode'),\n      json_extract(payload,'$.tenderers[0].organizationType'),\n      json_extract(payload,'$.tenderers[0].typeOfEntity'),\n      json_extract(payload,'$.tenderers[0].identifier.legalName'),\n      json_extract(payload,'$.tenderers[0].name'),source_date FROM (SELECT supplier_code,id,\n              CASE WHEN json_valid(raw_json) THEN raw_json ELSE '{}' END payload,\n              COALESCE(date_published,'') source_date FROM submissions WHERE supplier_code=?\n              ORDER BY COALESCE(date_published,'') DESC, id DESC LIMIT 1)"), ('edr-admission-sandbox-v1', 'edr_sync_v2.py', 'canonical_supplier_edr_states', 'edr', "WITH raw_admissions AS (\n          SELECT s.supplier_code,s.id source_submission_id,COALESCE(NULLIF(af.protocol_date,''),NULLIF(q.decision_date,'')) raw_date,COALESCE(NULLIF(af.protocol_officer,''),'') officer\n          FROM submissions s JOIN application_fields af ON af.submission_id=s.id\n          LEFT JOIN qualifications q ON q.id=s.qualification_id WHERE (af.protocol_decision='admit' AND (q.status='active' OR q.id IS NULL)) AND s.supplier_code IN (?)\n        ), normalized_admissions AS (\n          SELECT *,CASE WHEN raw_date GLOB '[0-3][0-9].[0-1][0-9].[12][0-9][0-9][0-9]*'\n            THEN SUBSTR(raw_date,7,4)||'-'||SUBSTR(raw_date,4,2)||'-'||SUBSTR(raw_date,1,2)\n            ELSE SUBSTR(raw_date,1,10) END occurred_at FROM raw_admissions\n        ), ranked_admissions AS (\n          SELECT *,ROW_NUMBER() OVER (PARTITION BY supplier_code\n            ORDER BY occurred_at DESC,source_submission_id DESC) row_number\n          FROM normalized_admissions WHERE COALESCE(occurred_at,'')<>''\n        ) SELECT supplier_code,source_submission_id,raw_date,officer\n          FROM ranked_admissions"), ('edr-admission-production-v1', 'edr_sync_v2.py', 'canonical_supplier_edr_states', 'edr', "WITH raw_admissions AS (\n          SELECT s.supplier_code,s.id source_submission_id,COALESCE(NULLIF(af.protocol_date,''),NULLIF(q.decision_date,''),NULLIF(s.date_published,'')) raw_date,COALESCE(NULLIF(af.protocol_officer,''),'') officer\n          FROM submissions s JOIN application_fields af ON af.submission_id=s.id\n          LEFT JOIN qualifications q ON q.id=s.qualification_id WHERE af.protocol_decision='admit' AND s.supplier_code IN (?)\n        ), normalized_admissions AS (\n          SELECT *,CASE WHEN raw_date GLOB '[0-3][0-9].[0-1][0-9].[12][0-9][0-9][0-9]*'\n            THEN SUBSTR(raw_date,7,4)||'-'||SUBSTR(raw_date,4,2)||'-'||SUBSTR(raw_date,1,2)\n            ELSE SUBSTR(raw_date,1,10) END occurred_at FROM raw_admissions\n        ), ranked_admissions AS (\n          SELECT *,ROW_NUMBER() OVER (PARTITION BY supplier_code\n            ORDER BY occurred_at DESC,source_submission_id DESC) row_number\n          FROM normalized_admissions WHERE COALESCE(occurred_at,'')<>''\n        ) SELECT supplier_code,source_submission_id,occurred_at,officer\n          FROM ranked_admissions WHERE row_number=1"))
_CANONICAL = {_sql_tokens(q):(name,filename,function,scope) for name,filename,function,scope,q in _CANONICAL_RAW}
assert len(_CANONICAL)==3 and None not in _CANONICAL

def addressed_ranking(sql,edr):
    tokens=_sql_tokens(sql);shape=_CANONICAL.get(tokens)
    # Frozen single-supplier classification uses LIMIT 1, not a window query.
    # Only the two complete, source-restricted EDR window shapes are admitted.
    return bool(shape and edr and shape[3]=='edr' and 'row_number' in tokens)


# Auxiliary exemptions are positive rules, never a fallback for unknown SQL.
# A primary/classification signal always dominates an auxiliary caller frame.
_CLASSIFICATION_AUX = (
    ('primary-table-list', '_primary_records', "SELECT name FROM sqlite_master WHERE type='table'", 'point'),
    ('primary-table-info', '_primary_records', 'PRAGMA table_info(submissions)', 'point'),
    ('revision-database-list', '_revision', 'PRAGMA database_list', 'outside'),
    ('snapshot-begin', '_classification_snapshot', 'BEGIN', 'outside'),
    ('snapshot-schema', '_classification_snapshot', 'PRAGMA schema_version', 'outside'),
    ('batch-schema', '_batch_snapshot_key', 'PRAGMA schema_version', 'outside'),
    ('snapshot-rollback', '_classification_snapshot', 'ROLLBACK', 'rollback'),
    ('aliases-only', '_alias_context', "SELECT DISTINCT supplier_code FROM submissions WHERE COALESCE(supplier_code,'')<>''", 'outside'),
)
_PROFILE_QUALIFICATIONS_SQL = "WITH contract_events AS (\n          SELECT rc.id,CASE WHEN rc.status='active' AND NOT (\n              rc.status='active'\n      AND LOWER(COALESCE(f.status,''))='active'\n      AND (COALESCE(json_extract(f.raw_json,'$.qualificationPeriod.endDate'),'')=''\n        OR date(substr(json_extract(f.raw_json,'$.qualificationPeriod.endDate'),1,10))>=date('now')))\n            THEN 'expired' ELSE rc.status END status,COALESCE(NULLIF(f.pretty_id,''),f.id) framework_id,\n            f.title framework_title,f.dk_code,COALESCE(fo.marketplace_url,'') marketplace_url,\n            COALESCE(\n              (SELECT COALESCE(NULLIF(json_extract(doc.value,'$.datePublished'),''),\n                               NULLIF(json_extract(doc.value,'$.dateModified'),''))\n                 FROM json_each(COALESCE(rc.raw_json,'{}'),'$.milestones') milestone\n                 JOIN json_each(milestone.value,'$.documents') doc\n                WHERE COALESCE(NULLIF(json_extract(doc.value,'$.datePublished'),''),\n                               NULLIF(json_extract(doc.value,'$.dateModified'),'')) IS NOT NULL\n                ORDER BY PQM_TIMESTAMP_US(COALESCE(NULLIF(json_extract(doc.value,'$.datePublished'),''),\n                                  NULLIF(json_extract(doc.value,'$.dateModified'),''))) DESC,\n                         milestone.key DESC,doc.key DESC LIMIT 1),\n              (SELECT NULLIF(json_extract(milestone.value,'$.dateModified'),'')\n                 FROM json_each(COALESCE(rc.raw_json,'{}'),'$.milestones') milestone\n                WHERE NULLIF(json_extract(milestone.value,'$.dateModified'),'') IS NOT NULL\n                ORDER BY PQM_TIMESTAMP_US(json_extract(milestone.value,'$.dateModified')) DESC,\n                         milestone.key DESC LIMIT 1),\n              NULLIF(json_extract(rc.raw_json,'$.date'),''),NULLIF(q.decision_date,'')\n            ) event_date,\n            CASE WHEN rc.status='terminated' THEN 'Рішення про виключення'\n                 WHEN rc.status='active' THEN 'Рішення про включення'\n                 ELSE 'Рішення / зміна статусу' END event_label\n          FROM registry_contracts rc LEFT JOIN frameworks f ON f.id=rc.framework_id\n          LEFT JOIN framework_officers fo ON fo.framework_id=rc.framework_id\n          LEFT JOIN qualifications q ON q.id=rc.qualification_id\n          WHERE rc.supplier_code=?), ranked AS (\n          SELECT contract_events.*,ROW_NUMBER() OVER (PARTITION BY framework_id\n            ORDER BY PQM_TIMESTAMP_US(event_date) DESC,id DESC) rn FROM contract_events)\n          SELECT id,status,framework_id,framework_title,dk_code,marketplace_url,event_date,event_label FROM ranked\n          WHERE rn=1 ORDER BY COALESCE(dk_code,''),COALESCE(framework_title,''),framework_id"
_CARD_AUXILIARY_SITES = (('edr_sync_v2.py', '_closed_manager_history'), ('edr_sync_v2.py', '_columns'), ('edr_sync_v2.py', '_current_managers'), ('edr_sync_v2.py', '_eligible_codes'), ('edr_sync_v2.py', '_event_exists'), ('edr_sync_v2.py', '_existing_codes'), ('edr_sync_v2.py', '_insert_event'), ('edr_sync_v2.py', '_latest_application_managers'), ('edr_sync_v2.py', '_latest_application_names'), ('edr_sync_v2.py', '_manager_identity_evidence'), ('edr_sync_v2.py', '_profiles'), ('edr_sync_v2.py', '_record_prozorro_status_event'), ('edr_sync_v2.py', '_table_exists'), ('edr_sync_v2.py', 'active_qualification_dates'), ('edr_sync_v2.py', 'apply'), ('edr_sync_v2.py', 'build_preview'), ('edr_sync_v2.py', 'canonical_prozorro_statuses'), ('edr_sync_v2.py', 'canonical_sandbox_officer'), ('edr_sync_v2.py', 'canonical_supplier_edr_states'), ('edr_sync_v2.py', 'current_verification_event'), ('edr_sync_v2.py', 'current_verification_projections'), ('edr_sync_v2.py', 'materialize_effective_admission'), ('edr_sync_v2.py', 'migrate'), ('edr_sync_v2.py', 'monitoring_eligibility'), ('edr_sync_v2.py', 'projected_verification_officer'), ('edr_sync_v2.py', 'prozorro_statuses'), ('edr_sync_v2.py', 'record_admission_event'), ('edr_sync_v2.py', 'record_prozorro_contract_status_event'), ('edr_sync_v2.py', 'record_prozorro_framework_status_event'), ('nazk_evidence.py', '_columns'), ('nazk_evidence.py', 'add_evidence'), ('nazk_evidence.py', 'event'), ('nazk_evidence.py', 'get'), ('nazk_evidence.py', 'migrate'), ('nazk_evidence.py', 'record_channel'), ('nazk_evidence.py', 'set_person_tax_id'), ('nazk_evidence.py', 'set_responsible_officer'), ('nazk_evidence.py', 'update_evidence'), ('nazk_workflow.py', '_manager_id'), ('nazk_workflow.py', '_submission_documents'), ('nazk_workflow.py', 'archive_duplicate_nazk_checks'), ('nazk_workflow.py', 'complete_submission_nazk_check'), ('nazk_workflow.py', 'complete_supplier_nazk_check'), ('nazk_workflow.py', 'ensure_submission_nazk_control'), ('nazk_workflow.py', 'get_submission_nazk_control'), ('nazk_workflow.py', 'get_submission_nazk_state'), ('nazk_workflow.py', 'get_submission_nazk_states'), ('nazk_workflow.py', 'get_supplier_application_nazk_state'), ('nazk_workflow.py', 'get_supplier_nazk_state'), ('nazk_workflow.py', 'mark_supplier_nazk_request_sent'), ('nazk_workflow.py', 'reconcile_active_supplier_nazk'), ('nazk_workflow.py', 'reconcile_supplier_nazk'), ('nazk_workflow.py', 'registry_matches'), ('nazk_workflow.py', 'save_submission_manager_tax_id'), ('nazk_workflow.py', 'submission_manager_tax_context'), ('nazk_workflow.py', 'transitional_submission_backfill_dry_run'), ('runtime_memory.py', '__exit__'), ('server.py', 'bids_db'), ('server.py', 'card_known_manager'), ('server.py', 'db'), ('server.py', 'latest_current'), ('server.py', 'latest_supplier_submission_name'), ('server.py', 'require_supplier_classification_schema'), ('server.py', 'supplier_classification_details'), ('server.py', 'supplier_profile'), ('supplier_contacts.py', 'supplier_contacts'), ('supplier_manual_classification.py', 'build_index'), ('supplier_manual_classification.py', 'current_record'), ('supplier_manual_classification.py', 'ensure_schema'), ('supplier_manual_classification.py', 'history'), ('supplier_manual_classification.py', 'is_known'), ('supplier_manual_classification.py', 'known_codes'), ('supplier_manual_classification.py', 'save_many'))

def _auxiliary_rule(event,tokens,origin,controlled,rank,target):
    if tokens is None or not origin:return None
    first=origin[0];pairs=set(origin);scope=event.get('classificationScope')
    params=event.get('parameters');captured=event.get('parametersCaptured')is True
    primary_frame=any(function=='_primary_records'for _,function in origin)
    if controlled:
        for rule,function,sql,mode in _CLASSIFICATION_AUX:
            if first!=('supplier_classification.py',function)or tokens!=_sql_tokens(sql):continue
            if mode=='point':
                if scope==[target]and params==[]and captured:return rule
            elif not primary_frame and scope=='not-primary':
                if mode=='rollback'and params is None and event.get('parametersCaptured')is False:return rule
                if mode=='outside'and params==[]and captured:return rule
        return None
    # Positively identified, non-classification card work remains outside this
    # guard's business scope. No unknown/missing origin/scope gets this exemption.
    # Any classification filename/frame/scope above already forces controlled.
    card=('server.py','supplier_profile')in pairs
    if not(card and scope=='not-primary'and first in _CARD_AUXILIARY_SITES):return None
    if rank:
        if first==('server.py','supplier_profile')and tokens==_sql_tokens(_PROFILE_QUALIFICATIONS_SQL)and params==[target]and captured:return 'card-qualification-history'
        return None
    if captured:return 'confirmed-nonclassification-card-context'
    if tokens in {('begin',),('commit',),('rollback',)}and params is None and event.get('parametersCaptured')is False:return 'card-context-transaction'
    return None

def card_criterion(events,target='00135390'):
    primary=[e for e in events if e.get('kind')=='function-call' and e.get('function')=='_primary_records']
    global_primary=sum(e.get('scope') is None for e in primary)
    violations=[];rankings=[];queries=[];auxiliary=[]
    if not isinstance(target,str) or not target:
        violations.append({'reason':'invalid-literal-target'})
    for e in primary:
        if e.get('scope')!=[target]:
            violations.append({'eventID':e.get('eventID'),'reason':'global-or-unconfirmed-primary-scope','scope':e.get('scope')})
    for e in events:
        if e.get('kind')!='sql':
            if 'submittedSQL'in e or 'sql'in e:
                entry={'eventID':e.get('eventID'),'allowed':False,'reason':'SQL-fields-with-unconfirmed-event-kind'};queries.append(entry);violations.append(entry)
            continue
        sql=e.get('submittedSQL');tokens=_sql_tokens(sql)
        rows=e.get('origin');origin=[(v.get('file'),v.get('function'))for v in rows if isinstance(v,dict)]if isinstance(rows,list)else[]
        classification=('supplier_classification.py','_primary_records')in origin
        edr=('edr_sync_v2.py','canonical_supplier_edr_states')in origin
        rank=bool(tokens and any(tokens[i:i+2]==('row_number','(')for i in range(len(tokens)-1)))
        shape=_CANONICAL.get(tokens)
        # Context is decided before examining SQL spelling or recognition.
        # Missing scope is not proof of being outside primary/classification.
        controlled=(any(file=='supplier_classification.py'or function=='_primary_records'for file,function in origin)
                    or e.get('classificationScope')!='not-primary')
        rule=_auxiliary_rule(e,tokens,origin,controlled,rank,target)if shape is None else None
        if rule:
            entry={'eventID':e.get('eventID'),'allowed':True,'disposition':'auxiliary','rule':rule,'controlled':controlled,'submittedSQLSHA256':hashlib.sha256(sql.encode()).hexdigest()}
            queries.append(entry);auxiliary.append(entry);continue
        parameters=e.get('parameters')
        bound=isinstance(parameters,list) and parameters==[target] and e.get('parametersCaptured') is True
        scope=e.get('classificationScope');scope_ok=bool(shape and(scope==[target] if shape[3]=='point' else scope=='not-primary'))
        origin_ok=bool(shape and (shape[1],shape[2]) in origin and not(classification and edr))
        allowed=bool(shape and bound and scope_ok and origin_ok and (not rank or addressed_ranking(sql,edr)))
        reason=('unrecognized-canonical-sql-shape' if shape is None else 'bound-parameter-not-confirmed-target' if not bound else 'origin-not-confirmed' if not origin_ok else 'scope-not-confirmed' if not scope_ok else 'ranking-source-not-confirmed' if not allowed else 'canonical-source-and-dataflow-confirmed')
        entry={'eventID':e.get('eventID'),'classification':classification,'edr':edr,'addressed':bool(shape and bound),'allowed':allowed,'shape':shape[0]if shape else None,'controlled':controlled,'scope':scope,'reason':reason,'submittedSQLSHA256':hashlib.sha256(sql.encode()).hexdigest()if isinstance(sql,str)else None}
        queries.append(entry)
        if rank:rankings.append(entry)
        if not allowed:violations.append(entry)
    return {'allowed':global_primary==0 and not violations,'target':target,'globalPrimary':global_primary,'rankings':rankings,'violations':violations,'queries':queries,'auxiliary':auxiliary}

class Observer:
    def __init__(self,sc,provenance):
        self.sc=sc;self.provenance=provenance;self.events=[];self.phase='setup';self.connections={};self.stack=[];self._real_connect=sqlite3.connect;self._previous=None
    def emit(self,kind,**data):
        e={'eventID':len(self.events),'kind':kind,'phase':self.phase,'monotonicNS':time.monotonic_ns(),**literal(data)};self.events.append(e);return e
    def connection(self,c):
        try:return {'connectionID':id(c),'in_transaction':c.in_transaction,'total_changes':c.total_changes}
        except sqlite3.ProgrammingError:return {'connectionID':id(c),'closed':True}
    def cache(self):
        # Reads only; never acquires the product lock from inside a profile hook.
        batch=self.sc._CACHE.get('batch');records=self.sc._CACHE['records']
        return {'batchPresent':batch is not None,'batchKey':literal(batch[0]) if batch else None,
                'fingerprintsValid':all(code in records and records[code][0]==fp for code,fp in batch[1]) if batch else None,
                'recordCount':len(records),'policyRevision':self.sc._POLICY_INPUTS,'classifierVersion':self.sc.VERSION}
    def stamps(self,c):
        name=self.connections.get(id(c),{}).get('database')
        if not name or name==':memory:':return None
        p=Path(name).resolve();result={}
        for label,path in [('main',p),('WAL',Path(str(p)+'-wal'))]:
            try:s=path.stat();result[label]={'path':str(path),'inode':s.st_ino,'size':s.st_size,'mtime_ns':s.st_mtime_ns}
            except FileNotFoundError:result[label]={'path':str(path),'exists':False}
        return result
    def checkpoint(self,label):
        self.emit('checkpoint',label=label,cache=self.cache(),connections=[dict(v,state=self.connection(v['object']),stamps=self.stamps(v['object'])) for v in self.connections.values()])
    def profile(self,frame,event,arg):
        if self._previous:self._previous(frame,event,arg)
        if Path(frame.f_code.co_filename).name!='supplier_classification.py':return
        fn=frame.f_code.co_name;loc=frame.f_locals;c=loc.get('con')
        if fn not in {'_revision','_classification_snapshot','_batch_snapshot_key','resolve_many','_primary_records','classify','_alias_context'} or event not in {'call','return'}:return
        d={'function':fn,'line':frame.f_lineno,'connection':self.connection(c) if isinstance(c,sqlite3.Connection) else None,'cache':self.cache()}
        if c is not None:d['stamps']=self.stamps(c)
        if fn in {'resolve_many','_primary_records'}:d['scope']=literal(loc.get('supplier_codes'))
        if fn=='_revision' and event=='return':d['sourceRevision']=literal(arg)
        if fn in {'_classification_snapshot','_batch_snapshot_key'}:
            token=loc.get('token',{});d.update(token=literal(token),owned=loc.get('owned'),beforeRevision=literal(loc.get('before')),schemaRevision=loc.get('schema',token.get('schema')))
        if fn=='_batch_snapshot_key' and event=='return':
            token=loc.get('token',{});batch=self.sc._CACHE.get('batch');reason=None
            if token.get('connection') is not c:reason='foreign-connection'
            elif not token.get('active'):reason='inactive-proof'
            elif not token.get('stable'):reason='unstable-or-unowned-proof'
            elif not c.in_transaction:reason='no-transaction'
            elif token.get('changes')!=c.total_changes:reason='connection-changes'
            elif 'current' not in loc:reason='schema-revision-changed'
            elif loc['current']!=token.get('revision'):reason='source-revision-changed'
            d.update(key=literal(arg),eligibilityReason=reason or 'eligible',batchKeyEqual=(arg==batch[0]) if batch and arg is not None else False,
                     cacheDecision=('proof-ineligible:'+str(reason)) if arg is None else 'batch-absent' if batch is None else 'batch-key-mismatch' if arg!=batch[0] else 'fingerprint-invalid' if not d['cache']['fingerprintsValid'] else 'warm-cache-eligible')
        if fn=='_primary_records' and event=='call':
            parent=frame.f_back
            if parent and parent.f_code.co_name=='resolve_many':
                key=parent.f_locals.get('batch_key');batch=self.sc._CACHE.get('batch')
                d['fallbackReason']='point-primary-required' if loc.get('supplier_codes') is not None else 'ineligible-proof' if key is None else 'batch-absent' if batch is None else 'batch-key-mismatch' if batch[0]!=key else 'fingerprint-invalid' if not d['cache']['fingerprintsValid'] else 'UNEXPLAINED: eligible matching cache'
                d['snapshot']=literal(parent.f_locals.get('snapshot'));d['batchKey']=literal(key)
        if event=='return':d['resultCount']=len(arg) if isinstance(arg,(dict,list,tuple)) else None
        self.emit('function-'+event,**d)
    def trace(self,c,sql):
        frame=sys._getframe(1);origin=[];scope='not-primary';f=frame
        while f:
            filename=Path(f.f_code.co_filename).name
            if filename not in {'sql_observer.py','mock.py'}:origin.append({'file':filename,'function':f.f_code.co_name,'line':f.f_lineno})
            if filename=='supplier_classification.py' and f.f_code.co_name=='_primary_records':scope=literal(f.f_locals.get('supplier_codes'))
            f=f.f_back
        active=self.stack[-1] if self.stack and self.stack[-1]['connectionID']==id(c) else None
        self.emit('sql',connectionID=id(c),sql=sql,submittedSQL=active['sql'] if active else sql,
                  parameters=active['parameters'] if active else None,parametersCaptured=active is not None,
                  origin=origin,classificationScope=scope)
    @contextmanager
    def installed(self):
        observer=self;real=self._real_connect
        class Cursor(sqlite3.Cursor):
            def execute(self,sql,parameters=()):
                observer.stack.append({'connectionID':id(self.connection),'sql':sql,'parameters':literal(parameters)})
                try:return super().execute(sql,parameters)
                finally:observer.stack.pop()
        class Connection(sqlite3.Connection):
            def execute(self,sql,parameters=()):
                observer.stack.append({'connectionID':id(self),'sql':sql,'parameters':literal(parameters)})
                try:return super().execute(sql,parameters)
                finally:observer.stack.pop()
            def cursor(self,*args,**kwargs):
                if args or 'factory' in kwargs:raise RuntimeError('Diagnostic cannot safely observe a custom cursor factory')
                return super().cursor(factory=Cursor)
            def close(self):
                observer.emit('connection-close-before',state=observer.connection(self),stamps=observer.stamps(self))
                try:return super().close()
                finally:observer.emit('connection-close-after',state=observer.connection(self),stamps=observer.stamps(self))
        def connect(*args,**kwargs):
            supplied=args[5] if len(args)>5 else kwargs.get('factory',sqlite3.Connection)
            if not isinstance(supplied,type) or not issubclass(supplied,sqlite3.Connection):raise RuntimeError('Diagnostic cannot safely compose a non-Connection factory')
            # Preserve the actual factory's context/commit/rollback/close policy.
            # In particular runtime_memory.ClosingConnection remains in the MRO.
            factory=Connection if supplied is sqlite3.Connection else type('Observed'+supplied.__name__,(Connection,supplied),{})
            positional=list(args);options=dict(kwargs)
            if len(positional)>5:positional[5]=factory
            else:options['factory']=factory
            c=real(*positional,**options);database=str(args[0] if args else kwargs.get('database'));original=database
            if database.startswith('file:'):database=urllib.request.url2pathname(urllib.parse.urlsplit(database).path)
            observer.connections[id(c)]={'connectionID':id(c),'database':database,'originalDatabaseArgument':original,'factory':supplied.__module__+'.'+supplied.__qualname__,'object':c}
            c.set_trace_callback(lambda sql:observer.trace(c,sql));observer.emit('connection-open',state=observer.connection(c),stamps=observer.stamps(c));return c
        self._previous=sys.getprofile();sys.setprofile(self.profile)
        try:
            with patch.object(sqlite3,'connect',connect):yield self
        finally:sys.setprofile(self._previous)
    def phase_events(self,phase):return [v for v in self.events if v['phase']==phase]
    def counts(self,phase):
        events=self.phase_events(phase)
        return {'globalPrimary':sum(v.get('kind')=='function-call' and v.get('function')=='_primary_records' and v.get('scope') is None for v in events),
                'pureClassify':sum(v.get('kind')=='function-call' and v.get('function')=='classify' for v in events)}
    def plans(self,database,connection_factory=None):
        # Invoked only after scenario completion/failure. Never changes its proof.
        # Product db() registers its real SQL functions. Use it only AFTER the
        # scenario, so EXPLAIN has the actual function environment without
        # changing the observed primer/oracle/candidate connection lifecycle.
        with closing(connection_factory() if connection_factory else self._real_connect(database)) as c:
            c.execute('PRAGMA query_only=ON')
            for v in self.events:
                if v['kind']!='sql' or not re.match(r'^\s*(SELECT|WITH)\b',v['submittedSQL'],re.I):continue
                try:
                    params=v['parameters'] if v['parametersCaptured'] else ()
                    v['queryPlan']=[list(r) for r in c.execute('EXPLAIN QUERY PLAN '+v['submittedSQL'],params)]
                except Exception as exc:v['queryPlanError']=repr(exc)
    def close_remaining(self):
        # Only connections created by this observation context, after scenario.
        for v in self.connections.values():
            c=v['object']
            if not self.connection(c).get('closed'):c.close()
    def payload(self):return {'schema':1,'provenance':self.provenance,'observationOnly':True,'events':self.events,'phases':sorted({v['phase'] for v in self.events}), 'planTiming':'after scenario, before synthetic cleanup'}
