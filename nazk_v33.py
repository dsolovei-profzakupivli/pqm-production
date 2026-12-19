"""Sandbox V33: scoped person reconciliation and append-only documentary coverage.

The caller owns the transaction. No network, commits, executescript or implicit
history replay. A manager history row is not a cross-history person identity.
"""
import hashlib
import json
import os
import re
import time
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime, timezone

_reader_storage_only = ContextVar('pqm_reader_storage_only', default=False)


@contextmanager
def reader_storage_only():
    token = _reader_storage_only.set(True)
    try: yield
    finally: _reader_storage_only.reset(token)


def enabled():
    return os.environ.get('PQM_SANDBOX') == '1'


def now():
    return datetime.now(timezone.utc).isoformat()


def name(value):
    return ' '.join(re.sub(r"[’'`\-]+", ' ', str(value or '').casefold()).split())


def tax(value):
    text = str(value or '').strip()
    return text if re.fullmatch(r'[0-9]{10}', text) else ''


def trusted_tax(current):
    return tax(current.get('manager_tax_id')) if current and current.get('manager_tax_id_verified_at') and current.get('manager_tax_id_verified_by') else ''


def day(value):
    text = str(value or '').strip()
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        return ''


def packed(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def fingerprint(record):
    # Only the material allegation; a change to transport metadata is not a new fact.
    keys = ('source_id', 'full_name', 'sentence_date', 'court_case_number',
            'offense_name', 'decision_url', 'punishment_start', 'decree_number', 'decree_date', '_fact_version')
    return hashlib.sha256(packed({k: record.get(k) for k in keys}).encode()).hexdigest()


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


def same_person(check, current):
    if not current or name(check.get('manager_name')) != name(current.get('manager_name')):
        return False
    left, right = tax(check.get('person_tax_id')), tax(current.get('manager_tax_id'))
    if left and right:
        return left == right
    return check.get('manager_id') is not None and check['manager_id'] == current['id']


def coverage(con, code, current, records):
    if not current:
        return {str(r['source_id']): [] for r in records}
    ident = trusted_tax(current)
    scopes = [("supplier_code=? AND manager_id=? AND tax_id='' AND person_name=?",
               [code, current['id'], name(current['manager_name'])])]
    if ident:
        scopes.append(('person_name=? AND tax_id=?', [name(current['manager_name']), ident]))
    proofs = []
    sources = [str(r['source_id']) for r in records]
    for predicate, args in scopes:
        # One latest verified certificate dominates earlier certificates for the
        # same established identity; per-record exceptions remain individually scoped.
        proofs.extend(dict(r) for r in con.execute('SELECT * FROM nazk_v33_proofs WHERE '+predicate+
            " AND kind='certificate' ORDER BY certificate_date DESC,id DESC LIMIT 1", args))
        for offset in range(0, len(sources), 500):
            part = sources[offset:offset+500]
            proofs.extend(dict(r) for r in con.execute('SELECT * FROM nazk_v33_proofs WHERE '+predicate+
                " AND kind IN ('person_mismatch','missing_date_certificate') AND source_id IN ("+
                ','.join('?' for _ in part)+')', [*args, *part]))
    # Existing verified qualification certificates are readable evidence, not a
    # migration that assigns new factual results or rewrites legacy history.
    rows = con.execute('''SELECT c.*,d.document_date,d.url,d.created_by document_actor
      FROM supplier_nazk_checks c JOIN supplier_nazk_check_documents d ON d.check_id=c.id
      WHERE c.manager_name<>'' AND c.supplier_code=? AND d.document_type='qualification_certificate'
        AND c.workflow_status='completed' AND c.result='refuted' ''', (code,))
    for raw in rows:
        row = dict(raw)
        if same_person(row, current) and row['document_actor'] and row['url'] and day(row['document_date']):
            proofs.append({'id': 'qualification:' + str(row['id']), 'kind': 'certificate',
                           'certificate_date': row['document_date'], 'source_id': '', 'fingerprint': ''})
    result = {}
    for record in records:
        source = str(record['source_id'])
        decision = day(record.get('sentence_date'))
        covered = []
        for proof in proofs:
            if proof['kind'] == 'certificate' and decision and decision < day(proof['certificate_date']):
                covered.append(proof['id'])
            elif proof['kind'] in ('person_mismatch', 'missing_date_certificate'):
                if proof['source_id'] == source and proof['fingerprint'] == fingerprint(record):
                    covered.append(proof['id'])
        result[source] = covered
    return result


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
    con.execute('''INSERT INTO supplier_nazk_check_events(check_id,event_type,event_at,event_by,details_json)
      VALUES(?,?,?,?,?)''', (check_id, kind, now(), actor, packed(details)))


def add_proof(con, check_id, payload, actor, evidence_id=None, *, qualification=False):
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
        if any(expected.get(source) != fingerprint(by_id[source]) for source in selected):
            raise ValueError('Реквізити запису змінилися; перегляньте актуальні дані й повторіть погодження')
    values = [('', '', kind)] if kind == 'certificate' else [
        (source, fingerprint(by_id[source]), kind) for source in sorted(selected)]
    if kind == 'certificate' and payload.get('approve_missing_date') is True:
        if not selected or any(day(by_id[source].get('sentence_date')) for source in selected):
            raise ValueError('Окреме погодження стосується лише вибраних записів без достовірної дати')
        values += [(source, fingerprint(by_id[source]), 'missing_date_certificate') for source in sorted(selected)]
    for source, digest, proof_kind in values:
        current = manager(con, check['supplier_code'])
        identity_tax = tax(check.get('person_tax_id')) if qualification else trusted_tax(current) if current and current['id'] == check['manager_id'] else ''
        con.execute('''INSERT OR IGNORE INTO nazk_v33_proofs(check_id,supplier_code,manager_id,person_name,tax_id,
          kind,certificate_date,source_id,fingerprint,document_url,evidence_id,actor,created_at,comment)
          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
          (check_id, check['supplier_code'], check['manager_id'], name(check['manager_name']),
           identity_tax, proof_kind, certificate, source, digest, url, evidence_id, actor, now(), comment))
    event(con, check_id, 'documentary_coverage_recorded', actor,
          {'kind': kind, 'records': sorted(selected), 'missing_date_approval': payload.get('approve_missing_date') is True,
           'evidence_id': evidence_id, 'certificate_date': certificate})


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
    current_checks = [c for c in checks if same_person(c, current)]
    selected = current_checks[0] if current_checks else None
    if selected is None and uncovered:
        confirmed = con.execute("SELECT * FROM supplier_nazk_checks WHERE supplier_code=? AND workflow_status='completed' AND result='confirmed' ORDER BY id DESC", (code,))
        for raw in confirmed:
            candidate = dict(raw)
            facts = {r['source_id']: fingerprint(r) for r in check_records(con, candidate['id'])}
            if same_person(candidate, current) and all(facts.get(r['source_id']) == fingerprint(r) for r in records):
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
        reason = 'manager_changed' if not same_person(task, current) else 'no_active_qualifications' if not active else ''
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
            freeze = check_records(con, cid) or records
            capture(con, cid, freeze)
            workflow = 'completed' if records else 'not_current'
            con.execute('''UPDATE supplier_nazk_checks SET workflow_status=?,result=?,completed_at=?,
              result_at=?,result_by=?,updated_at=?,updated_by=? WHERE id=? AND workflow_status<>'completed' ''',
              (workflow, 'refuted' if records else None, now(), now(), actor, now(), actor, cid))
            transition_task(con, task, 'completed' if records else 'cancelled',
                            'nazk_refuted' if records else 'nazk_record_no_longer_present', actor)
            event(con, cid, 'cycle_covered_by_documentary_results', actor, {'coverage': covered})
            counts['completed'] += 1
        return {**result, **counts}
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
        ('created', 'existing', 'completed', 'nazk', 'checks_created', 'cancelled_old_manager', 'cancelled_inactive_supplier')}}


def require_refuted(con, check_id):
    check = dict(con.execute('SELECT * FROM supplier_nazk_checks WHERE id=?', (check_id,)).fetchone())
    current = manager(con, check['supplier_code'])
    if not same_person(check, current):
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


def record_response(con, task_id, payload, actor):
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
    counts={key:0 for key in ('created','existing','completed','nazk','checks_created','cancelled_old_manager','cancelled_inactive_supplier')}
    for offset in range(0,len(codes),50):
        with db() as con:
            con.execute('BEGIN IMMEDIATE')
            if fence: fence(con)
            for code in codes[offset:offset+50]:
                result=reconcile(con,code,actor)
                for key in counts: counts[key]+=result.get(key,0)
            if fence: fence(con)
        if offset+50<len(codes): time.sleep(.05)
    counts['supplier_nazk_checks_created']=counts['checks_created']
    counts['processed_suppliers']=len(codes)
    return counts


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
