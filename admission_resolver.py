"""Read-only admission evidence shared by exports and optional EDR projections.

No EDR projection, officer assignment, Google transport, migration or writes.
"""
import json
import re
import hashlib
import os
import uuid
from datetime import datetime, timezone


def source_instant(value):
    if not isinstance(value,str) or not re.fullmatch(
            r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})',value):
        return None
    offset=re.search(r'([+-])(\d{2}):(\d{2})$',value)
    if offset and (int(offset[2])>14 or int(offset[3])>59 or (int(offset[2])==14 and int(offset[3])!=0)):
        return None
    try:return datetime.fromisoformat(value.replace('Z','+00:00')).astimezone(timezone.utc)
    except (ValueError,OverflowError):return None


def object_json(value):
    try:result=json.loads(value or '{}')
    except (ValueError,TypeError):return {}
    return result if isinstance(result,dict) else {}


def qualification_stamp(status,qualification_id,submission_id,raw_json):
    raw=object_json(raw_json)
    stamp=raw.get('date')
    if (status=='active' and raw.get('status')=='active' and qualification_id and submission_id
            and raw.get('id')==qualification_id and raw.get('submissionID')==submission_id
            and source_instant(stamp) is not None):
        return stamp
    return ''


def event_instant(value):
    parsed=source_instant(value)
    if parsed is not None:return parsed
    # Existing baseline parser is used only for legacy persisted evidence.
    # No changes to the Google datetime contract are required by this module.
    from google_verification_contract import verification_instant
    legacy=verification_instant(value)
    return legacy['value'] if legacy['kind']=='datetime' else None


def historical_admission_stamp(event):
    if event.get('event_type')!='admission' or not event_instant(event.get('occurred_at')):return ''
    sid=event.get('source_submission_id')
    if not sid:return ''
    proof=object_json(event.get('snapshot_json'))
    if proof.get('submission_id')==sid and proof.get('decision')=='admit':return event['occurred_at']
    from google_verification_contract import verified_admission_signature
    return event['occurred_at'] if verified_admission_signature(event) else ''


def _columns(con,table):
    # All callers supply fixed table names, never request parameters.
    return {r[1] for r in con.execute('PRAGMA table_info('+table+')')}


def batches(codes):
    values=sorted(set(codes))
    for i in range(0,len(values),400):yield values[i:i+400]


def current_admissions(con,codes):
    if not {'id','status','submission_id','raw_json'}<=_columns(con,'qualifications'):return []
    if not {'id','supplier_code','qualification_id'}<=_columns(con,'submissions'):return []
    result=[]
    for batch in batches(codes):
        marks=','.join('?' for _ in batch)
        for row in con.execute(f'''SELECT s.supplier_code,s.id submission_id,q.id qualification_id,
          q.status,q.raw_json FROM submissions s CROSS JOIN qualifications q
          ON q.id=s.qualification_id AND q.submission_id=s.id
          WHERE q.status='active' AND s.supplier_code IN ({marks})''',batch):
            row=dict(row)
            stamp=qualification_stamp(row['status'],row['qualification_id'],row['submission_id'],row['raw_json'])
            stamp=frozen_qualification_stamp(con,row['status'],row['qualification_id'],row['submission_id'],row['raw_json'],row['supplier_code'])
            if stamp:result.append({'supplier_code':row['supplier_code'],'event_type':'admission',
              'occurred_at':stamp,'source_submission_id':row['submission_id'],
              'qualification_id':row['qualification_id'],'source':'Prozorro qualification.date'})
    return result


def admission_events(con,codes):
    result=current_admissions(con,codes)
    if not _columns(con,'supplier_edr_verification_events'):return result
    for batch in batches(codes):
        marks=','.join('?' for _ in batch)
        for raw in con.execute(f'''SELECT * FROM supplier_edr_verification_events
          WHERE event_type='admission' AND supplier_code IN ({marks})''',batch):
            event=dict(raw)
            if historical_admission_stamp(event):result.append(event)
    return result


# REG-07. No DDL, startup activation, backfill, network or scheduler work.
CONTRACT = 'edr-admission-time-v1'
ACTIVATION_KEY = 'edr_admission_time_v1'
PUBLICATION_SOURCE = 'Prozorro qualification.date'


