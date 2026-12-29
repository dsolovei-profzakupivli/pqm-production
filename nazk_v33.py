"""Sandbox V33: scoped person reconciliation and append-only documentary coverage.

The caller owns the transaction. No network, commits, executescript or implicit
history replay. A manager history row is not a cross-history person identity.
"""
import hashlib
import json
import os
import re
import time
import nazk_evidence
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime, timezone

_reader_storage_only = ContextVar('pqm_reader_storage_only', default=False)
PRODUCT_V33_BUSINESS = True  # Release capability, independent of deployment mode.


@contextmanager
def reader_storage_only():
    token = _reader_storage_only.set(True)
    try: yield
    finally: _reader_storage_only.reset(token)


def enabled():
    return PRODUCT_V33_BUSINESS


def require_ready(con):
    """Readiness is a startup/storage invariant, never a legacy fallback switch."""
    required={'google_reader_current','google_reader_last','nazk_v33_facts','nazk_v33_proofs',
              'application_manager_observations_v33','application_manager_adoptions_v33','nazk_refresh_required_v33'}
    tables={r[0]for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if not required.issubset(tables):
        raise ValueError('Структура V33 не готова; потрібна штатна ініціалізація')
    indexes={'ix_nazk_v33_proof_person','ix_nazk_v33_proof_local','ix_nazk_v33_certificate',
             'ix_nazk_v33_local_certificate','ux_nazk_v33_proof','ix_nazk_v33_normalized',
             'ix_nazk_v33_tasks_code','ix_nazk_v33_contract_code','ix_nazk_v33_checks_person'}
    if not indexes.issubset({r[0]for r in con.execute("SELECT name FROM sqlite_master WHERE type='index'")}):
        raise ValueError('Індекси V33 не готові; потрібна штатна ініціалізація')
    for table,columns in [('google_reader_current',{'plan_json'}),('reference_sync_state',{'pending_receipt_json','last_success_receipt_json'})]:
        if not columns.issubset({r[1]for r in con.execute('PRAGMA table_info('+table+')')}):
            raise ValueError('Структура V33 не готова; потрібна штатна ініціалізація')


def now():
    return datetime.now(timezone.utc).isoformat()


def name(value):
    return ' '.join(re.sub(r"[’'`\-]+", ' ', str(value or '').casefold()).split())


def tax(value):
    text = str(value or '').strip()
    return text if re.fullmatch(r'[0-9]{10}', text) else ''


def trusted_tax(current):
    return tax(current.get('manager_tax_id')) if current and current.get('manager_tax_id_verified_at') and current.get('manager_tax_id_verified_by') else ''


def trusted_person_tax(con, current):
    from supplier_identity import trusted_nazk_rnokpp
    return trusted_nazk_rnokpp(con, current)['value']


def person_supplier_codes(con, person_name, ident):
    if not ident:
        return []
    rows = con.execute("""SELECT * FROM supplier_managers WHERE is_current=1
      AND NORMALIZE_NAME(manager_name)=? AND ((manager_tax_id=?
        AND NULLIF(manager_tax_id_verified_at,'')IS NOT NULL
        AND NULLIF(manager_tax_id_verified_by,'')IS NOT NULL) OR supplier_code=?)""",
      (name(person_name), ident, ident))
    return sorted({row['supplier_code'] for row in rows
                   if trusted_person_tax(con, dict(row)) == ident})


def day(value):
    text = str(value or '').strip()
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        return ''


def basis_date(record):
    """Credible allegation date; transport/effective dates are never substitutes."""
    return day(record.get('sentence_date')) or day(record.get('decree_date'))


def packed(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def fingerprint(record):
    # Only the material allegation; a change to transport metadata is not a new fact.
    keys = ('source_id', 'full_name', 'sentence_date', 'court_case_number',
            'offense_name', 'decision_url', 'punishment_start', 'decree_number', 'decree_date', '_fact_version')
    return hashlib.sha256(packed({k: record.get(k) for k in keys}).encode()).hexdigest()


class RecordContextError(ValueError):
    """Fail-closed client review error; never repairs or substitutes history."""
    def __init__(self, code, message, record_ids=()):
        super().__init__(message)
        self.code = code
        self.record_ids = sorted(set(record_ids))


def record_context_error_payload(error):
    result = {'error': str(error)}
    if isinstance(error, RecordContextError):
        result.update(code=error.code, record_ids=error.record_ids)
    return result


def require_record_fingerprints(records, selected, expected):
    """Require hashes of the exact review material; absent history stays absent."""
    missing_history = [i for i in selected if records[i].get('registry_source') == 'missing_evidence']
    if missing_history:
        raise RecordContextError('NAZK_HISTORICAL_RECORD_UNAVAILABLE',
            'Історичні реквізити запису не збережені. Поточні дані не підставляються замість історичних.', missing_history)
    if not isinstance(expected, dict) or any(not isinstance(expected.get(i), str) or not expected[i] for i in selected):
        raise RecordContextError('NAZK_RECORD_CONTEXT_INCOMPLETE',
            'Неповний контекст перегляду: відсутній контрольний відбиток запису. Перечитайте реквізити та погодьте їх.', selected)
    stale = [i for i in selected if expected[i] != fingerprint(records[i])]
    if stale:
        raise RecordContextError('NAZK_RECORD_FINGERPRINT_STALE',
            'Контрольний відбиток запису застарів або неправильний. Перечитайте реквізити для порівняння та повторного погодження.', stale)


def schema(con):
    statements = [
        '''CREATE TABLE IF NOT EXISTS nazk_v33_facts(
          check_id INTEGER NOT NULL REFERENCES supplier_nazk_checks(id),source_id TEXT NOT NULL,
          payload_json TEXT NOT NULL,fingerprint TEXT NOT NULL,PRIMARY KEY(check_id,source_id))''',
        '''CREATE TABLE IF NOT EXISTS nazk_v33_proofs(
          id INTEGER PRIMARY KEY,check_id INTEGER NOT NULL REFERENCES supplier_nazk_checks(id),
          supplier_code TEXT NOT NULL,manager_id INTEGER,person_name TEXT NOT NULL,tax_id TEXT NOT NULL,
          kind TEXT NOT NULL,certificate_date TEXT NOT NULL,source_id TEXT NOT NULL,
          fingerprint TEXT NOT NULL,document_url TEXT NOT NULL,evidence_id INTEGER,
          actor TEXT NOT NULL,created_at TEXT NOT NULL,comment TEXT NOT NULL)''',
        'CREATE INDEX IF NOT EXISTS ix_nazk_v33_proof_person ON nazk_v33_proofs(person_name,tax_id)',
        'CREATE INDEX IF NOT EXISTS ix_nazk_v33_proof_local ON nazk_v33_proofs(supplier_code,manager_id)',
        'CREATE INDEX IF NOT EXISTS ix_nazk_v33_certificate ON nazk_v33_proofs(person_name,tax_id,kind,certificate_date DESC)',
        'CREATE INDEX IF NOT EXISTS ix_nazk_v33_local_certificate ON nazk_v33_proofs(supplier_code,manager_id,tax_id,kind,certificate_date DESC)',
        'CREATE UNIQUE INDEX IF NOT EXISTS ux_nazk_v33_proof ON nazk_v33_proofs(check_id,kind,source_id,fingerprint,document_url,certificate_date)',
        '''CREATE TABLE IF NOT EXISTS application_manager_observations_v33(
          submission_id TEXT PRIMARY KEY,manager_name TEXT NOT NULL,tax_id TEXT NOT NULL DEFAULT '',
          observed_at TEXT NOT NULL,actor TEXT NOT NULL,revision INTEGER NOT NULL DEFAULT 1)''',
        '''CREATE TABLE IF NOT EXISTS application_manager_adoptions_v33(
          submission_id TEXT NOT NULL,revision TEXT NOT NULL,outcome TEXT NOT NULL,
          details_json TEXT NOT NULL,created_at TEXT NOT NULL,PRIMARY KEY(submission_id,revision))''',
        '''CREATE TABLE IF NOT EXISTS nazk_refresh_required_v33(
          supplier_code TEXT PRIMARY KEY,revision INTEGER NOT NULL,
          acknowledged_revision INTEGER NOT NULL DEFAULT 0,changed_at TEXT NOT NULL)''',
        'CREATE INDEX IF NOT EXISTS ix_nazk_v33_normalized ON nazk_registry(NORMALIZE_NAME(full_name))',
        'CREATE INDEX IF NOT EXISTS ix_nazk_v33_tasks_code ON operational_tasks(supplier_code,task_type,status)',
        'CREATE INDEX IF NOT EXISTS ix_nazk_v33_contract_code ON registry_contracts(supplier_code,status)',
        'CREATE INDEX IF NOT EXISTS ix_nazk_v33_checks_person ON supplier_nazk_checks(supplier_code,manager_id,workflow_status)',
    ]
    for sql in statements:
        if 'ix_nazk_v33_normalized' in sql and not con.execute("SELECT 1 FROM sqlite_master WHERE name='nazk_registry'").fetchone():
            continue
        con.execute(sql)


def active_map(con, codes=None):
    import supplier_activity
    condition = ''
    args = []
    if codes is not None:
        codes = sorted(set(str(c) for c in codes))
        if not codes:
            return {}
        condition = ' AND rc.supplier_code IN (' + ','.join('?' for _ in codes) + ')'
        args = codes
    rows = con.execute('''SELECT DISTINCT rc.supplier_code,s.id,s.framework_id,s.date_published,
      COALESCE(NULLIF(f.pretty_id,''),f.id) framework_pretty_id,f.dk_code,f.title framework_title
      FROM registry_contracts rc JOIN qualifications q ON q.id=rc.qualification_id
      JOIN submissions s ON s.id=q.submission_id JOIN frameworks f ON f.id=rc.framework_id
      WHERE ''' + supplier_activity.effective_active_sql('rc', 'f') + condition +
      ' ORDER BY rc.supplier_code,s.date_published DESC,s.id', args)
    result = {}
    for raw in rows:
        row = dict(raw)
        result.setdefault(row.pop('supplier_code'), []).append(row)
    return result


def manager(con, code):
    row = con.execute('SELECT * FROM supplier_managers WHERE supplier_code=? AND is_current=1', (code,)).fetchone()
    return dict(row) if row else None


def matches(con, person):
    import nazk_registry_evidence
    result = []
    for row in con.execute('SELECT * FROM nazk_registry WHERE NORMALIZE_NAME(full_name)=? ORDER BY source_id', (name(person),)):
        raw = dict(row)
        try:
            material = json.loads(raw.get('raw_json') or '{}')
            if isinstance(material, dict):
                material = {k: v for k, v in material.items() if k not in ('dateModified', 'updatedAt', 'loadedAt')}
        except (ValueError, TypeError):
            material = raw.get('raw_json')
        projected = nazk_registry_evidence.project_decree_fields(raw)
        projected['_fact_version'] = hashlib.sha256(packed(material).encode()).hexdigest()
        result.append(projected)
    return result


def corrected_identity(con, manager_id, old_tax):
    """Only explicit, documented same-person corrections form an identity alias."""
    if manager_id is None or not old_tax:
        return False
    manager_row=con.execute('SELECT manager_tax_id FROM supplier_managers WHERE id=?',(manager_id,)).fetchone()
    if not manager_row or tax(manager_row[0])==old_tax:
        return False
    value=old_tax
    for row in con.execute("SELECT metadata FROM operational_task_events WHERE event_type='manager_identity_admin_corrected' AND json_extract(metadata,'$.manager_id')=? ORDER BY id",(manager_id,)):
        proof=json.loads(row[0]).get('_protected',{})
        if (proof.get('same_person_confirmed') is True and re.fullmatch(r'https?://[^\s]+',str(proof.get('identity_document_url')or''))
                and proof.get('old')==value):
            value=tax(proof.get('new'))
    return value!=old_tax and value==tax(manager_row[0])


def same_person(check, current, con=None):
    if not current or name(check.get('manager_name')) != name(current.get('manager_name')):
        return False
    left, right = tax(check.get('person_tax_id')), tax(current.get('manager_tax_id'))
    if not right and con is not None:
        right = trusted_person_tax(con, current)
    if left and right:
        return left == right or bool(con is not None and check.get('manager_id')==current['id'] and corrected_identity(con,current['id'],left))
    return check.get('manager_id') is not None and check['manager_id'] == current['id']


def proof_tax_sql():
    return """COALESCE((SELECT json_extract(e.details_json,'$._protected.new_tax_id')
      FROM supplier_nazk_check_events e JOIN json_each(e.details_json,'$.proof_ids') pi
        ON pi.value=p.id WHERE e.check_id=p.check_id AND e.event_type='proof_identity_confirmed'
      ORDER BY e.id DESC LIMIT 1),p.tax_id)"""


def proof_identity_keys(con, check_id):
    # Production's legacy schema need not have the optional V33 proof table.
    # Legacy documentary bindings still require explicit identity confirmation.
    has_proofs=con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='nazk_v33_proofs'").fetchone()
    keys={r[0] for r in con.execute('SELECT '+proof_tax_sql()+' FROM nazk_v33_proofs p WHERE p.check_id=?',(check_id,))} if has_proofs else set()
    row=con.execute("SELECT c.person_tax_id FROM supplier_nazk_checks c JOIN supplier_nazk_check_documents d ON d.check_id=c.id WHERE c.id=? AND d.document_type IN ('qualification_certificate','documentary_refutation') LIMIT 1",(check_id,)).fetchone()
    if row:keys.add(tax(row[0]))
    return keys


def coverage(con, code, current, records, *, override=None):
    if not current:
        return {str(r['source_id']): [] for r in records}
    ident = trusted_person_tax(con, current)
    effective_tax = proof_tax_sql()
    scopes = [("supplier_code=? AND manager_id=? AND "+effective_tax+"='' AND person_name=?",
               [code, current['id'], name(current['manager_name'])])]
    if ident:
        scopes.append(('person_name=? AND '+effective_tax+'=?', [name(current['manager_name']), ident]))
    proofs = []
    import nazk_evidence
    effective = {}
    def allowed(proof):
        cid=proof['check_id']
        if cid not in effective:effective[cid]=nazk_evidence.effective_proof_ids(con,cid)
        return proof['id'] in effective[cid] and proof['id'] not in (override or {}).get('skip_ids',set())
    sources = [str(r['source_id']) for r in records]
    for predicate, args in scopes:
        # One latest verified certificate dominates earlier certificates for the
        # same established identity; per-record exceptions remain individually scoped.
        candidates=[dict(r) for r in con.execute('SELECT p.*,'+effective_tax+' AS effective_tax FROM nazk_v33_proofs p WHERE '+predicate+
            " AND kind='certificate'", args)]
        candidates=[p for p in candidates if allowed(p)]
        if candidates:proofs.append(max(candidates,key=lambda p:(p['certificate_date'],p['id'])))
        for offset in range(0, len(sources), 500):
            part = sources[offset:offset+500]
            proofs.extend(p for r in con.execute('SELECT p.*,'+effective_tax+' AS effective_tax FROM nazk_v33_proofs p WHERE '+predicate+
                " AND kind IN ('person_mismatch','missing_date_certificate') AND source_id IN ("+
                ','.join('?' for _ in part)+')', [*args, *part]) for p in [dict(r)] if allowed(p))
    # Explicit documentary types only. Legacy free text/refuted alone is not proof.
    # Cross-supplier reuse requires the current person's independently verified tax.
    rows = con.execute('''SELECT c.*,d.id document_id,d.document_date,d.url,d.created_by document_actor
      FROM supplier_nazk_checks c JOIN supplier_nazk_check_documents d ON d.check_id=c.id
      WHERE c.manager_name<>'' AND (c.supplier_code=? OR
        (?<>'' AND c.person_tax_id=? AND NORMALIZE_NAME(c.manager_name)=?))
        AND d.document_type IN ('qualification_certificate','documentary_refutation')
        AND c.workflow_status='completed' AND c.result='refuted' ''',
        (code, ident, ident, name(current['manager_name'])))
    for raw in rows:
        row = dict(raw)
        graph=nazk_evidence.canonical_graph(con,row['id'])
        document_key='d:'+str(row['document_id'])
        if graph['heads'].get(document_key,document_key)!=document_key or (
                override and override.get('check_id')==row['id'] and override.get('root_key')==document_key):
            continue
        if (not corrected_identity(con,row['manager_id'],tax(row.get('person_tax_id')))
                and same_person(row, current, con) and row['document_actor'] and row['url'] and day(row['document_date'])):
            proofs.append({'id': 'qualification:' + str(row['id']), 'kind': 'certificate',
                           'certificate_date': row['document_date'], 'source_id': '', 'fingerprint': ''})
    # A corrected identifier cannot keep lending unreviewed proofs under its old
    # key. Only explicitly confirmed proof bindings move; history rows stay intact.
    proofs=[p for p in proofs if not corrected_identity(con,p.get('manager_id'),p.get('effective_tax',p.get('tax_id','')))]
    if override:
        same_verified=(ident and ident==override.get('tax_id')and name(current['manager_name'])==override.get('person_name'))
        same_local=(code==override.get('supplier_code')and current['id']==override.get('manager_id'))
        if same_verified or same_local:proofs.extend(override.get('proofs',[]))
    result = {}
    for record in records:
        source = str(record['source_id'])
        decision = day(record.get('sentence_date'))
        covered = []
        for proof in proofs:
            if proof_covers(proof, record):
                covered.append(proof['id'])
        result[source] = covered
    return result


def proof_covers(proof, record):
    """One shared rule for persisted coverage and the read-only form preview."""
    decision = basis_date(record)
    if proof['kind'] == 'certificate':
        return bool(decision and decision < day(proof.get('certificate_date')))
    return (proof['kind'] in ('person_mismatch', 'missing_date_certificate')
            and str(proof['source_id']) == str(record['source_id'])
            and proof['fingerprint'] == fingerprint(record))


def historical_coverage(con, covered, current_check, task_created_at):
    def earlier(value):
        if not value or not task_created_at:
            return False
        try:
            left,right=datetime.fromisoformat(value),datetime.fromisoformat(task_created_at)
            # A date-only historical value establishes order only on another day.
            if len(value)==10 or left.tzinfo is None or right.tzinfo is None:
                return left.date()<right.date()
            return left<right
        except (TypeError,ValueError):
            return False
    references = {}
    for source, ids in covered.items():
        previous = []
        for proof_id in ids:
            if str(proof_id).startswith('qualification:'):
                cid = int(str(proof_id).split(':')[1])
                verified_at = None
            else:
                row = con.execute('SELECT check_id,created_at FROM nazk_v33_proofs WHERE id=?', (proof_id,)).fetchone()
                cid = row[0] if row else None
                verified_at = row[1] if row else None
            prior = con.execute('SELECT completed_at FROM supplier_nazk_checks WHERE id=?',(cid,)).fetchone() if cid else None
            if cid is not None and cid != current_check and (earlier(verified_at) or prior and earlier(prior[0])):
                previous.append({'check_id': cid, 'proof_id': proof_id})
        if not previous:
            return None
        references[source] = previous
    return {'records': references} if references else None


def historical_records(con, check):
    # Linked durable history, including absent IDs; never rewrite a closed snapshot.
    import nazk_registry_evidence
    return nazk_registry_evidence.registry_records(con, check['id'])


def historical_context(con, task_id):
    raw = con.execute("SELECT t.*,c.id check_id,c.manager_id,c.manager_name,c.person_tax_id,c.workflow_status,c.result FROM operational_tasks t JOIN supplier_nazk_checks c ON c.id=CAST(json_extract(t.source_context,'$.nazk_check_id') AS INTEGER) WHERE t.id=? AND t.task_type='nazk_check'", (task_id,)).fetchone()
    if not raw or raw['status'] != 'completed' or raw['workflow_status'] != 'completed' or raw['result'] != 'refuted':
        raise ValueError('Уточнення призначене для завершеної спростованої перевірки НАЗК')
    check = dict(raw);check['id'] = check['check_id']
    import nazk_evidence
    canonical=nazk_evidence.canonical_documents(con,check['id'])
    evidence=[r for r in canonical if r['canonical_kind']=='evidence']
    documents=[r for r in canonical if r['canonical_kind']=='document']
    records = historical_records(con, check)
    latest=con.execute("SELECT details_json FROM supplier_nazk_check_events WHERE check_id=? AND event_type='historical_evidence_clarified' ORDER BY id DESC LIMIT 1",(check['id'],)).fetchone()
    details=json.loads(latest[0]) if latest else {}
    protected=details.get('_protected',{})
    # Current form defaults only. Full reasons/authorship/history stay audit-only.
    clarification={key:details.get(key) for key in ('original_evidence_id','original_document_id')}
    clarification.update({key:protected.get(key,'') for key in ('document_number','document_url','proof_kind','certificate_date')})
    clarification['suggested_tax_id']=protected.get('tax_id','')
    stored_manager=con.execute('SELECT manager_tax_id FROM supplier_managers WHERE id=?',(check['manager_id'],)).fetchone()
    return {'task_id': task_id, 'version': raw['version'], 'check_id': check['id'],
            'manager_id': check['manager_id'], 'manager_name': check['manager_name'],
            'manager_tax_snapshot': (stored_manager[0] or '') if stored_manager else '',
            'record_scope': 'historical_check',
            'historical_tax_id': check['person_tax_id'] or '', 'last_clarification':clarification,
            'evidence': evidence, 'documents': documents,
            'records': [{**r, 'fact_fingerprint': fingerprint(r)} for r in records]}


@nazk_evidence.correlated
def clarify_historical_evidence(con, task_id, payload, actor, *, reconcile_related=False):
    """Protected append-only supplement. Caller enforces admin correction permission."""
    if not isinstance(payload,dict):
        raise ValueError('Потрібен об’єкт параметрів уточнення')
    if not con.in_transaction:
        con.execute('BEGIN IMMEDIATE')
    context = historical_context(con, task_id)
    if (not {'expected_version','expected_manager_id','expected_tax_id'}.issubset(payload)
            or type(payload.get('expected_version')) is not int or payload.get('expected_version') != context['version']
            or payload.get('expected_manager_id') != context['manager_id']
            or payload.get('expected_tax_id') != context['historical_tax_id']):
        raise ValueError('Дані змінилися. Оновіть картку перед уточненням.')
    ident = tax(payload.get('historical_tax_id'))
    reason = str(payload.get('reason') or '').strip()
    if not ident or len(set(ident)) == 1:
        raise ValueError('Зазначте коректний історичний РНОКПП')
    if payload.get('same_person_confirmed') is not True:
        raise ValueError('Підтвердьте ту саму історично перевірену особу')
    if payload.get('identity_verified') is not True:
        raise ValueError('Підтвердьте РНОКПП, належність документа та його реквізити')
    if not reason or len(reason) > 2000:
        raise ValueError('Зазначте підставу уточнення (до 2000 символів)')
    if context['historical_tax_id'] and context['historical_tax_id']!=ident:
        raise ValueError('РНОКПП уже встановлено. Для його заміни виконайте захищену адміністративну корекцію')
    if any(key and key!=ident for key in proof_identity_keys(con,context['check_id'])):
        raise ValueError('Для зміни особи раніше підтверджених доказів спочатку виконайте захищену адміністративну корекцію РНОКПП')
    evidence_id = payload.get('original_evidence_id')
    document_id = payload.get('original_document_id')
    original = (con.execute('SELECT *FROM supplier_nazk_check_evidence WHERE check_id=?AND id=?',
        (context['check_id'],evidence_id)).fetchone() if type(evidence_id)is int else None)
    document = (con.execute('SELECT *FROM supplier_nazk_check_documents WHERE check_id=?AND id=?',
        (context['check_id'],document_id)).fetchone() if type(document_id)is int else None)
    if bool(original) == bool(document):
        raise ValueError('Оберіть один первинний доказ цієї перевірки')
    url = str(payload.get('reference_url') or '').strip()
    number = str(payload.get('document_number') or '').strip()
    kind = payload.get('proof_kind')
    certificate = day(payload.get('certificate_date'))
    if not re.fullmatch(r'https?://[^\s]+', url) or not number or len(number) > 500:
        raise ValueError('Зазначте фактичні номер та посилання на документ')
    if kind not in ('certificate', 'person_mismatch') or (kind == 'certificate' and not certificate):
        raise ValueError('Підтвердьте вид та фактичну дату довідки')
    selected = payload.get('record_ids') or []
    if not isinstance(selected, list) or any(not isinstance(v, str) for v in selected):
        raise ValueError('Некоректний перелік записів')
    records = {str(r['source_id']): r for r in context['records']}
    if not set(selected).issubset(records):
        raise ValueError('Запис не належить історичній перевірці')
    individual = kind == 'person_mismatch' or payload.get('approve_missing_date') is True
    expected=payload.get('record_fingerprints') or {}
    if not isinstance(expected,dict):
        raise ValueError('Некоректні контрольні відбитки записів')
    if individual:
        if not selected:
            raise ValueError('Оберіть конкретні записи для погодження')
        require_record_fingerprints(records, selected, expected)
    if kind == 'certificate' and payload.get('approve_missing_date') is True and any(basis_date(records[i]) for i in selected):
        raise ValueError('Окреме погодження стосується лише записів без достовірної дати')
    import operational_tasks as ops
    identification={**payload}
    if not identification.get('identity_source_kind'):
        identification.update(identity_source_kind='existing',**({'identity_evidence_id':evidence_id}if original else {'identity_document_id':document_id}))
    document_ref=ops.identity_document_reference(con,context['check_id'],identification)
    identity_action='unchanged'
    if not context['historical_tax_id']:
        if payload.get('expected_manager_tax_id')!=context['manager_tax_snapshot']:
            raise ValueError('Дані керівника змінилися. Оновіть картку перед внесенням РНОКПП')
        if context['manager_tax_snapshot'] and context['manager_tax_snapshot']!=ident:
            raise ValueError('РНОКПП керівника вже встановлено. Потрібна захищена адміністративна корекція')
        ops._v329_set_task_manager_tax_id(con,task_id,ident,actor,administrative=True,payload={
            **identification,'identity_document_url':document_ref['url'],'proof_identity_confirmed':True,
            'reason':reason,'source':'Первинне документальне внесення історичного РНОКПП',
            'expected_version':context['version'],'expected_manager_id':context['manager_id'],
            'expected_tax_id':context['manager_tax_snapshot'],'expected_manager_tax_id':context['manager_tax_snapshot']})
        identity_action='filled'
    import nazk_evidence
    new_evidence = nazk_evidence.add_evidence(con, context['check_id'], {
        'source': 'other', 'response_date': certificate, 'incoming_number': number,
        'reference_url': url, 'document_reference': str(payload.get('document_reference') or 'Уточнений історичний доказ'),
        'information_result': 'refutes', 'summary': 'Уточнено історичний доказ; підстава у захищеній історії', 'comment': ''}, actor, post_close=True, source_task_id=task_id)
    entries = [('', '', kind)] if kind == 'certificate' else [(i, fingerprint(records[i]), kind) for i in sorted(set(selected))]
    if kind == 'certificate' and payload.get('approve_missing_date') is True:
        entries += [(i, fingerprint(records[i]), 'missing_date_certificate') for i in sorted(set(selected))]
    proof_ids = []
    for source, digest, proof_kind in entries:
        con.execute('''INSERT OR IGNORE INTO nazk_v33_proofs(check_id,supplier_code,manager_id,person_name,tax_id,
          kind,certificate_date,source_id,fingerprint,document_url,evidence_id,actor,created_at,comment)
          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
          (context['check_id'], con.execute('SELECT supplier_code FROM supplier_nazk_checks WHERE id=?', (context['check_id'],)).fetchone()[0],
           context['manager_id'], name(context['manager_name']), ident, proof_kind, certificate, source, digest, url,
           new_evidence, actor, now(), reason))
        proof_ids.append(con.execute('SELECT id FROM nazk_v33_proofs WHERE check_id=? AND kind=? AND source_id=? AND fingerprint=? AND document_url=? AND certificate_date=?',
            (context['check_id'], proof_kind, source, digest, url, certificate)).fetchone()[0])
    details = {'original_evidence_id': evidence_id if original else None, 'original_document_id': document_id if document else None,
               'evidence_id': new_evidence, 'proof_ids': proof_ids,
               '_protected': {'tax_id': ident, 'reason': reason, 'document_number': number, 'document_url': url,
                              'proof_kind':kind,'certificate_date':certificate,'identification_document':document_ref,
                              'same_person_confirmed':True,'identity_verified':True}}
    event(con, context['check_id'], 'historical_evidence_clarified', actor, details)
    if any(con.execute('SELECT tax_id FROM nazk_v33_proofs WHERE id=?', (i,)).fetchone()[0] != ident for i in proof_ids):
        event(con, context['check_id'], 'proof_identity_confirmed', actor,
              {'proof_ids': proof_ids, '_protected': {'new_tax_id': ident, 'reason': reason, 'identity_document_url': url}})
    ops._event(con, task_id, 'historical_evidence_clarified', actor, metadata=details)
    con.execute('UPDATE operational_tasks SET version=version+1,updated_at=? WHERE id=?', (now(), task_id))
    historical_manager=dict(con.execute('SELECT * FROM supplier_managers WHERE id=?',(context['manager_id'],)).fetchone())
    historical_covered=coverage(con,historical_manager['supplier_code'],historical_manager,list(records.values()))
    historical_full=bool(records)and all(historical_covered.values())
    record_identity_review(con,task_id,historical_full,records,actor,proof_ids)
    reconciliation=reconcile_historical_task(con,context['check_id'],actor)if reconcile_related else {'status':'not_authorized','cancelled':[],'remaining':[]}
    result=ops.detail(con,task_id)
    result['save_result']={'identity':identity_action,'proof_ids':proof_ids,'historical_scope':'historical_check',
        'covered':sum(bool(x)for x in historical_covered.values()),'total':len(records),
        'historical_review_complete':historical_full,'reconciliation':reconciliation}
    return result


def record_identity_review(con,task_id,complete,records,actor,proof_ids):
    """A reviewed conclusion is bound to identity event revision and exact fact set."""
    import operational_tasks as ops
    context=json.loads(con.execute('SELECT source_context FROM operational_tasks WHERE id=?',(task_id,)).fetchone()[0])
    revision=con.execute("SELECT COALESCE(MAX(id),0)FROM operational_task_events WHERE task_id=? AND event_type IN ('manager_identity_admin_corrected','manager_identity_corrected')",(task_id,)).fetchone()[0]
    review={'identity_event_id':revision,'records_fingerprint':hashlib.sha256(packed({str(k):fingerprint(r)for k,r in records.items()}).encode()).hexdigest(),'complete':complete,'proof_ids':proof_ids}
    # Partial proof never clears a review requirement or manufactures a result.
    if complete and context.get('identity_review_required'):
        context['identity_review_required']=False
        context['identity_review']=review
        con.execute('UPDATE operational_tasks SET source_context=?,version=version+1,updated_at=? WHERE id=?',(packed(context),now(),task_id))
        ops._event(con,task_id,'identity_review_documented',actor,metadata=review)


def document_bound_historical_identity(con, check, root_key, graph):
    """Reuse an effective, already documented binding; never infer old identity."""
    missing = {'confirmed': False, 'value': '', 'source': 'historical_identity_not_established'}
    person = graph.get('manager') or {}
    ident = trusted_person_tax(con, person)
    if (not ident or not same_person(check, person, con)
            or name(person.get('manager_name')) != name(check.get('manager_name'))):
        return missing
    ids = [i for i in graph.get('active_by_root', {}).get(root_key, set()) if type(i) is int]
    if not ids:
        return missing
    rows = con.execute('SELECT p.*, '+proof_tax_sql()+' AS effective_tax FROM nazk_v33_proofs p WHERE p.check_id=? AND p.id IN ('+
        ','.join('?' for _ in ids)+')', [check['id'], *ids])
    values = set()
    accepted = []
    for raw in rows:
        proof = dict(raw)
        value = tax(proof.get('effective_tax'))
        if (proof.get('manager_id') != check['manager_id']
                or name(proof.get('person_name')) != name(check.get('manager_name'))
                or not proof.get('actor') or not re.fullmatch(r'https?://[^\s]+', proof.get('document_url') or '')
                or not value or len(set(value)) == 1):
            return missing
        values.add(value)
        accepted.append(proof['id'])
    if values != {ident} or not accepted:
        return missing
    return {'confirmed': True, 'value': ident, 'source': 'effective_document_proof',
            'canonical_root_key': root_key, 'proof_ids': sorted(accepted)}


def external_documentary_coverage(con, covered, target_check_id):
    """Effective exact coverage from other checks; never self-close a primary."""
    references = {}
    for source, proof_ids in covered.items():
        refs = []
        for proof_id in proof_ids:
            if str(proof_id).startswith('qualification:'):
                check_id = int(str(proof_id).split(':', 1)[1])
            else:
                row = con.execute('SELECT check_id FROM nazk_v33_proofs WHERE id=?', (proof_id,)).fetchone()
                check_id = row[0] if row else None
            if check_id is not None and check_id != target_check_id:
                refs.append({'check_id': check_id, 'proof_id': proof_id})
        if not refs:
            return None
        references[source] = refs
    return {'records': references, 'basis': 'verified_person_documentary_coverage'} if references else None


def reconcile_historical_task(con, origin_check_id, actor):
    """Address verified-person repeats across suppliers; never close the origin primary."""
    import operational_tasks as ops
    origin = dict(con.execute('SELECT * FROM supplier_nazk_checks WHERE id=?', (origin_check_id,)).fetchone())
    historical = con.execute('SELECT * FROM supplier_managers WHERE id=?', (origin['manager_id'],)).fetchone()
    identity = dict(historical) if historical else None
    result = {'status': 'no_active_repeats', 'cancelled': [], 'remaining': [], 'identity_excluded': [],
              'candidate_count': 0, 'scan_complete': True, 'supplier_codes': []}
    if not identity or not trusted_person_tax(con, identity) or not same_person(origin, identity, con):
        return {**result, 'status': 'identity_not_established', 'scan_complete': False}
    codes = person_supplier_codes(con, identity['manager_name'], trusted_person_tax(con, identity))
    excluded = con.execute("""SELECT t.id task_id,m.*,c.manager_id check_manager_id,
      c.manager_name check_manager_name,c.person_tax_id check_tax FROM operational_tasks t
      JOIN supplier_managers m ON m.supplier_code=t.supplier_code AND m.is_current=1
      JOIN supplier_nazk_checks c ON c.id=CAST(json_extract(t.source_context,'$.nazk_check_id')AS INTEGER)
      WHERE t.task_type='nazk_check'AND t.status NOT IN('completed','cancelled')
      AND NORMALIZE_NAME(m.manager_name)=?""", (name(identity['manager_name']),))
    for raw in excluded:
        row=dict(raw)
        if row['supplier_code'] in codes or trusted_person_tax(con,row):continue
        if same_person({'manager_id':row['check_manager_id'],'manager_name':row['check_manager_name'],
                        'person_tax_id':row['check_tax']},row,con):
            result['identity_excluded'].append({'task_id':row['task_id'],'supplier_code':row['supplier_code'],
                                                'reason':'identity_not_established'})
    if not codes:
        return result
    tasks = list(con.execute("SELECT * FROM operational_tasks WHERE task_type='nazk_check' AND status NOT IN ('completed','cancelled') AND supplier_code IN ("+
        ','.join('?' for _ in codes)+') ORDER BY created_at,id',codes))
    active = active_map(con,codes)
    for raw in tasks:
        task=dict(raw);context=json.loads(task['source_context']);cid=context.get('nazk_check_id')
        if cid==origin_check_id:
            continue
        current=manager(con,task['supplier_code'])
        row=con.execute('SELECT * FROM supplier_nazk_checks WHERE id=?',(cid,)).fetchone()
        if not row or not current or not same_person(dict(row),current,con):
            continue
        result['candidate_count']+=1
        if task['supplier_code']not in result['supplier_codes']:result['supplier_codes'].append(task['supplier_code'])
        records={str(r['source_id']):r for r in matches(con,current['manager_name'])}
        if not active.get(task['supplier_code']) or not records:
            result['remaining'].append({'task_id':task['id'],'supplier_code':task['supplier_code'],
                'reason':'no_active_qualifications'if not active.get(task['supplier_code'])else'no_confirmed_current_grounds'})
            continue
        covered=coverage(con,task['supplier_code'],current,list(records.values()))
        uncovered=[i for i,ids in covered.items()if not ids]
        prior=(historical_coverage(con,covered,cid,task['created_at'])
               or external_documentary_coverage(con,covered,cid))if not uncovered else None
        reason=('uncovered_current_records'if uncovered else'explicit_completion_required'if context.get('manual_completion_pending')else'no_external_documentary_basis'if not prior else'')
        if reason:
            result['remaining'].append({'task_id':task['id'],'supplier_code':task['supplier_code'],'reason':reason,'uncovered':uncovered})
            if context.get('nazk_uncovered_record_ids')!=uncovered:
                context['nazk_uncovered_record_ids']=uncovered
                con.execute('UPDATE operational_tasks SET source_context=?,version=version+1,updated_at=?WHERE id=?',
                    (packed(context),now(),task['id']))
            continue
        record_identity_review(con,task['id'],True,records,actor,
            [p['proof_id']for refs in prior['records'].values()for p in refs])
        task=dict(con.execute('SELECT *FROM operational_tasks WHERE id=?',(task['id'],)).fetchone())
        context=json.loads(task['source_context']);context.update(historical_coverage=prior,nazk_uncovered_record_ids=[])
        con.execute('UPDATE operational_tasks SET source_context=?,resolution_text=?WHERE id=?',
            (packed(context),'Покрито належним доказом цієї фізичної особи',task['id']))
        transition_task(con,task,'cancelled','covered_by_historical_evidence',actor)
        event(con,cid,'cycle_covered_by_historical_evidence',actor,prior)
        result['cancelled'].append(task['id'])
    result['status']=('partial'if result['cancelled']and result['remaining']else'cancelled_all'if result['cancelled']else'remaining'if result['remaining']else'no_active_repeats')
    return result


def preview_coverage(con, task_id, payload):
    """No writes; preview and saved certificate coverage share proof_covers."""
    if not isinstance(payload,dict):
        raise ValueError('Потрібен об’єкт параметрів охоплення')
    import operational_tasks as ops
    task = ops.detail(con, task_id)
    if payload.get('expected_version') != task['version']:
        raise ValueError('Картка змінилася; оновіть дані перед спростуванням')
    records = task.get('nazk_records') or []
    proof = {'kind': payload.get('proof_kind'), 'certificate_date': payload.get('certificate_date')}
    covered = [str(r['source_id']) for r in records if proof['kind'] == 'certificate' and proof_covers(proof, r)]
    selected=payload.get('record_ids') or []
    if not isinstance(selected,list) or any(not isinstance(i,str) for i in selected):
        raise ValueError('Некоректний перелік записів')
    if proof['kind']=='person_mismatch' or payload.get('approve_missing_date') is True:
        by_id={str(r['source_id']):r for r in records}
        expected=payload.get('record_fingerprints') or {}
        if any(i not in by_id for i in selected):
            raise ValueError('Запис не належить перевірці')
        require_record_fingerprints(by_id, selected, expected)
        if proof['kind']=='certificate' and any(basis_date(by_id[i]) for i in selected):
            raise ValueError('Окреме погодження стосується лише записів без достовірної дати')
        covered=sorted(set(covered)|set(selected))
    return {'covered': len(covered), 'total': len(records), 'covered_record_ids': covered,
            'missing_date_ids': [str(r['source_id']) for r in records if not basis_date(r)], 'version': task['version'],
            'record_scope':'historical_check'if task['status']=='completed'else'check_cycle'}


def correct_proof_identity(con, check_id, new_tax, actor, payload):
    """Append a document-verified identity binding; original proofs remain immutable."""
    has_proofs=con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='nazk_v33_proofs'").fetchone()
    previous = [dict(r) for r in con.execute('SELECT * FROM nazk_v33_proofs WHERE check_id=?', (check_id,))] if has_proofs else []
    details={'proof_ids': [r['id'] for r in previous], '_protected': {'new_tax_id': new_tax,
             'reason': payload['reason'], 'identity_document_url': payload['identity_document_url']}}
    event(con, check_id, 'proof_identity_confirmed', actor, details)
    import operational_tasks as ops
    for row in con.execute("SELECT id FROM operational_tasks WHERE task_type='nazk_check' AND CAST(json_extract(source_context,'$.nazk_check_id') AS INTEGER)=?",(check_id,)):
        ops._event(con,row[0],'proof_identity_confirmed',actor,metadata=details)
    check=con.execute('SELECT manager_id,manager_name FROM supplier_nazk_checks WHERE id=?',(check_id,)).fetchone()
    # Open cards bound to the exact corrected manager must become stale, without
    # turning a clerical correction into a person change or transferring proofs.
    for task in list(con.execute("SELECT t.id,t.source_context,c.id check_id,c.person_tax_id FROM operational_tasks t JOIN supplier_nazk_checks c ON c.id=CAST(json_extract(t.source_context,'$.nazk_check_id') AS INTEGER) WHERE t.task_type='nazk_check' AND t.status NOT IN ('completed','cancelled') AND c.manager_id=? AND NORMALIZE_NAME(c.manager_name)=NORMALIZE_NAME(?) AND c.person_tax_id IN (?, '')",(check['manager_id'],check['manager_name'],payload.get('expected_tax_id','')))):
        context=json.loads(task['source_context']);context['identity_review_required']=True
        con.execute('UPDATE supplier_nazk_checks SET person_tax_id=?,updated_at=?,updated_by=? WHERE id=?',(new_tax,now(),actor,task['check_id']))
        con.execute('UPDATE operational_tasks SET source_context=?,version=version+1,updated_at=? WHERE id=?',(packed(context),now(),task['id']))
        ops._event(con,task['id'],'manager_identity_admin_corrected',actor,metadata={'manager_id':check['manager_id'],'review_required':True,'origin_check_id':check_id,
            '_protected':{'old':task['person_tax_id'],'new':new_tax,'same_person_confirmed':True,'identity_document_url':payload['identity_document_url'],'reason':payload['reason'],'source':'Уточнення тієї самої особи; наявні докази потребують окремого погодження'}})


def check_records(con, check_id):
    rows = con.execute('SELECT payload_json,fingerprint FROM nazk_v33_facts WHERE check_id=? ORDER BY source_id', (check_id,)).fetchall()
    return [{**json.loads(r[0]), 'fact_fingerprint': r[1]} for r in rows]


def capture(con, check_id, records):
    status = con.execute('SELECT workflow_status FROM supplier_nazk_checks WHERE id=?', (check_id,)).fetchone()[0]
    if status in ('completed', 'legacy_archived', 'not_current') and check_records(con, check_id):
        return
    for record in records:
        con.execute('''INSERT INTO nazk_v33_facts VALUES(?,?,?,?) ON CONFLICT(check_id,source_id)
          DO UPDATE SET payload_json=excluded.payload_json,fingerprint=excluded.fingerprint''',
          (check_id, str(record['source_id']), packed(record), fingerprint(record)))


def event(con, check_id, kind, actor, details):
    nazk_evidence.event(con,check_id,kind,actor,details)


def add_proof(con, check_id, payload, actor, evidence_id=None, *, qualification=False, identity_tax_override=None):
    row = con.execute('SELECT * FROM supplier_nazk_checks WHERE id=?', (check_id,)).fetchone()
    if not row:
        raise ValueError('Перевірку НАЗК не знайдено')
    check = dict(row)
    records = check_records(con, check_id)
    if not records:
        records = matches(con, check['manager_name'])
        capture(con, check_id, records)
    kind = 'certificate' if qualification else str(payload.get('proof_kind') or '')
    if kind not in ('certificate', 'person_mismatch'):
        raise ValueError('Оберіть спосіб спростування: довідка НАЗК або документальні докази щодо конкретних записів')
    url = str(payload.get('reference_url') or payload.get('uploaded_document_url') or '').strip()
    if not re.match(r'^https?://[^\s]+$', url):
        raise ValueError('Додайте посилання на належний документ')
    certificate = day(payload.get('certificate_date') or payload.get('response_date'))
    if kind == 'certificate' and not certificate:
        raise ValueError('Зазначте коректну дату довідки НАЗК')
    selected = payload.get('record_ids') or []
    if not isinstance(selected, list) or any(not isinstance(v, str) for v in selected):
        raise ValueError('Некоректний перелік записів НАЗК')
    selected = set(selected)
    by_id = {str(r['source_id']): r for r in records}
    if not selected.issubset(by_id):
        raise ValueError('Запис не належить поточному циклу; оновіть картку')
    comment = str(payload.get('comment') or '').strip()
    if kind == 'person_mismatch' and (not selected or not comment):
        raise ValueError('Оберіть конкретні записи та обґрунтуйте встановлені УО обставини')
    if kind == 'person_mismatch' or payload.get('approve_missing_date') is True:
        expected = payload.get('record_fingerprints') or {}
        require_record_fingerprints(by_id, selected, expected)
    values = [('', '', kind)] if kind == 'certificate' else [
        (source, fingerprint(by_id[source]), kind) for source in sorted(selected)]
    if kind == 'certificate' and payload.get('approve_missing_date') is True:
        if not selected or any(basis_date(by_id[source]) for source in selected):
            raise ValueError('Окреме погодження стосується лише вибраних записів без достовірної дати')
        values += [(source, fingerprint(by_id[source]), 'missing_date_certificate') for source in sorted(selected)]
    proof_ids=[]
    for source, digest, proof_kind in values:
        current = manager(con, check['supplier_code'])
        identity_tax = tax(check.get('person_tax_id')) if qualification else trusted_person_tax(con,current) if current and current['id'] == check['manager_id'] else ''
        if identity_tax_override is not None:
            historical=con.execute('SELECT *FROM supplier_managers WHERE id=?',(check['manager_id'],)).fetchone()
            if not historical or trusted_person_tax(con,dict(historical))!=identity_tax_override or not same_person(check,dict(historical),con):
                raise ValueError('Історичну ідентичність доказу не підтверджено')
            identity_tax=identity_tax_override
        con.execute('''INSERT OR IGNORE INTO nazk_v33_proofs(check_id,supplier_code,manager_id,person_name,tax_id,
          kind,certificate_date,source_id,fingerprint,document_url,evidence_id,actor,created_at,comment)
          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
          (check_id, check['supplier_code'], check['manager_id'], name(check['manager_name']),
           identity_tax, proof_kind, certificate, source, digest, url, evidence_id, actor, now(), comment))
        proof_ids.append(con.execute('SELECT id FROM nazk_v33_proofs WHERE check_id=?AND kind=?AND source_id=?AND fingerprint=?AND document_url=?AND certificate_date=?',
            (check_id,proof_kind,source,digest,url,certificate)).fetchone()[0])
    event(con, check_id, 'documentary_coverage_recorded', actor,
          {'kind': kind, 'records': sorted(selected), 'missing_date_approval': payload.get('approve_missing_date') is True,
           'evidence_id': evidence_id, 'certificate_date': certificate})
    return proof_ids


def state(con, code):
    active = active_map(con, [code]).get(code, [])
    current = manager(con, code)
    if not active:
        return {'state': 'inactive', 'action': None, 'active_count': 0}
    if not current or not name(current['manager_name']):
        return {'state': 'missing_manager', 'action': None, 'active_count': len(active)}
    records = matches(con, current['manager_name'])
    covered = coverage(con, code, current, records)
    uncovered = [r for r in records if not covered[str(r['source_id'])]]
    checks = [dict(r) for r in con.execute('''SELECT * FROM supplier_nazk_checks WHERE supplier_code=?
      AND workflow_status IN ('needs_review','request_to_supplier','request_to_nazk','waiting_response') ORDER BY id''', (code,))]
    current_checks = [c for c in checks if same_person(c, current, con)]
    selected = current_checks[0] if current_checks else None
    if selected is None and uncovered:
        confirmed = con.execute("SELECT * FROM supplier_nazk_checks WHERE supplier_code=? AND workflow_status='completed' AND result='confirmed' ORDER BY id DESC", (code,))
        for raw in confirmed:
            candidate = dict(raw)
            facts = {r['source_id']: fingerprint(r) for r in check_records(con, candidate['id'])}
            if same_person(candidate, current, con) and all(facts.get(r['source_id']) == fingerprint(r) for r in records):
                return {'state': 'confirmed', 'action': None, 'active_count': len(active),
                        'manager_id': current['id'], 'manager_name': current['manager_name'],
                        'matches': len(records), 'check_id': candidate['id'], 'confirmed_cycle': True,
                        'uncovered_records': uncovered, 'record_coverage': covered}
    return {'state': selected['workflow_status'] if selected and uncovered else 'needs_review' if uncovered else 'refuted' if records else 'no_matches',
            'action': None if selected or not uncovered else 'create_needs_review',
            'active_count': len(active), 'manager_id': current['id'], 'manager_name': current['manager_name'],
            'matches': len(records), 'check_id': selected['id'] if selected else None,
            'uncovered_records': uncovered, 'record_coverage': covered}


def transition_task(con, task, status, reason, actor):
    import operational_tasks as ops
    con.execute('''UPDATE operational_tasks SET status=?,resolution_code=?,resolved_at=?,resolved_by=?,
      updated_at=?,version=version+1 WHERE id=? AND status NOT IN ('completed','cancelled')''',
      (status, reason, now(), actor, now(), task['id']))
    ops._event(con, task['id'], reason, actor, task['status'], status, {'reason_code': reason})
    if status == 'cancelled':
        raw = con.execute('SELECT source_context FROM operational_tasks WHERE id=?', (task['id'],)).fetchone()
        cid = json.loads(raw[0]).get('nazk_check_id')
        con.execute("UPDATE supplier_nazk_checks SET workflow_status='legacy_archived',updated_at=?,updated_by=? WHERE id=? AND workflow_status IN ('needs_review','request_to_supplier','request_to_nazk','waiting_response')", (now(), actor, cid))
        if cid: event(con, cid, 'operational_cycle_cancelled', actor, {'reason': reason, 'task_id': task['id']})


def reconcile(con, code, actor='PQM NAZK reconciliation', *, materialize=True):
    import operational_tasks as ops
    current = manager(con, code)
    active = active_map(con, [code]).get(code, [])
    counts = {'created': 0, 'existing': 0, 'completed': 0, 'nazk': 0,
              'checks_created': 0, 'cancelled_old_manager': 0, 'cancelled_inactive_supplier': 0}
    tasks = [dict(r) for r in con.execute('''SELECT t.*,c.manager_id,c.manager_name,c.person_tax_id
      FROM operational_tasks t LEFT JOIN supplier_nazk_checks c
      ON c.id=CAST(json_extract(t.source_context,'$.nazk_check_id') AS INTEGER)
      WHERE t.supplier_code=? AND t.task_type='nazk_check' AND t.status NOT IN ('completed','cancelled')''', (code,))]
    live = []
    for task in tasks:
        reason = 'manager_changed' if not same_person(task, current, con) else 'no_active_qualifications' if not active else ''
        if reason:
            transition_task(con, task, 'cancelled', reason, actor)
            counts['cancelled_old_manager' if reason == 'manager_changed' else 'cancelled_inactive_supplier'] += 1
        else:
            live.append(task)
    result = state(con, code)
    if not current or not active:
        return {**result, **counts}
    if result.get('confirmed_cycle'):
        return {**result, **counts, 'existing': len(live)}
    records = matches(con, current['manager_name'])
    covered = coverage(con, code, current, records)
    uncovered = [r for r in records if not covered[str(r['source_id'])]]
    check_id = result.get('check_id')
    if not uncovered:
        for task in live:
            cid = json.loads(task['source_context'])['nazk_check_id']
            if records and trusted_person_tax(con,current):
                record_identity_review(con,task['id'],True,{str(r['source_id']):r for r in records},actor,
                    [proof for refs in covered.values()for proof in refs])
                task=dict(con.execute('SELECT * FROM operational_tasks WHERE id=?',(task['id'],)).fetchone())
            freeze = check_records(con, cid) or records
            capture(con, cid, freeze)
            previous = (historical_coverage(con, covered, cid, task['created_at']) or
                        external_documentary_coverage(con, covered, cid)) if records else None
            if json.loads(task['source_context']).get('manual_completion_pending'):
                counts['existing']+=1
                continue
            if previous:
                context = json.loads(task['source_context'])
                context['historical_coverage'] = previous
                context['nazk_uncovered_record_ids'] = []
                con.execute('UPDATE operational_tasks SET source_context=?,resolution_text=? WHERE id=?',
                    (packed(context), 'Покрито належним доказом цієї фізичної особи', task['id']))
                transition_task(con, task, 'cancelled', 'covered_by_historical_evidence', actor)
                event(con, cid, 'cycle_covered_by_historical_evidence', actor, previous)
                counts['cancelled_historical'] = counts.get('cancelled_historical', 0) + 1
                continue
            workflow = 'completed' if records else 'not_current'
            con.execute('''UPDATE supplier_nazk_checks SET workflow_status=?,result=?,completed_at=?,
              result_at=?,result_by=?,updated_at=?,updated_by=? WHERE id=? AND workflow_status<>'completed' ''',
              (workflow, 'refuted' if records else None, now(), now(), actor, now(), actor, cid))
            transition_task(con, task, 'completed' if records else 'cancelled',
                            'nazk_refuted' if records else 'nazk_record_no_longer_present', actor)
            event(con, cid, 'cycle_covered_by_documentary_results', actor, {'coverage': covered})
            counts['completed'] += 1
        return {**result, **counts}
    import supplier_manual_classification as classification
    # Preserve existing cycles; a manual test classification never cancels tasks.
    # With no live task, do not manufacture a new check or operational cycle.
    if not live and classification.excluded_from_work(con, code):
        return {**result, **counts, 'excluded_from_new_tasks': True}
    if check_id is None:
        stamp = now()
        check_id = con.execute('''INSERT INTO supplier_nazk_checks(supplier_code,manager_id,manager_name,
          workflow_status,started_at,created_at,created_by,updated_at,updated_by,person_tax_id)
          VALUES(?,?,?,'needs_review',?,?,?,?,?,?)''',
          (code, current['id'], current['manager_name'], stamp, stamp, actor, stamp, actor,
           tax(current.get('manager_tax_id')))).lastrowid
        counts['checks_created'] = 1
        event(con, check_id, 'check_created_due_current_match', actor,
              {'uncovered_records': [r['source_id'] for r in uncovered]})
    existing = {r['source_id']: r for r in check_records(con, check_id)}
    old_ids = set(existing)
    old_versions = {source: fingerprint(record) for source, record in existing.items()}
    # Open cycles retain investigated facts; new cycles start from uncovered facts only.
    existing.update({str(r['source_id']): r for r in uncovered})
    versions_changed = old_versions != {source: fingerprint(record) for source, record in existing.items()}
    capture(con, check_id, list(existing.values()))
    for record in uncovered:
        con.execute('''INSERT OR IGNORE INTO supplier_nazk_check_matches
          (check_id,nazk_source_id,match_status,created_at) VALUES(?,?,'candidate',?)''',
          (check_id, str(record['source_id']), now()))
    if set(existing) != old_ids:
        event(con, check_id, 'cycle_records_updated', actor, {'records': sorted(existing), 'coverage': covered})
    if materialize:
        prior = next((t for t in live if json.loads(t['source_context']).get('nazk_check_id') == check_id), None)
        if prior is None and live:
            prior = live[0]
            ops._event(con, prior['id'], 'nazk_cycle_extended', actor,
                       metadata={'previous_check_id': json.loads(prior['source_context']).get('nazk_check_id'), 'check_id': check_id})
            if prior['status'] == 'ready_for_document':
                con.execute("UPDATE operational_tasks SET status='in_progress',resolution_code='',updated_at=?,version=version+1 WHERE id=?", (now(), prior['id']))
        source = {'source_type': 'nazk_registry', 'supplier_code': code, 'person_name': current['manager_name'],
                  'nazk_check_id': check_id, 'nazk_record_ids': sorted(existing),
                  'nazk_uncovered_record_ids': sorted(str(r['source_id']) for r in uncovered),
                  'active_application_ids': [a['id'] for a in active], 'active_application_count': len(active),
                  'trigger_reason': 'person_match_requires_verification'}
        if prior:
            context = json.loads(prior['source_context'])
            context.update(source)
            if versions_changed or packed(context) != packed(json.loads(prior['source_context'])):
                con.execute('UPDATE operational_tasks SET source_context=?,updated_at=?,version=version+1 WHERE id=?',
                            (packed(context), now(), prior['id']))
                ops._event(con, prior['id'], 'nazk_cycle_records_updated', actor, metadata={'records': sorted(existing)})
            counts['existing'] = 1
        else:
            document = {'document_type': 'supplier_exclusion', 'legal_basis': 'пп. 3 п. 40',
                        'supplier': {'code': code, 'name': ''}, 'officer': {}, 'protocol': {},
                        'nazk': {'person_name': current['manager_name'], 'check_id': check_id}}
            profile = con.execute('SELECT full_name,short_name FROM supplier_edr_profiles WHERE supplier_code=?', (code,)).fetchone()
            supplier_name = (profile[0] or profile[1]) if profile else code
            _, created = ops._create(con, f'nazk_check:{code}:cycle:{check_id}', 'nazk_check', code,
                                     'high', source, document, 'in_progress', supplier_name=supplier_name or code)
            counts['created' if created else 'existing'] += 1
        counts['nazk'] = 1
    return {**result, **counts, 'check_id': check_id, 'created_check': bool(counts['checks_created'])}


def reconcile_many(con, codes=None, actor='PQM NAZK reconciliation', *, materialize=True):
    if codes is None:
        codes = set(active_map(con))
        codes.update(r[0] for r in con.execute("SELECT DISTINCT supplier_code FROM operational_tasks WHERE task_type='nazk_check' AND status NOT IN ('completed','cancelled')"))
    items = [reconcile(con, str(code), actor, materialize=materialize) for code in sorted(set(codes))]
    return {'items': items, **{key: sum(item.get(key, 0) for item in items) for key in
        ('created', 'existing', 'completed', 'nazk', 'checks_created', 'cancelled_old_manager', 'cancelled_inactive_supplier', 'cancelled_historical')}}


def require_refuted(con, check_id):
    check = dict(con.execute('SELECT * FROM supplier_nazk_checks WHERE id=?', (check_id,)).fetchone())
    current = manager(con, check['supplier_code'])
    if not same_person(check, current, con):
        raise ValueError('Особа задачі більше не є актуальною')
    # Include facts arriving after the card was opened, not just stale check-links.
    records = {r['source_id']: r for r in check_records(con, check_id)}
    records.update({r['source_id']: r for r in matches(con, current['manager_name'])})
    covered = coverage(con, check['supplier_code'], current, list(records.values()))
    uncovered = [source for source, proof in covered.items() if not proof]
    if uncovered:
        raise ValueError('Не всі записи належно спростовані: ' + ', '.join(uncovered))
    capture(con, check_id, list(records.values()))
    return covered


def information_fields(payload, records, old=None, *, preserve_received_date=False):
    """One material validation contract for create, edit, preview and stored versions."""
    if not isinstance(payload,dict):raise ValueError('Потрібен об’єкт параметрів інформації')
    source=payload.get('information_source');result=payload.get('information_result')
    if source not in ('certificate','nazk_reply','court_review','other'):raise ValueError('Оберіть джерело інформації')
    if payload.get('source')not in ('supplier','nazk','other'):raise ValueError('Зазначте, ким надано документ')
    if result not in ('neutral','refutes','confirms','insufficient'):raise ValueError('Оберіть результат опрацювання')
    selected=payload.get('record_ids')or[]
    if not isinstance(selected,list)or any(not isinstance(i,str)for i in selected):raise ValueError('Некоректний перелік записів НАЗК')
    if not set(selected).issubset(records):raise ValueError('Запис не належить перевірці')
    values={k:str(payload.get(k)or'').strip()for k in ('source','response_date','incoming_number','reference_url','document_reference','summary','comment')}
    if values['reference_url']and not re.fullmatch(r'https?://[^\s]+',values['reference_url']):raise ValueError('Зазначте коректне HTTP(S) посилання на документ')
    if old and source=='certificate'and preserve_received_date:values['response_date']=old.get('evidence_date')or''
    information={'information_source':source,'information_result':result,'certificate_date':str(payload.get('certificate_date')or''),
        'record_ids':sorted(set(selected)),'court_case_number':str(payload.get('court_case_number')or''),
        'proof_kind':'certificate'if source=='certificate'else'person_mismatch'}
    supporting=payload.get('supporting_documents',[])
    if not isinstance(supporting,list)or len(supporting)>100:raise ValueError('Некоректний перелік документів висновку')
    documents=[{'kind':{'certificate':'certificate','nazk_reply':'nazk_reply','court_review':'court_decision','other':'other'}[source],
        'date':information['certificate_date']if source=='certificate'else values['response_date'],
        'number':values['incoming_number'],'url':values['reference_url']}]
    for document in supporting:
        if not isinstance(document,dict)or set(document)!={'kind','date','number','url'}or any(not isinstance(v,str)for v in document.values()):raise ValueError('Зазначте вид, дату, номер та URL додаткового документа')
        doc={k:v.strip()for k,v in document.items()}
        if(doc['kind']not in ('certificate','nazk_reply','court_decision','mvs_extract','other')or not re.fullmatch(r'https?://[^\s]+',doc['url'])or len(doc['url'])>4000 or len(doc['number'])>500 or(doc['date']and not day(doc['date']))):raise ValueError('Перевірте реквізити додаткового документа')
        if doc not in documents:documents.append(doc)
    information['documents']=documents
    data={**payload,**values,'proof_kind':information['proof_kind'],'evidence_type':source}
    specs=[]
    if result=='refutes':
        if payload.get('document_verified')is not True or payload.get('identity_verified')is not True:raise ValueError('Свідомо підтвердьте особу, належність документа та результат опрацювання')
        if source=='certificate'and(not day(information['certificate_date'])or not values['incoming_number']):raise ValueError('Зазначте фактичну дату видачі та номер довідки НАЗК')
        if not values['reference_url']:raise ValueError('Додайте посилання на належний документ')
        if source!='certificate'and(not selected or not values['comment']):raise ValueError('Оберіть конкретні записи та зазначте обґрунтування')
        individual=source!='certificate'or payload.get('approve_missing_date')is True
        expected=payload.get('record_fingerprints')or{}
        if not isinstance(expected,dict):raise ValueError('Некоректні контрольні відбитки записів')
        if individual:require_record_fingerprints(records, selected, expected)
        specs=[{'kind':'certificate','certificate_date':information['certificate_date'],'source_id':'','fingerprint':''}]if source=='certificate'else[
            {'kind':'person_mismatch','certificate_date':'','source_id':i,'fingerprint':fingerprint(records[i])}for i in sorted(set(selected))]
        if source=='certificate'and payload.get('approve_missing_date')is True:
            if not selected or any(basis_date(records[i])for i in selected):raise ValueError('Окреме погодження стосується лише вибраних записів без достовірної дати')
            specs.extend({'kind':'missing_date_certificate','certificate_date':information['certificate_date'],'source_id':i,'fingerprint':fingerprint(records[i])}for i in sorted(set(selected)))
    return values,information,data,specs


@nazk_evidence.correlated
def record_information(con, task_id, payload, actor, evidence_id=None):
    if not isinstance(payload,dict):raise ValueError('Потрібен об’єкт реквізитів документа')
    import operational_tasks as ops
    if not con.in_transaction:con.execute('BEGIN IMMEDIATE')
    task=ops.detail(con,task_id)
    if task['task_type']!='nazk_check'or task['status']in ops.TERMINAL:raise ValueError('Завершений цикл доступний лише для перегляду та захищеного уточнення')
    if payload.get('expected_version')!=task['version']:raise ValueError('Картка змінилася; оновіть дані перед збереженням')
    cid=task['nazk_check_id'];current=manager(con,task['supplier_code']);check=dict(con.execute('SELECT *FROM supplier_nazk_checks WHERE id=?',(cid,)).fetchone())
    if(not same_person(check,current,con)or not task.get('task_person_is_current')or payload.get('expected_manager_id')!=current['id']or payload.get('expected_tax_id')!=(check.get('person_tax_id')or'')or payload.get('expected_manager_tax_id')!=(current.get('manager_tax_id')or'')):raise ValueError('Дані особи змінилися; перегляньте картку повторно')
    records={str(r['source_id']):r for r in matches(con,current['manager_name'])};old=None
    if evidence_id is not None:
        row=con.execute('SELECT *FROM supplier_nazk_check_evidence WHERE check_id=?AND id=?',(cid,evidence_id)).fetchone()
        if not row:raise KeyError(evidence_id)
        old=dict(row)
    values,information,data,specs=information_fields(payload,records,old,preserve_received_date=True)
    previous=con.execute("SELECT details_json FROM supplier_nazk_check_events WHERE check_id=?AND event_type='information_processed_v332'AND json_extract(details_json,'$.evidence_id')=?ORDER BY id DESC LIMIT 1",(cid,evidence_id)).fetchone()if old else None
    mapping={'source':'source','response_date':'evidence_date','incoming_number':'document_number','reference_url':'evidence_url','document_reference':'uploaded_document_name','summary':'short_summary','comment':'comment','information_result':'information_result'}
    if old and previous and json.loads(previous[0]).get('information')==information and all(str(old.get(v)or'')==str(data.get(k)or'')for k,v in mapping.items()):return task
    if old:before,after=nazk_evidence.update_evidence(con,cid,evidence_id,data,actor)
    else:evidence_id=nazk_evidence.add_evidence(con,cid,data,actor,post_close=False,source_task_id=task_id);before=None
    proof_ids=[]
    if data['information_result']=='refutes':capture(con,cid,list(records.values()));proof_ids=add_proof(con,cid,data,actor,evidence_id)
    event(con,cid,'information_processed_v332',actor,{'evidence_id':evidence_id,'information':information,'before':before,'proof_ids':proof_ids})
    ops._event(con,task_id,'response_information_edited'if old else'response_received',actor,metadata={'evidence_id':evidence_id})
    context=json.loads(con.execute('SELECT source_context FROM operational_tasks WHERE id=?',(task_id,)).fetchone()[0]);context['manual_completion_pending']=True
    con.execute('UPDATE operational_tasks SET source_context=?,version=version+1,updated_at=?WHERE id=?',(packed(context),now(),task_id))
    reconciliation=reconcile_historical_task(con,cid,actor)
    result=ops.detail(con,task_id);actual=coverage(con,task['supplier_code'],current,list(records.values()))
    result['save_result']={'operation':'information_saved','identity':'unchanged','covered':sum(bool(v)for v in actual.values()),'total':len(records),'reconciliation':reconciliation,'evidence_id':evidence_id}
    return result


def information_edit_context(con,task_id,root_key,payload,*,allow_protected=False):
    if not isinstance(payload,dict):raise ValueError('Потрібен об’єкт реквізитів документа')
    import operational_tasks as ops
    task=ops.detail(con,task_id)
    if task['task_type']!='nazk_check'or task['status']=='cancelled':raise ValueError('Редагування недоступне для цієї задачі')
    cid=task['nazk_check_id'];graph=nazk_evidence.canonical_graph(con,cid);document=nazk_evidence.canonical_document(con,cid,root_key,graph)
    check=dict(con.execute('SELECT *FROM supplier_nazk_checks WHERE id=?',(cid,)).fetchone());person=con.execute('SELECT *FROM supplier_managers WHERE id=?',(check['manager_id'],)).fetchone()
    person=dict(person)if person else None
    if not person or name(person['manager_name'])!=name(check['manager_name']):raise ValueError('Особу документа не підтверджено')
    if(payload.get('expected_version')!=task['version']or payload.get('canonical_version')!=document['canonical_version']or payload.get('expected_manager_id')!=check['manager_id']or payload.get('expected_tax_id')!=(check['person_tax_id']or'')or payload.get('expected_manager_tax_id')!=(person['manager_tax_id']or'')):raise ValueError('Версія документа або дані особи змінилися; оновіть картку')
    if task['status']not in ops.TERMINAL and(not task.get('task_person_is_current')or not same_person(check,manager(con,task['supplier_code']),con)):raise ValueError('Особа задачі більше не є актуальною')
    records={str(r['source_id']):r for r in(historical_records(con,check)if task['status']=='completed'else matches(con,person['manager_name']))}
    values,information,data,specs=information_fields(payload,records)
    initial_identity=None
    bound_identity=document_bound_historical_identity(con,check,root_key,graph)if task['status']=='completed'else{'confirmed':False}
    if task['status']=='completed'and data['information_result']=='refutes'and not tax(check['person_tax_id'])and not bound_identity['confirmed']:
        ident=tax(payload.get('historical_tax_id'))
        if not ident or payload.get('same_person_confirmed')is not True:
            raise ValueError('Документально підтвердьте історичну особу та її РНОКПП')
        if person.get('manager_tax_id')and person['manager_tax_id']!=ident:
            raise ValueError('РНОКПП вже встановлено. Потрібна захищена корекція особи')
        document_ref=ops.identity_document_reference(con,cid,payload)
        initial_identity={'tax_id':ident,'document':document_ref}
    ids=set(graph['active_by_root'].get(root_key,set()));needle={str(i)for i in ids}
    if root_key.startswith('d:'):needle.add('qualification:'+str(cid))
    usage=nazk_evidence.document_usage(con,cid,root_key,graph)
    consumed=bool(usage)or task['status']=='completed'or check['workflow_status']=='completed'
    if consumed and not allow_protected:raise PermissionError('Для уточнення використаного доказу потрібне право захищеної корекції')
    other_ids=set().union(*(v for k,v in graph['active_by_root'].items()if k!=root_key))if len(graph['active_by_root'])>1 else set()
    skip=ids-other_ids
    virtual=[{**p,'id':'preview:'+root_key+':'+str(i)}for i,p in enumerate(specs)]
    proposed_tax=initial_identity['tax_id']if initial_identity else trusted_person_tax(con,person)
    override={'check_id':cid,'root_key':root_key,'skip_ids':skip,'proofs':virtual,'tax_id':proposed_tax,
        'person_name':name(person['manager_name']),'manager_id':person['id'],'supplier_code':person['supplier_code']}
    codes=person_supplier_codes(con,person['manager_name'],proposed_tax)
    if task['supplier_code']not in codes:codes.append(task['supplier_code'])
    active=active_map(con,codes);impacts=[]
    for code in sorted(codes):
        current=manager(con,code)
        if not current or name(current['manager_name'])!=name(person['manager_name']):continue
        facts=matches(con,current['manager_name']);before=coverage(con,code,current,facts);after=coverage(con,code,current,facts,override=override)
        lost=[i for i in before if before[i]and not after[i]];uncovered=[i for i,proof in after.items()if not proof]
        tasks=[{'task_id':r[0],'status':r[1],'version':r[2]}for r in con.execute("SELECT id,status,version FROM operational_tasks WHERE supplier_code=?AND task_type='nazk_check'ORDER BY id",(code,))]
        impacts.append({'supplier_code':code,'lost_record_ids':lost,'uncovered_record_ids':uncovered,'active_qualifications':len(active.get(code,[])),'tasks':tasks,'facts':{str(r['source_id']):fingerprint(r)for r in facts}})
    material={'task_id':task_id,'task_version':task['version'],'root':root_key,'document_version':document['canonical_version'],
        'information':information,'values':values,'usage':usage,'impacts':impacts,'initial_identity':initial_identity,'identity':[check['manager_id'],check['person_tax_id'],person['manager_tax_id']]}
    token=hashlib.sha256(packed(material).encode()).hexdigest()
    return {'task':task,'check':check,'person':person,'document':document,'graph':graph,'records':records,'values':values,'information':information,'data':data,'specs':specs,'usage':usage,'consumed':consumed,'impacts':impacts,'impact_token':token,'initial_identity':initial_identity}


def information_preview(con,task_id,root_key,payload,*,allow_protected=False):
    context=information_edit_context(con,task_id,root_key,payload,allow_protected=allow_protected)
    return {'canonical_root_key':root_key,'canonical_version':context['document']['canonical_version'],
        'consumed':context['consumed'],'used_by':context['usage'],'impacts':context['impacts'],
        'impact_token':context['impact_token'],'requires_protected_confirmation':context['consumed'],
        'schema_writes':0,'business_writes':0}


@nazk_evidence.correlated
def edit_information(con,task_id,root_key,payload,actor,*,allow_protected=False,reconcile_related=True):
    import operational_tasks as ops
    if not con.in_transaction:con.execute('BEGIN IMMEDIATE')
    context=information_edit_context(con,task_id,root_key,payload,allow_protected=allow_protected)
    if context['consumed']:
        if payload.get('impact_confirmed')is not True or payload.get('impact_token')!=context['impact_token']:raise ValueError('Перегляньте фактичні наслідки та свідомо підтвердьте захищене уточнення')
        if not str(payload.get('protected_reason')or'').strip():raise ValueError('Зазначте підставу захищеного уточнення')
        if not reconcile_related and any(i['lost_record_ids']and i['active_qualifications']for i in context['impacts']):
            raise PermissionError('Для застосування наслідків погіршуючого уточнення потрібне право керувати задачами')
    task=context['task'];cid=context['check']['id'];current=context['document'];data=context['data']
    if context['initial_identity']:
        ops._v329_set_task_manager_tax_id(con,task_id,context['initial_identity']['tax_id'],actor,administrative=True,payload={
            **payload,'proof_identity_confirmed':True,'source':'Первинне документальне внесення історичного РНОКПП',
            'reason':str(payload['protected_reason']),'expected_tax_id':context['person']['manager_tax_id']or''})
        context['person']=dict(con.execute('SELECT *FROM supplier_managers WHERE id=?',(context['person']['id'],)).fetchone())
    append=bool(current['proofs'])or context['consumed']or current['canonical_kind']=='document'
    if append:
        eid=nazk_evidence.add_evidence(con,cid,data,actor,post_close=task['status']=='completed',source_task_id=task_id);before=None
    else:
        eid=current['canonical_id'];before,after=nazk_evidence.update_evidence(con,cid,eid,data,actor)
    proof_ids=[]
    if data['information_result']=='refutes':
        capture(con,cid,list(context['records'].values()))
        proof_ids=add_proof(con,cid,data,actor,eid,identity_tax_override=trusted_person_tax(con,context['person'])if task['status']=='completed'else None)
    event(con,cid,'information_processed_v332',actor,{'evidence_id':eid,'information':context['information'],'before':before,'proof_ids':proof_ids})
    if append:
        event(con,cid,'document_version_recorded',actor,{'canonical_root_key':root_key,'previous_key':current['canonical_current_key'],
            'evidence_id':eid,'proof_ids':proof_ids,'consumed':context['consumed'],
            '_protected':{'reason':str(payload.get('protected_reason')or''),'impact':context['impacts'],'usage':context['usage']}})
    ops._event(con,task_id,'document_version_recorded'if append else'response_information_edited',actor,
        metadata={'canonical_root_key':root_key,'evidence_id':eid,'consumed':context['consumed'],
            '_protected':{'reason':str(payload.get('protected_reason')or''),'impact':context['impacts'],'usage':context['usage']}if context['consumed']else{}})
    raw=json.loads(con.execute('SELECT source_context FROM operational_tasks WHERE id=?',(task_id,)).fetchone()[0])
    if task['status']not in ops.TERMINAL:raw['manual_completion_pending']=True
    con.execute('UPDATE operational_tasks SET source_context=?,version=version+1,updated_at=?WHERE id=?',(packed(raw),now(),task_id))
    new_cycles=[]
    for impact in context['impacts']if reconcile_related else[]:
        if impact['lost_record_ids']and impact['uncovered_record_ids']and impact['active_qualifications']:
            state=reconcile(con,impact['supplier_code'],actor)
            if state.get('created'):new_cycles.append(impact['supplier_code'])
    reconciliation=reconcile_historical_task(con,cid,actor)if reconcile_related else{'status':'not_authorized','cancelled':[],'remaining':[],'scan_complete':False}
    result=ops.detail(con,task_id);person=manager(con,task['supplier_code'])or context['person']
    actual=coverage(con,task['supplier_code'],person,list(context['records'].values()))
    result['save_result']={'operation':'information_edited','identity':'unchanged','covered':sum(bool(v)for v in actual.values()),
        'total':len(context['records']),'reconciliation':reconciliation,'canonical_root_key':root_key,'evidence_id':eid,'new_cycles':new_cycles}
    return result


def record_response(con, task_id, payload, actor):
    if not isinstance(payload,dict):raise ValueError('Потрібен об’єкт параметрів доказу')
    if not con.in_transaction: con.execute('BEGIN IMMEDIATE')
    import operational_tasks as ops
    import nazk_evidence
    task = ops.detail(con, task_id)
    if task['status'] in ops.TERMINAL:
        raise ValueError('Завершений цикл доступний лише для перегляду; результат не переписується')
    if payload.get('expected_version') != task['version']:
        raise ValueError('Картка змінилася; оновіть дані перед спростуванням')
    if payload.get('source') not in ('supplier', 'nazk', 'other'):
        raise ValueError('Оберіть джерело інформації')
    check_id = task['nazk_check_id']
    current = manager(con, task['supplier_code'])
    check=dict(con.execute('SELECT * FROM supplier_nazk_checks WHERE id=?',(check_id,)).fetchone())
    if not same_person(check,current,con) or not task.get('task_person_is_current'):
        raise ValueError('Особа задачі більше не є поточною; оновіть дані НАЗК')
    if (payload.get('expected_manager_id')!=current['id']
            or payload.get('expected_tax_id')!=(check.get('person_tax_id')or'')
            or payload.get('expected_manager_tax_id')!=(current.get('manager_tax_id')or'')):
        raise ValueError('Дані особи змінилися; перегляньте картку та погодьте доказ повторно')
    capture(con, check_id, matches(con, current['manager_name']))
    evidence_id = nazk_evidence.add_evidence(con, check_id, payload, actor, post_close=False, source_task_id=task_id)
    add_proof(con, check_id, payload, actor, evidence_id)
    con.execute('UPDATE operational_tasks SET updated_at=?,version=version+1 WHERE id=?', (now(), task_id))
    ops._event(con, task_id, 'response_received', actor, metadata={'evidence_id': evidence_id})
    reconcile(con, task['supplier_code'], actor)
    return ops.detail(con, task_id)


def finish_supplier(con, check_id, payload, actor):
    if not con.in_transaction: con.execute('BEGIN IMMEDIATE')
    import nazk_evidence
    row = con.execute('SELECT * FROM supplier_nazk_checks WHERE id=?', (check_id,)).fetchone()
    if not row:
        raise ValueError('Перевірку НАЗК не знайдено')
    check = dict(row)
    if check['workflow_status'] == 'completed':
        if check['result'] == 'refuted': return {'check': check, 'changed': False}
        raise ValueError('Перевірку вже завершено з іншим результатом')
    if check['workflow_status'] != 'waiting_response':
        raise ValueError('Завершити можна лише перевірку, що очікує відповідь')
    if not same_person(check,manager(con,check['supplier_code']),con):
        raise ValueError('Поточна особа змінилася; доказ не може спростувати застарілу особу')
    capture(con, check_id, matches(con, check['manager_name']))
    evidence_id = nazk_evidence.add_evidence(con, check_id, {**payload, 'information_result': 'refutes'}, actor, post_close=False)
    add_proof(con, check_id, payload, actor, evidence_id)
    covered = require_refuted(con, check_id)
    stamp = now()
    con.execute("UPDATE supplier_nazk_checks SET workflow_status='completed',result='refuted',completed_at=?,result_at=?,result_by=?,evidence_date=?,updated_at=?,updated_by=? WHERE id=?",
                (stamp, stamp, actor, day(payload.get('certificate_date') or payload.get('response_date')), stamp, actor, check_id))
    con.execute("INSERT INTO supplier_nazk_check_documents(check_id,document_type,document_date,title,url,source,created_at,created_by) VALUES(?,'documentary_refutation',?,?,?,'supplier_level_manual',?,?)",
                (check_id, day(payload.get('certificate_date') or payload.get('response_date')), str(payload.get('summary') or ''), payload['reference_url'], stamp, actor))
    event(con, check_id, 'supplier_check_completed', actor, {'result': 'refuted', 'coverage': covered})
    reconcile(con, check['supplier_code'], actor)
    return {'check': dict(con.execute('SELECT * FROM supplier_nazk_checks WHERE id=?', (check_id,)).fetchone()), 'changed': True}


def observe_application(con, sid, value, actor, stamp=None):
    con.execute('''INSERT INTO application_manager_observations_v33(submission_id,manager_name,observed_at,actor)
      VALUES(?,?,?,?) ON CONFLICT(submission_id) DO UPDATE SET manager_name=excluded.manager_name,
      tax_id='',observed_at=excluded.observed_at,actor=excluded.actor,revision=revision+1''',
      (sid, str(value or ''), stamp or now(), actor))


def require_pending_application(con, sid):
    row=con.execute('''SELECT q.status FROM submissions s LEFT JOIN qualifications q
      ON q.id=s.qualification_id WHERE s.id=?''', (sid,)).fetchone()
    if row and row[0] in ('active','unsuccessful'):
        raise ValueError('Заявка вже має фінальний статус; оновіть дані перед погодженням')


def submission_tax_context(con, sid):
    row = con.execute('SELECT * FROM application_manager_observations_v33 WHERE submission_id=?', (sid,)).fetchone()
    control = con.execute('SELECT * FROM submission_nazk_controls WHERE submission_id=?', (sid,)).fetchone()
    af = con.execute('SELECT manager_name FROM application_fields WHERE submission_id=?', (sid,)).fetchone()
    value = row['tax_id'] if row else ''
    if not value:
        canonical = con.execute('SELECT m.* FROM supplier_managers m JOIN submissions s ON s.supplier_code=m.supplier_code WHERE s.id=? AND m.is_current=1', (sid,)).fetchone()
        if canonical and af and name(canonical['manager_name']) == name(af[0]):
            value = trusted_tax(dict(canonical))
    return {'manager_id': control['manager_id'] if control else None,
            'value': value,
            'source': 'submission', 'editable': bool(af and name(af[0]))}


def save_submission_tax(con, sid, value, actor, expected_manager_id=None, timestamp=None):
    if not con.in_transaction: con.execute('BEGIN IMMEDIATE')
    require_pending_application(con, sid)
    value = tax(value)
    if not value:
        raise ValueError('РНОКПП повинен містити 10 цифр')
    af = con.execute('SELECT manager_name FROM application_fields WHERE submission_id=?', (sid,)).fetchone()
    if not af or not name(af[0]):
        raise ValueError('Спочатку зазначте ПІБ у заявці')
    row = con.execute('SELECT * FROM application_manager_observations_v33 WHERE submission_id=?', (sid,)).fetchone()
    if not row:
        observe_application(con, sid, af[0], actor, timestamp)
    context = submission_tax_context(con, sid)
    if expected_manager_id is not None and str(context['manager_id']) != str(expected_manager_id):
        raise ValueError('Дані особи змінилися; оновіть картку заявки')
    con.execute('''UPDATE application_manager_observations_v33 SET tax_id=?,observed_at=?,actor=?,revision=revision+1
      WHERE submission_id=?''', (value, timestamp or now(), actor, sid))
    event_details = {'submission_id': sid, 'identity_verified': True}
    con.execute('''INSERT INTO audit_log(submission_id,changed_at,changed_by,field_name,old_value,new_value)
      VALUES(?,?,?,'submission_manager_identity_v33','',?)''', (sid, timestamp or now(), actor, packed(event_details)))
    return submission_tax_context(con, sid)


def adopt_application(con, sid, sync_manager):
    row = con.execute('''SELECT s.supplier_code,af.manager_name,q.status,o.observed_at,o.actor,o.tax_id,o.revision
      FROM submissions s JOIN qualifications q ON q.id=s.qualification_id AND q.submission_id=s.id
      JOIN application_fields af ON af.submission_id=s.id
      LEFT JOIN application_manager_observations_v33 o ON o.submission_id=s.id WHERE s.id=?''', (sid,)).fetchone()
    if not row or row['status'] not in ('active', 'unsuccessful') or not name(row['manager_name']):
        return
    item = dict(row)
    observed = item['observed_at']
    if not observed:
        # Only a factual manager edit is a usable legacy observation; af.updated_at
        # and publication dates can describe unrelated actions.
        edit = con.execute("SELECT changed_at,changed_by FROM audit_log WHERE submission_id=? AND field_name='manager_name' AND new_value=? ORDER BY id DESC LIMIT 1", (sid, item['manager_name'])).fetchone()
        if edit:
            observed, item['actor'] = edit[0], edit[1]
    revision = packed([item['revision'], item['manager_name'], item['tax_id'], observed])
    if con.execute('SELECT 1 FROM application_manager_adoptions_v33 WHERE submission_id=? AND revision=?', (sid, revision)).fetchone():
        return
    current = manager(con, item['supplier_code'])
    from google_verification_contract import verification_instant
    def instant(value):
        if isinstance(value, str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})', value):
            try: value = datetime.fromisoformat(value.replace('Z', '+00:00'))
            except ValueError: return None
        parsed = verification_instant(value)
        return parsed.get('value') if parsed.get('kind') == 'datetime' else None
    incoming_at = instant(observed)
    previous_at = instant(current['updated_at']) if current else None
    # The selected EDR verification may be later than the manager history row.
    edr = con.execute('SELECT edr_checked_at FROM supplier_edr_profiles WHERE supplier_code=?', (item['supplier_code'],)).fetchone()
    edr_at = instant(edr[0]) if edr else None
    newest = max([v for v in (previous_at, edr_at) if v], default=None)
    reason = 'missing_manager_observation_time' if incoming_at is None else 'newer_or_equal_confirmed_data' if newest and incoming_at <= newest else ''
    result = {'reason': reason}
    if not reason:
        result = sync_manager(con, item['supplier_code'], item['manager_name'],
                              source='Підтверджено УО у заявці ' + sid, observed_at=observed,
                              source_timestamp=observed, literal_code=True, person_tax_id=item['tax_id'], verified_by=item['actor'])
    con.execute('INSERT INTO application_manager_adoptions_v33 VALUES(?,?,?,?,?)',
                (sid, revision, 'preserved' if reason else 'accepted', packed(result), now()))


def reconcile_manager_result(con, code, result, person_tax_id=None, actor='PQM confirmed manager change'):
    mid = result.get('manager_id')
    if mid and tax(person_tax_id):
        con.execute('''UPDATE supplier_managers SET manager_tax_id=?,manager_tax_id_source='qualification_manual',
          manager_tax_id_verified_at=?,manager_tax_id_verified_by=? WHERE id=? AND is_current=1''',
          (tax(person_tax_id), now(), actor, mid))
    if _reader_storage_only.get():
        return result
    if result.get('changed') or result.get('established') or result.get('reestablished') or tax(person_tax_id):
        result['nazk_reconciliation'] = reconcile(con, str(code), actor)
    return result


def mark_reader_manager_change(con, code):
    """Current technical watermark, never a queue, schedule or history module."""
    con.execute('''INSERT INTO nazk_refresh_required_v33(supplier_code,revision,changed_at)
      VALUES(?,1,?) ON CONFLICT(supplier_code) DO UPDATE SET
      revision=revision+1,changed_at=excluded.changed_at''', (str(code), now()))


def notice(con):
    row=con.execute('''SELECT COALESCE(SUM(CASE WHEN revision>acknowledged_revision
      THEN 1 ELSE 0 END),0),COALESCE(SUM(revision),0) FROM nazk_refresh_required_v33''').fetchone()
    return {'required':bool(row[0]),'suppliers':int(row[0]),'revision':int(row[1])}


def notice_snapshot(con):
    return {row[0]:row[1] for row in con.execute('''SELECT supplier_code,revision
      FROM nazk_refresh_required_v33 WHERE revision>acknowledged_revision''')}


def acknowledge_notice(con, snapshot):
    for code, revision in snapshot.items():
        con.execute('''UPDATE nazk_refresh_required_v33 SET acknowledged_revision=
          MAX(acknowledged_revision,?) WHERE supplier_code=? AND revision>=?''', (revision,code,revision))


def registry_rebuild(db, actor, fence=None):
    """Bounded portions inside the existing NAZK job; no new worker or queue.

    Each supplier is atomic. A failed portion rolls back; no notice is acknowledged
    here. Only successful completion of the owned штатний refresh may acknowledge.
    """
    with db() as con:
        if fence: fence(con)
        codes=set(active_map(con))
        codes.update(row[0] for row in con.execute("SELECT DISTINCT supplier_code FROM operational_tasks WHERE task_type='nazk_check' AND status NOT IN ('completed','cancelled')"))
    codes=sorted(codes)
    counts={key:0 for key in ('created','existing','completed','nazk','checks_created','cancelled_old_manager','cancelled_inactive_supplier','cancelled_historical')}
    receipts={key:[] for key in ('created','extended','status_changed','cancelled','unchanged')}
    for offset in range(0,len(codes),50):
        with db() as con:
            con.execute('BEGIN IMMEDIATE')
            if fence: fence(con)
            for code in codes[offset:offset+50]:
                before=task_receipt_state(con,code)
                result=reconcile(con,code,actor)
                after=task_receipt_state(con,code)
                for ident,item in after.items():
                    old=before.get(ident)
                    category=('created' if old is None else 'cancelled' if item['status']=='cancelled' and old['status']!='cancelled'
                        else 'status_changed' if item['status']!=old['status'] else 'extended' if item['records']-old['records'] else 'unchanged')
                    receipts[category].append(ident)
                for key in counts: counts[key]+=result.get(key,0)
            if fence: fence(con)
        if offset+50<len(codes): time.sleep(.05)
    counts['supplier_nazk_checks_created']=counts['checks_created']
    counts['processed_suppliers']=len(codes)
    counts['task_receipts']=receipts
    counts['task_statistics']={key:len(ids) for key,ids in receipts.items()}
    return counts


def task_receipt_state(con, code):
    return {r['id']:{'status':r['status'],'records':set(json.loads(r['source_context']).get('nazk_record_ids',[]))}
            for r in con.execute("SELECT id,status,source_context FROM operational_tasks WHERE supplier_code=? AND task_type='nazk_check'",(code,))}


def change_tax_identity(con, code, value, actor, stamp=None):
    current = manager(con, code)
    if not current or not tax(value):
        raise ValueError('Особу не підтверджено')
    stamp = stamp or now()
    con.execute('UPDATE supplier_managers SET is_current=0,valid_to=?,updated_at=? WHERE id=?', (stamp, stamp, current['id']))
    mid = con.execute('''INSERT INTO supplier_managers(supplier_code,manager_name,normalized_name,manager_tax_id,
      manager_tax_id_source,manager_tax_id_verified_at,manager_tax_id_verified_by,valid_from,is_current,source,created_at,updated_at)
      VALUES(?,?,?,?,?,?,?, ?,1,?,?,?)''',
      (code, current['manager_name'], current['normalized_name'], tax(value), 'operational_manual', stamp,
       actor, stamp, 'Підтверджено УО: інша фізична особа', stamp, stamp)).lastrowid
    result = {'changed': True, 'manager_id': mid, 'previous_manager_id': current['id'], 'reason': 'manager_changed'}
    return reconcile_manager_result(con, code, result, value, actor)