def same_source_decision(previous_status, previous_json, incoming):
    """Avoid ledger work for unchanged already-seen decisions during full sync.

    The first publication is committed atomically with its source row. A new
    timestamp, identity, mode or status must always re-enter the guarded path.
    """
    before = object_json(previous_json)
    fields = ('id','frameworkID','submissionID','qualificationType','mode','status','date')
    return previous_status == 'active' and all(before.get(key) == incoming.get(key) for key in fields)


def environment():
    return 'sandbox' if os.getenv('PQM_SANDBOX', '').lower() in {'1', 'true'} else 'production'


def activation(con, expected_environment=None):
    """Read immutable T0. Missing/disabled/malformed/foreign markers fail closed."""
    if not _columns(con, 'runtime_feature_settings'):
        return None
    raw_row = con.execute('SELECT feature_key,enabled,updated_at,updated_by FROM runtime_feature_settings WHERE feature_key=?', (ACTIVATION_KEY,)).fetchone()
    row = dict(zip(('feature_key','enabled','updated_at','updated_by'), raw_row)) if raw_row else None
    # This is metadata, never an enabled integration. The existing Sandbox
    # all-enabled-integrations prohibition remains byte-for-byte unchanged.
    if not row or row['enabled'] != 0:
        return None
    proof = object_json(row['updated_by'])
    instant = source_instant(row['updated_at'])
    if (proof.get('contract') != CONTRACT or proof.get('activation_state') != 'active' or proof.get('environment') != (expected_environment or environment())
            or not re.fullmatch('[0-9a-f]{32}', str(proof.get('activation_id', '')))
            or not re.fullmatch('[0-9a-f]{40}', str(proof.get('release_as', '')))
            or not str(proof.get('actor', '')).strip() or instant is None):
        return None
    return {**proof, 'T0': row['updated_at'], 'instant': instant}


def _write_lock(con):
    if not con.in_transaction:
        raise RuntimeError('REG-07 requires the caller transaction')
    # Acquire/retain SQLite's writer lock without altering the marker or any row.
    con.execute('UPDATE runtime_feature_settings SET enabled=enabled WHERE 0')


def activate(con, *, expected_environment, release_as, actor):
    """Explicit deployment operation only. No supplied/backdated T0, no DDL/commit.

    The caller must begin a transaction and confirm actual environment activation.
    Repeating for a restart/later release returns the original immutable marker.
    """
    if (expected_environment not in {'production', 'sandbox'} or expected_environment != environment() or not str(actor).strip()
            or not re.fullmatch('[0-9a-f]{40}', str(release_as))):
        raise ValueError('Invalid activation identity')
    if not _columns(con, 'runtime_feature_settings'):
        raise RuntimeError('Existing metadata schema required')
    _write_lock(con)
    previous = con.execute('SELECT 1 FROM runtime_feature_settings WHERE feature_key=?', (ACTIVATION_KEY,)).fetchone()
    if previous:
        marker = activation(con, expected_environment)
        if marker is None:
            raise ValueError('Existing activation is disabled, malformed or foreign; never overwrite it')
        return marker
    t0 = datetime.now(timezone.utc).isoformat(timespec='microseconds')
    proof = {'contract': CONTRACT, 'activation_state':'active', 'environment': expected_environment, 'release_as': release_as,
             'actor': str(actor).strip(), 'activation_id': uuid.uuid4().hex}
    con.execute('INSERT INTO runtime_feature_settings(feature_key,enabled,updated_at,updated_by) VALUES(?,0,?,?)',
                (ACTIVATION_KEY, t0, json.dumps(proof, ensure_ascii=False, sort_keys=True)))
    return activation(con, expected_environment)


def event_proof(event):
    proof = object_json(event.get('snapshot_json'))
    if event.get('source') != PUBLICATION_SOURCE or proof.get('contract_version') != CONTRACT:
        return None
    if event.get('event_type') not in {'qualification_publication', 'admission'}:
        return None
    digest = hashlib.sha256(json.dumps(proof, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    if (digest != event.get('snapshot_hash') or proof.get('supplier_code') != event.get('supplier_code')
            or proof.get('submission_id') != event.get('source_submission_id')
            or proof.get('source_original') != event.get('occurred_at')
            or not source_instant(proof.get('source_original'))
            or not proof.get('qualification_id') or not proof.get('framework_id')
            or proof.get('source_mode') not in {'production','test'}
            or not re.fullmatch('[0-9a-f]{32}',str(proof.get('activation_id','')))
            or proof.get('status') != 'active' or proof.get('decision') != 'admit'):
        return None
    return proof


def publication(con, qualification_id, observed_at):
    """Freeze one confirmed source decision in the existing ledger, within sync."""
    marker = activation(con)
    if marker is None:
        return {'reason': 'activation_unavailable'}
    row = con.execute('''SELECT q.id,q.framework_id,q.submission_id,q.status,q.raw_json,
      s.supplier_code,s.framework_id submission_framework FROM qualifications q
      JOIN submissions s ON s.id=q.submission_id WHERE q.id=?''', (qualification_id,)).fetchone()
    if not row or row['status'] != 'active':
        return {'reason': 'not_published_admission'}
    raw = object_json(row['raw_json'])
    code = str(row['supplier_code'] or '')
    stamp = qualification_stamp(row['status'], row['id'], row['submission_id'], row['raw_json'])
    source_mode = raw.get('mode') or 'production'
    if (not stamp or raw.get('frameworkID') != row['framework_id']
            or row['submission_framework'] != row['framework_id']
            or raw.get('qualificationType') != 'electronicCatalogue'
            or not code or code.strip() != code
            or source_mode not in {'production', 'test'}
            or (source_mode == 'test' and marker['environment'] == 'production')):
        return {'reason': 'source_identity_or_timestamp_invalid'}
    instant = source_instant(stamp)
    _write_lock(con)
    existing = []
    for item in con.execute('''SELECT * FROM supplier_edr_verification_events
      WHERE supplier_code=? AND event_type='qualification_publication' AND source=?''', (code, PUBLICATION_SOURCE)):
        event = dict(item)
        proof = object_json(event.get('snapshot_json'))
        if proof.get('qualification_id') == row['id']:
            existing.append(event)
    if existing:
        if len(existing) != 1:
            return {'reason': 'duplicate_source_identity'}
        event = existing[0]
        proof = event_proof(event)
        if (not proof or proof['framework_id'] != row['framework_id']
                or proof['submission_id'] != row['submission_id'] or proof['source_mode'] != source_mode
                or proof.get('activation_id') != marker['activation_id']
                or source_instant(proof['source_original']) != instant):
            return {'reason': 'source_conflict'}
        return {'reason': 'existing', 'event': event, 'proof': proof}
    if instant < marker['instant']:
        return {'reason': 'historical_before_activation'}
    if source_instant(observed_at) is None:
        return {'reason': 'observation_audit_time_required'}
    proof = {'contract_version': CONTRACT, 'time_origin': 'published_admission', 'decision': 'admit',
             'status': 'active', 'framework_id': row['framework_id'], 'qualification_id': row['id'],
             'submission_id': row['submission_id'], 'supplier_code': code, 'source_mode': source_mode,
             'source_original': stamp, 'source_utc': instant.isoformat(timespec='microseconds'),
             'source_precision': 'microseconds' if '.' in stamp else 'seconds',
             'activation_id': marker['activation_id']}
    payload = json.dumps(proof, ensure_ascii=False, sort_keys=True)
    con.execute('''INSERT INTO supplier_edr_verification_events(supplier_code,event_type,occurred_at,
      officer,source,source_submission_id,changed_fields,snapshot_hash,snapshot_json,created_at)
      VALUES(?,'qualification_publication',?,'',?,?,'[]',?,?,?)''',
      (code, stamp, PUBLICATION_SOURCE, row['submission_id'], hashlib.sha256(payload.encode()).hexdigest(), payload, observed_at))
    event = dict(con.execute('SELECT * FROM supplier_edr_verification_events WHERE id=last_insert_rowid()').fetchone())
    return {'reason': 'created', 'event': event, 'proof': proof}


def frozen_qualification_stamp(con, status, qualification_id, submission_id, raw_json, supplier_code):
    """One source decision for exports too; never re-date it from mutable cache."""
    stamp = qualification_stamp(status, qualification_id, submission_id, raw_json)
    if not stamp:
        return ''
    required = {'supplier_code','event_type','source','source_submission_id','occurred_at','snapshot_json','snapshot_hash'}
    if required <= _columns(con, 'supplier_edr_verification_events'):
        for row in con.execute("SELECT * FROM supplier_edr_verification_events WHERE supplier_code=? AND event_type='qualification_publication' AND source=?", (supplier_code, PUBLICATION_SOURCE)):
            event = dict(row)
            proof = event_proof(event)
            if proof and proof['qualification_id'] == qualification_id and proof['submission_id'] == submission_id:
                return event['occurred_at']
    # A committed fact is readable independently of the writer's current T0.
    marker = activation(con)
    if not marker:
        return stamp  # Preserve the existing raw qualification-only register.
    return stamp if source_instant(stamp) < marker['instant'] else ''


def pending_contracts(con, framework_id):
    """Retry only incomplete recorded decisions during the existing sync.

    No queue or new scheduler. Supplier-key joins reuse the existing ledger
    index; historical decisions have no publication fact and are not replayed.
    """
    return [row[0] for row in con.execute('''SELECT DISTINCT rc.id
      FROM registry_contracts rc JOIN supplier_edr_verification_events p
        ON p.supplier_code=rc.supplier_code AND p.event_type='qualification_publication' AND p.source=?
      WHERE rc.framework_id=? AND rc.status='active'
        AND CASE WHEN json_valid(p.snapshot_json) THEN json_extract(p.snapshot_json,'$.qualification_id') END=rc.qualification_id
        AND NOT EXISTS(SELECT 1 FROM supplier_edr_verification_events a
          WHERE a.supplier_code=rc.supplier_code AND a.event_type='admission' AND a.source=?
            AND CASE WHEN json_valid(a.snapshot_json) THEN json_extract(a.snapshot_json,'$.qualification_id') END=rc.qualification_id)''',
      (PUBLICATION_SOURCE, framework_id, PUBLICATION_SOURCE))]


def legacy_projection_allowed(raw_json, generated_at, t0):
    """Read-only applicability boundary; these values never become EDR timestamps."""
    cutoff = source_instant(t0)
    if cutoff is None:
        return False
    raw = object_json(raw_json)
    decision = source_instant(raw.get('date'))
    if decision is not None:
        return decision < cutoff
    # Unknown source time cannot become a new timestamp via a post-activation
    # local protocol. Retain only clearly pre-cutover legacy projections.
    generated = source_instant(generated_at)
    modified = source_instant(raw.get('dateModified'))
    return bool(generated and generated < cutoff and (modified is None or modified < cutoff))


def evidence_instant(value):
    return event_instant(value)


def strictly_newer_than(candidate, current, *, current_midnight_trusted=False):
    """Unknown historic day is an interval, never a recovered midnight."""
    new = source_instant(candidate)
    if not new:
        return False
    if not current:
        return True
    from google_verification_contract import KYIV
    parsed_current = evidence_instant(current)
    midnight = bool(parsed_current and not any((parsed_current.astimezone(KYIV).hour,
                    parsed_current.astimezone(KYIV).minute,parsed_current.astimezone(KYIV).second,
                    parsed_current.astimezone(KYIV).microsecond)))
    if (isinstance(current, str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}|\d{2}\.\d{2}\.\d{4}', current)
            or midnight and not current_midnight_trusted):
        from datetime import timedelta
        from google_verification_contract import verification_instant, KYIV
        parsed = verification_instant(current)
        if parsed['kind'] != 'datetime':
            return False
        end = (parsed['value'].astimezone(KYIV).date() + timedelta(days=1))
        return new >= datetime.combine(end, datetime.min.time(), tzinfo=KYIV).astimezone(timezone.utc)
    previous = parsed_current
    return previous is not None and new > previous
