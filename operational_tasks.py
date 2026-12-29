"""Block 3 operational tasks built from canonical LOCAL PQM data."""
from __future__ import annotations

import json
import nazk_v33
import re
import uuid
import calendar
import hashlib
from urllib.parse import urlsplit
import supplier_activity
import edr_sync_v2
import nazk_evidence
from document_semantics import supplier_code_semantics
from supplier_identity import current_manager_rnokpp
from datetime import date, datetime, timedelta, timezone

TASK_TYPES = {"amcu_exclusion", "nazk_check", "warning_block", "manual",
              "termination_exclusion", "fop_termination_exclusion", "legal_entity_bankruptcy_exclusion"}
IMPLEMENTED_TYPES = {"amcu_exclusion", "termination_exclusion", "nazk_check", "warning_block"}
STATUSES = {"new", "in_progress", "awaiting_response", "waiting_external", "ready_for_document",
            "awaiting_publication", "awaiting_sync", "active_blocking", "completed", "cancelled"}
TERMINAL = {"completed", "cancelled"}
STATUS_GROUPS = {
    "all": STATUSES,
    "active": STATUSES - TERMINAL,
    "needs_action": {"new", "in_progress", "ready_for_document"},
    "awaiting_response": {"awaiting_response", "waiting_external"},
    "ready_for_document": {"ready_for_document"},
    "awaiting_sync": {"awaiting_sync"},
    "completed": {"completed"},
    "cancelled": {"cancelled"},
    "historical": TERMINAL,
}
TRANSITIONS = {
    "new": {"in_progress", "awaiting_response", "waiting_external", "ready_for_document", "cancelled"},
    "in_progress": {"awaiting_response", "waiting_external", "ready_for_document", "cancelled"},
    "awaiting_response": {"in_progress", "ready_for_document", "completed", "cancelled"},
    "waiting_external": {"in_progress", "ready_for_document", "completed", "cancelled"},
    "ready_for_document": {"in_progress", "awaiting_publication", "awaiting_sync", "cancelled"},
    "awaiting_publication": {"awaiting_sync", "cancelled"},
    "awaiting_sync": {"completed", "in_progress", "cancelled"},
    "active_blocking": {"completed"}, "completed": set(), "cancelled": set(),
}
RESOLUTIONS = {"completed", "not_applicable", "cancelled", "nazk_refuted",
               "nazk_confirmed", "nazk_not_relevant", "nazk_not_current", "amcu_excluded",
               "supplier_blocked", "blocking_completed", "legacy_blocking_confirmed", "no_active_qualifications", "manager_changed", "nazk_record_no_longer_present",
               "duplicate_cycle_existing_factual", "covered_by_later_qualification", "covered_by_historical_evidence", "termination_excluded", ""}


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def migrate(con):
    con.executescript("""
    CREATE TABLE IF NOT EXISTS operational_tasks (
      id TEXT PRIMARY KEY, task_key TEXT NOT NULL UNIQUE,
      task_type TEXT NOT NULL, supplier_code TEXT NOT NULL,
      supplier_name_snapshot TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'new',
      priority TEXT NOT NULL DEFAULT 'normal', assigned_officer_id INTEGER REFERENCES authorized_officers(id),
      created_at TEXT NOT NULL, updated_at TEXT NOT NULL, due_at TEXT,
      ready_for_document_at TEXT, protocol_number TEXT DEFAULT '', protocol_date TEXT DEFAULT '',
      protocol_reference TEXT DEFAULT '', published_at TEXT, published_reference TEXT DEFAULT '',
      resolved_at TEXT, resolved_by TEXT, resolution_code TEXT DEFAULT '', resolution_text TEXT DEFAULT '',
      source_context TEXT NOT NULL DEFAULT '{}', document_context TEXT NOT NULL DEFAULT '{}',
      metadata TEXT NOT NULL DEFAULT '{}', version INTEGER NOT NULL DEFAULT 1
    );
    CREATE INDEX IF NOT EXISTS ix_operational_tasks_state ON operational_tasks(status,task_type);
    CREATE INDEX IF NOT EXISTS ix_operational_tasks_supplier ON operational_tasks(supplier_code,created_at);
    CREATE INDEX IF NOT EXISTS ix_operational_tasks_officer ON operational_tasks(assigned_officer_id,status);
    CREATE TABLE IF NOT EXISTS operational_task_applications (
      task_id TEXT NOT NULL REFERENCES operational_tasks(id) ON DELETE CASCADE,
      application_id TEXT NOT NULL REFERENCES submissions(id), relation_type TEXT NOT NULL,
      PRIMARY KEY(task_id,application_id,relation_type)
    );
    CREATE TABLE IF NOT EXISTS operational_task_warnings (
      task_id TEXT NOT NULL REFERENCES operational_tasks(id) ON DELETE CASCADE,
      violation_report_id TEXT NOT NULL REFERENCES violation_reports(id), warning_date TEXT NOT NULL,
      sequence_no INTEGER NOT NULL, PRIMARY KEY(task_id,violation_report_id)
    );
    CREATE INDEX IF NOT EXISTS ix_operational_task_warnings_report ON operational_task_warnings(violation_report_id);
    CREATE TABLE IF NOT EXISTS operational_task_amcu_decisions (
      task_id TEXT NOT NULL REFERENCES operational_tasks(id) ON DELETE CASCADE,
      amcu_decision_id TEXT NOT NULL REFERENCES amcu_registry(row_key), extract_url TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL, updated_at TEXT NOT NULL, updated_by TEXT NOT NULL,
      PRIMARY KEY(task_id,amcu_decision_id)
    );
    CREATE TABLE IF NOT EXISTS operational_task_qualifications (
      task_id TEXT NOT NULL REFERENCES operational_tasks(id) ON DELETE CASCADE,
      qualification_id TEXT NOT NULL REFERENCES qualifications(id),
      registry_contract_id TEXT NOT NULL REFERENCES registry_contracts(id),
      relation_type TEXT NOT NULL DEFAULT 'targeted_exclusion',
      linked_at TEXT NOT NULL,
      PRIMARY KEY(task_id,qualification_id,registry_contract_id,relation_type)
    );
    CREATE INDEX IF NOT EXISTS ix_operational_task_qualifications_task
      ON operational_task_qualifications(task_id,relation_type);
    CREATE TABLE IF NOT EXISTS operational_task_qualification_decisions (
      task_id TEXT NOT NULL REFERENCES operational_tasks(id) ON DELETE CASCADE,
      qualification_id TEXT NOT NULL,
      registry_contract_id TEXT NOT NULL,
      decision TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '',
      updated_at TEXT NOT NULL, updated_by TEXT NOT NULL,
      PRIMARY KEY(task_id,qualification_id,registry_contract_id)
    );
    CREATE TABLE IF NOT EXISTS operational_task_events (
      id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL REFERENCES operational_tasks(id) ON DELETE CASCADE,
      event_type TEXT NOT NULL, created_at TEXT NOT NULL, actor TEXT NOT NULL,
      old_value TEXT, new_value TEXT, metadata TEXT NOT NULL DEFAULT '{}'
    );
    CREATE INDEX IF NOT EXISTS ix_operational_task_events ON operational_task_events(task_id,created_at,id);
    CREATE TABLE IF NOT EXISTS operational_task_channels (
      task_id TEXT NOT NULL REFERENCES operational_tasks(id) ON DELETE CASCADE,
      channel TEXT NOT NULL CHECK(channel IN ('supplier','nazk')),
      status TEXT NOT NULL DEFAULT 'not_sent', sent_at TEXT, outgoing_number TEXT DEFAULT '',
      reference_url TEXT DEFAULT '', comment TEXT DEFAULT '', recorded_at TEXT,
      recorded_by TEXT DEFAULT '', PRIMARY KEY(task_id,channel)
    );
    CREATE TABLE IF NOT EXISTS operational_task_responses (
      id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL REFERENCES operational_tasks(id) ON DELETE CASCADE,
      source TEXT NOT NULL CHECK(source IN ('supplier','nazk','other')), response_date TEXT,
      incoming_number TEXT DEFAULT '', reference_url TEXT DEFAULT '', document_reference TEXT DEFAULT '',
      summary TEXT DEFAULT '', information_result TEXT NOT NULL DEFAULT 'neutral',
      post_close INTEGER NOT NULL DEFAULT 0, recorded_at TEXT NOT NULL, recorded_by TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS ix_operational_task_responses_task ON operational_task_responses(task_id,recorded_at,id);
    CREATE TABLE IF NOT EXISTS operational_task_blocking_decisions (
      task_id TEXT PRIMARY KEY REFERENCES operational_tasks(id) ON DELETE CASCADE,
      decision_date TEXT NOT NULL DEFAULT '', protocol_number TEXT NOT NULL DEFAULT '',
      prozorro_url TEXT NOT NULL DEFAULT '', document_url TEXT NOT NULL DEFAULT '', officer_note TEXT NOT NULL DEFAULT '',
      attached_at TEXT, attached_by TEXT DEFAULT '', used_for_blocking INTEGER NOT NULL DEFAULT 0
    );
    """)
    response_sql=(con.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='operational_task_responses'").fetchone() or [""])[0] or ""
    if "'other'" not in response_sql:
        con.executescript("""ALTER TABLE operational_task_responses RENAME TO operational_task_responses_legacy;
        CREATE TABLE operational_task_responses (
          id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL REFERENCES operational_tasks(id) ON DELETE CASCADE,
          source TEXT NOT NULL CHECK(source IN ('supplier','nazk','other')), response_date TEXT,
          incoming_number TEXT DEFAULT '', reference_url TEXT DEFAULT '', document_reference TEXT DEFAULT '',
          summary TEXT DEFAULT '', information_result TEXT NOT NULL DEFAULT 'neutral', post_close INTEGER NOT NULL DEFAULT 0,
          recorded_at TEXT NOT NULL, recorded_by TEXT NOT NULL);
        INSERT INTO operational_task_responses SELECT * FROM operational_task_responses_legacy;
        DROP TABLE operational_task_responses_legacy;
        CREATE INDEX ix_operational_task_responses_task ON operational_task_responses(task_id,recorded_at,id);""")
    con.execute("""CREATE TABLE IF NOT EXISTS operational_assignment_defaults (
      kind TEXT PRIMARY KEY NOT NULL CHECK(kind IN ('nazk_check','amcu_exclusion','warning_block','violation_report')),
      officer_id INTEGER REFERENCES authorized_officers(id),
      revision INTEGER NOT NULL CHECK(revision>0), updated_at TEXT NOT NULL, updated_by TEXT NOT NULL)""")
    nazk_evidence.migrate(con)


# Uses the caller's transaction and the existing authorization directory. No cache
# of permissions and no startup reassignment of previously created work.
default_accounts = lambda con: {}
default_appeal_owned = lambda report: False
DEFAULT_KINDS = {'nazk_check','amcu_exclusion','warning_block','violation_report'}


def default_eligibility(con, kind, officer_id):
    if kind not in DEFAULT_KINDS: raise ValueError('Невідомий тип розподілу')
    if not officer_id: return {'eligible':False,'reason':'Не налаштовано'}
    officer=con.execute('SELECT * FROM authorized_officers WHERE id=?',(officer_id,)).fetchone()
    if not officer or not officer['active']:
        return {'eligible':False,'reason':'УО неактивна або відсутня'}
    import auth_access
    linked=[(name,a) for name,a in default_accounts(con).items()
            if str(a.get('officer_id')or '')==str(officer_id) and a.get('active',True)]
    if not linked:return {'eligible':False,'reason':"Немає активного пов’язаного акаунта"}
    permission='appeals.review' if kind=='violation_report' else 'tasks.manage'
    for name,a in linked:
        effective=auth_access.effective(con,name,a['role'])
        if effective['active'] and effective['permissions'].get(permission):
            return {'eligible':True,'reason':'','officer_id':int(officer_id),'full_name':officer['full_name']}
    return {'eligible':False,'reason':'Немає ефективного повноваження '+permission}


def default_settings(con):
    out=[]
    officers=[dict(r)for r in con.execute('SELECT id,full_name FROM authorized_officers WHERE active=1 ORDER BY full_name,id')]
    for kind in sorted(DEFAULT_KINDS):
        row=con.execute('SELECT * FROM operational_assignment_defaults WHERE kind=?',(kind,)).fetchone()
        current=dict(row)if row else {'kind':kind,'officer_id':None,'revision':0}
        current.update(default_eligibility(con,kind,current['officer_id']))
        current['choices']=[{**o,**e}for o in officers for e in [default_eligibility(con,kind,o['id'])]if e['eligible']]
        out.append(current)
    return {'items':out}


@nazk_evidence.correlated
def save_default(con,payload,actor):
    if not isinstance(payload,dict):raise ValueError('Потрібен об’єкт налаштувань')
    con.execute('BEGIN IMMEDIATE')
    kind=payload.get('kind');oid=payload.get('officer_id')or None
    if kind not in DEFAULT_KINDS:raise ValueError('Невідомий тип розподілу')
    current=con.execute('SELECT * FROM operational_assignment_defaults WHERE kind=?',(kind,)).fetchone()
    revision=int(current['revision'])if current else 0
    if type(payload.get('expected_revision'))is not int or payload['expected_revision']!=revision:raise ValueError('Налаштування вже змінено. Оновіть перегляд')
    if oid:
        if isinstance(oid,bool)or not str(oid).isdigit():raise ValueError('Оберіть УО')
        oid=int(oid);eligibility=default_eligibility(con,kind,oid)
        if not eligibility['eligible']:raise ValueError(eligibility['reason'])
    if current and current['officer_id']==oid:return default_settings(con)
    stamp=now_iso()
    con.execute('INSERT INTO operational_assignment_defaults(kind,officer_id,revision,updated_at,updated_by)\n      VALUES (?,?,?,?,?) ON CONFLICT(kind) DO UPDATE SET officer_id=excluded.officer_id,\n      revision=excluded.revision,updated_at=excluded.updated_at,updated_by=excluded.updated_by',(kind,oid,revision+1,stamp,actor))
    con.execute('INSERT INTO audit_log(submission_id,changed_at,changed_by,field_name,old_value,new_value)VALUES(NULL,?,?,?,?,?)',
      (stamp,actor,'operational_default:'+kind,_json(dict(current)if current else {}),
       _json({'officer_id':oid,'revision':revision+1,'operation_id':nazk_evidence.operation_id()})))
    return default_settings(con)


def _appeal_candidate(con,row):
    raw=_loads(row['raw_json']);review=con.execute('SELECT *FROM violation_report_reviews WHERE report_id=?',(row['id'],)).fetchone()
    review=dict(review)if review else {}
    if (not default_appeal_owned(row) or raw.get('decisions')or review.get('completed_at')
        or review.get('review_status')in {'reviewed','completed'}
        or review.get('assigned_officer_id')or str(review.get('assigned_officer')or '').strip()):return None
    return {'id':row['id'],'review':review,'raw_json':row['raw_json'],'status':row['status'],'authority_code':row['authority_code']}


def default_candidates(con,kind):
    if kind=='violation_report':
        return [x for r in con.execute('SELECT *FROM violation_reports ORDER BY id')for x in [_appeal_candidate(con,r)]if x]
    result=[]
    for row in con.execute("SELECT *FROM operational_tasks WHERE task_type=? AND status NOT IN ('completed','cancelled') AND assigned_officer_id IS NULL ORDER BY id",(kind,)):
        r=dict(row);check={}
        if kind=='nazk_check':
            cid=int(_loads(r['source_context']).get('nazk_check_id')or 0)
            c=con.execute('SELECT *FROM supplier_nazk_checks WHERE id=?',(cid,)).fetchone()
            if not c:continue
            check=dict(c)
            if check.get('responsible_officer_id')or str(check.get('responsible_officer_name')or '').strip():continue
        result.append({'id':r['id'],'version':r['version'],'status':r['status'],'check':check})
    return result


def default_preview(con,payload):
    if not isinstance(payload,dict):raise ValueError('Потрібен об’єкт параметрів перегляду')
    kind=payload.get('kind')
    if kind not in DEFAULT_KINDS:raise ValueError('Невідомий тип розподілу')
    row=con.execute('SELECT *FROM operational_assignment_defaults WHERE kind=?',(kind,)).fetchone()
    config=dict(row)if row else {'kind':kind,'officer_id':None,'revision':0}
    eligible=default_eligibility(con,kind,config['officer_id'])
    candidates=default_candidates(con,kind)
    material={'config':config,'eligibility':eligible,'candidates':candidates}
    token=hashlib.sha256(_json(material).encode()).hexdigest()
    return {'kind':kind,'config_revision':config['revision'],**eligible,'count':len(candidates),
            'ids':[r['id']for r in candidates],'preview_token':token}


def _apply_default_assignment(con,kind,object_id,officer_id,actor,revision):
    stamp=now_iso();meta={'default_kind':kind,'default_revision':revision,'operation_id':nazk_evidence.operation_id()}
    if kind=='violation_report':
        name=con.execute('SELECT full_name FROM authorized_officers WHERE id=?',(officer_id,)).fetchone()[0]
        con.execute('INSERT INTO violation_report_reviews(report_id,assigned_officer_id,assigned_officer,updated_at,updated_by)\n          VALUES(?,?,?,?,?) ON CONFLICT(report_id)DO UPDATE SET assigned_officer_id=excluded.assigned_officer_id,\n          assigned_officer=excluded.assigned_officer,updated_at=excluded.updated_at,updated_by=excluded.updated_by',(object_id,officer_id,name,stamp,actor))
        con.execute('INSERT INTO violation_report_review_events(report_id,event_type,field_name,old_value,new_value,changed_at,changed_by)\n          VALUES(?,?,?,?,?,?,?)',(object_id,'default_assigned','assigned_officer_id','',_json({'officer_id':officer_id,**meta}),stamp,actor))
    else:
        task=con.execute('SELECT source_context FROM operational_tasks WHERE id=?',(object_id,)).fetchone()
        if kind=='nazk_check':nazk_evidence.set_responsible_officer(con,int(_loads(task[0])['nazk_check_id']),officer_id,actor,stamp)
        con.execute('UPDATE operational_tasks SET assigned_officer_id=?,updated_at=?,version=version+1 WHERE id=?',(officer_id,stamp,object_id))
        _event(con,object_id,'assigned',actor,'',str(officer_id),meta)


@nazk_evidence.correlated
def apply_default(con,payload,actor):
    con.execute('BEGIN IMMEDIATE')
    preview=default_preview(con,payload)
    if payload.get('confirmed')is not True or payload.get('preview_token')!=preview['preview_token']:
        raise ValueError('Перегляд застарів або не підтверджений. Сформуйте Preview повторно')
    if not preview['eligible']:raise ValueError(preview['reason'])
    for object_id in preview['ids']:
        _apply_default_assignment(con,preview['kind'],object_id,preview['officer_id'],actor,preview['config_revision'])
    return {**preview,'assigned_count':len(preview['ids'])}


@nazk_evidence.correlated
def creation_default(con,kind,object_id):
    if kind not in DEFAULT_KINDS:return
    row=con.execute('SELECT *FROM operational_assignment_defaults WHERE kind=?',(kind,)).fetchone()
    if not row or not row['officer_id']:return
    eligible=default_eligibility(con,kind,row['officer_id'])
    # Never substitute an unavailable recipient. Configuration exposes its cause.
    if not eligible['eligible']:return
    if kind=='violation_report':
        report=con.execute('SELECT *FROM violation_reports WHERE id=?',(object_id,)).fetchone()
        if not report or not _appeal_candidate(con,report):return
    else:
        task=con.execute('SELECT *FROM operational_tasks WHERE id=?',(object_id,)).fetchone()
        if not task or task['status']in TERMINAL or task['assigned_officer_id']:return
        if kind=='nazk_check':
            check=con.execute('SELECT responsible_officer_id,responsible_officer_name FROM supplier_nazk_checks WHERE id=?',
                 (int(_loads(task['source_context']).get('nazk_check_id')or 0),)).fetchone()
            if not check or check[0]or str(check[1]or '').strip():return
    _apply_default_assignment(con,kind,object_id,int(row['officer_id']),'PQM: розподіл за замовчуванням',row['revision'])


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _loads(value):
    try:
        return json.loads(value or "{}")
    except (TypeError, json.JSONDecodeError):
        return {}


def _digits(value):
    return re.sub(r"\D", "", str(value or ""))


def _supplier_name(con, code):
    row = con.execute("""SELECT COALESCE(NULLIF(e.full_name,''),NULLIF(e.short_name,''),
      (SELECT s.supplier_name FROM submissions s WHERE DIGITS(s.supplier_code)=? ORDER BY s.date_published DESC LIMIT 1),'')
      FROM supplier_edr_profiles e WHERE DIGITS(e.supplier_code)=?""", (code, code)).fetchone()
    if row and row[0]: return row[0]
    row = con.execute("SELECT supplier_name FROM submissions WHERE DIGITS(supplier_code)=? ORDER BY date_published DESC LIMIT 1", (code,)).fetchone()
    return row[0] if row else ""


def _supplier_name_map(con, literal_code=False):
    key = (lambda value: str(value or "")) if literal_code else _digits
    names = {}
    for row in con.execute("""SELECT supplier_code,supplier_name FROM submissions
      WHERE COALESCE(supplier_name,'')<>'' ORDER BY date_published DESC"""):
        code = key(row[0])
        if code and code not in names:
            names[code] = row[1]
    for row in con.execute("SELECT supplier_code,full_name,short_name FROM supplier_edr_profiles"):
        code = key(row[0])
        edr_name = row[1] or row[2]
        if code and edr_name:
            names[code] = edr_name
    return names


def _active_applications(con, code):
    return [dict(row) for row in con.execute("""SELECT DISTINCT s.id,s.framework_id,s.date_published,
      COALESCE(NULLIF(f.pretty_id,''),f.id) framework_pretty_id,f.dk_code,f.title framework_title
      FROM submissions s JOIN qualifications q ON q.submission_id=s.id
      LEFT JOIN frameworks f ON f.id=s.framework_id
      WHERE DIGITS(s.supplier_code)=? AND LOWER(COALESCE(q.status,''))='active'
      ORDER BY s.date_published DESC,s.id""", (code,))]


def _v329__active_application_map(con, literal_code=False):
    key = (lambda value: str(value or "")) if literal_code else _digits
    """Load the same current active qualifications used by the supplier registry.

    Historical qualification rows are deliberately insufficient: an active
    registry contract only counts while its framework/qualification period is
    still current.
    """
    grouped = {}
    identity = "LITERAL_CODE" if literal_code else "DIGITS"
    rows = con.execute(f"""SELECT DISTINCT {identity}(rc.supplier_code) supplier_code,
      s.id,s.framework_id,s.date_published,
      COALESCE(NULLIF(f.pretty_id,''),f.id) framework_pretty_id,f.dk_code,f.title framework_title
      FROM registry_contracts rc
      JOIN qualifications q ON q.id=rc.qualification_id
      JOIN submissions s ON s.id=q.submission_id
      JOIN frameworks f ON f.id=rc.framework_id
      WHERE {supplier_activity.effective_active_sql('rc','f')}
        AND {identity}(rc.supplier_code)<>''
      ORDER BY {identity}(rc.supplier_code),s.date_published DESC,s.id""")
    for row in rows:
        item = dict(row)
        code = item.pop("supplier_code")
        grouped.setdefault(code, []).append(item)
    return grouped


def _active_application_map(con,literal_code=False,supplier_codes=None):
    if nazk_v33.enabled(): return nazk_v33.active_map(con,supplier_codes)
    return _v329__active_application_map(con,literal_code=literal_code)



def _effective_active_applications(con, code):
    """Current effective qualifications for one supplier, using the shared predicate."""
    sql=f"""SELECT DISTINCT s.id,s.framework_id,s.date_published,q.id qualification_id,
      q.status qualification_status,COALESCE(NULLIF(f.pretty_id,''),f.id) framework_pretty_id,
      f.dk_code,f.title framework_title,COALESCE(fo.marketplace_url,'') marketplace_url,
      COALESCE(
        (SELECT COALESCE(NULLIF(json_extract(doc.value,'$.datePublished'),''),
                         NULLIF(json_extract(doc.value,'$.dateModified'),''))
           FROM json_each(COALESCE(rc.raw_json,'{{{{}}}}'),'$.milestones') milestone
           JOIN json_each(milestone.value,'$.documents') doc
          WHERE COALESCE(json_extract(doc.value,'$.documentType'),'')='qualificationDocuments'
          ORDER BY COALESCE(json_extract(doc.value,'$.datePublished'),
                            json_extract(doc.value,'$.dateModified')) DESC LIMIT 1),
        (SELECT NULLIF(json_extract(milestone.value,'$.dateModified'),'')
           FROM json_each(COALESCE(rc.raw_json,'{{{{}}}}'),'$.milestones') milestone
          WHERE NULLIF(json_extract(milestone.value,'$.dateModified'),'') IS NOT NULL
          ORDER BY json_extract(milestone.value,'$.dateModified') DESC LIMIT 1),
        NULLIF(json_extract(rc.raw_json,'$.date'),''),NULLIF(q.decision_date,'')
      ) qualification_event_date
      FROM registry_contracts rc
      JOIN qualifications q ON q.id=rc.qualification_id
      JOIN submissions s ON s.id=q.submission_id
      JOIN frameworks f ON f.id=rc.framework_id
      LEFT JOIN framework_officers fo ON fo.framework_id=rc.framework_id
      WHERE {{supplier_condition}} AND {supplier_activity.effective_active_sql('rc','f')}
      ORDER BY COALESCE(f.dk_code,''),COALESCE(f.title,''),s.id"""
    normalized=str(code or '') if nazk_v33.enabled() else _digits(code)
    rows=con.execute(sql.format(supplier_condition="rc.supplier_code=?"),(normalized,)).fetchall()
    exact_code_exists=bool(rows) or bool(con.execute(
        "SELECT 1 FROM registry_contracts WHERE supplier_code=? LIMIT 1",(normalized,)).fetchone())
    if not exact_code_exists and not nazk_v33.enabled():  # Legacy formatted-code compatibility only.
        rows=con.execute(sql.format(supplier_condition="DIGITS(rc.supplier_code)=?"),(normalized,)).fetchall()
    return [dict(row) for row in rows]


def reconcile_stale_nazk_tasks(con, actor="PQM task builder", supplier_codes=None, active_applications=None, literal_code=False):
    key = (lambda value: str(value or "")) if literal_code else _digits
    """Cancel non-terminal NAZK tasks whose supplier has no effective qualification."""
    allowed={key(code) for code in supplier_codes or [] if key(code)} if supplier_codes is not None else None
    if nazk_v33.enabled():
        active=active_applications if active_applications is not None else nazk_v33.active_map(con,supplier_codes)
        condition='' if supplier_codes is None else ' AND supplier_code IN ('+','.join('?' for _ in allowed)+')'
        rows=con.execute("SELECT id,supplier_code,status FROM operational_tasks WHERE task_type='nazk_check' AND status NOT IN ('completed','cancelled')"+condition,list(allowed or [])).fetchall() if allowed is None or allowed else []
        ids=[]
        for row in rows:
            if not active.get(row['supplier_code']):
                nazk_v33.transition_task(con,dict(row),'cancelled','no_active_qualifications',actor);ids.append(row['id'])
        return {'cancelled':len(ids),'task_ids':ids}
    active=active_applications if active_applications is not None else _active_application_map(con, literal_code=literal_code)
    rows=con.execute("""SELECT id,supplier_code,status FROM operational_tasks
      WHERE task_type='nazk_check' AND status NOT IN ('completed','cancelled')""").fetchall()
    stamp=now_iso(); cancelled=[]
    for row in rows:
        code=key(row["supplier_code"])
        if (allowed is not None and code not in allowed) or active.get(code): continue
        cursor=con.execute("""UPDATE operational_tasks SET status='cancelled',resolution_code='no_active_qualifications',
          resolution_text='Відсутні активні кваліфікації',resolved_at=?,resolved_by=?,updated_at=?,version=version+1
          WHERE id=? AND status NOT IN ('completed','cancelled')""",(stamp,actor,stamp,row["id"]))
        if cursor.rowcount:
            _event(con,row["id"],"cancelled_no_active_qualifications",actor,row["status"],"cancelled",
                   {"reason_code":"no_active_qualifications","effective_active_count":0})
            cancelled.append(row["id"])
    return {"cancelled":len(cancelled),"task_ids":cancelled}


def reconcile_stale_nazk_tasks_after_prozorro_sync(con, sync_result, actor="PQM successful Prozorro sync"):
    """Cancel stale NAZK work only when the qualification refresh was complete.

    This path intentionally does not reconcile NAZK checks or materialize tasks;
    it uses only persisted qualification facts and cannot fetch either registry.
    """
    if not isinstance(sync_result, dict):
        return {"skipped": "invalid_sync_result", "cancelled": 0, "task_ids": []}
    frameworks = sync_result.get("frameworks")
    completed = sync_result.get("completed")
    if (sync_result.get("status") in {"failed", "partial"} or
            sync_result.get("errors") or sync_result.get("officer_assignments_error") or
            type(frameworks) is not int or frameworks <= 0 or type(completed) is not int or
            completed != frameworks):
        return {"skipped": "sync_not_complete", "cancelled": 0, "task_ids": []}
    result = reconcile_stale_nazk_tasks(con, actor)
    return {"skipped": None, **result}


def _v329_reconcile_irrelevant_nazk_managers(con, actor="PQM task builder", supplier_codes=None, literal_code=False):
    key = (lambda value: str(value or "")) if literal_code else _digits
    """Cancel active NAZK work when its historical person is no longer current."""
    identity = "LITERAL_CODE" if literal_code else "DIGITS"
    allowed={key(code) for code in supplier_codes or [] if key(code)} if supplier_codes is not None else None
    rows=con.execute(f"""SELECT t.id,t.supplier_code,t.status,t.source_context,c.manager_id,c.manager_name,
      sm.id current_manager_id,sm.manager_name current_manager_name
      FROM operational_tasks t
      LEFT JOIN supplier_nazk_checks c ON c.id=CAST(json_extract(t.source_context,'$.nazk_check_id') AS INTEGER)
      LEFT JOIN supplier_managers sm ON {identity}(sm.supplier_code)={identity}(t.supplier_code) AND sm.is_current=1
      WHERE t.task_type='nazk_check' AND t.status NOT IN ('completed','cancelled')""").fetchall()
    stamp=now_iso(); cancelled=[]
    for row in rows:
        code=key(row["supplier_code"])
        if allowed is not None and code not in allowed: continue
        same=(row["manager_id"] is not None and row["current_manager_id"]==row["manager_id"])
        if row["manager_id"] is None:
            same=bool(row["current_manager_name"] and con.execute(
                "SELECT NORMALIZE_NAME(?)=NORMALIZE_NAME(?)",(row["manager_name"],row["current_manager_name"])).fetchone()[0])
        if same: continue
        cursor=con.execute("""UPDATE operational_tasks SET status='cancelled',resolution_code='manager_changed',
          resolution_text='Скасовано — зникла підстава для виключення. Особа, щодо якої виявлено НАЗК, більше не є поточним керівником постачальника.',resolved_at=?,resolved_by=?,updated_at=?,version=version+1
          WHERE id=? AND status NOT IN ('completed','cancelled')""",(stamp,actor,stamp,row["id"]))
        if cursor.rowcount:
            _event(con,row["id"],"cancelled_manager_changed",actor,row["status"],"cancelled",
                   {"reason_code":"manager_changed","task_person":row["manager_name"],"current_manager":row["current_manager_name"]})
            cancelled.append(row["id"])
    return {"cancelled":len(cancelled),"task_ids":cancelled}


def reconcile_irrelevant_nazk_managers(con,actor='PQM task builder',supplier_codes=None,literal_code=False):
    if not nazk_v33.enabled(): return _v329_reconcile_irrelevant_nazk_managers(con,actor,supplier_codes,literal_code)
    codes=supplier_codes if supplier_codes is not None else [r[0] for r in con.execute("SELECT DISTINCT supplier_code FROM operational_tasks WHERE task_type='nazk_check' AND status NOT IN ('completed','cancelled')")]
    ids=[]
    for code in codes:
        current=nazk_v33.manager(con,code)
        rows=con.execute("SELECT t.id,t.status,c.manager_id,c.manager_name,c.person_tax_id FROM operational_tasks t LEFT JOIN supplier_nazk_checks c ON c.id=CAST(json_extract(t.source_context,'$.nazk_check_id') AS INTEGER) WHERE t.supplier_code=? AND t.task_type='nazk_check' AND t.status NOT IN ('completed','cancelled')",(code,))
        for row in rows:
            if not nazk_v33.same_person(dict(row),current,con):
                nazk_v33.transition_task(con,dict(row),'cancelled','manager_changed',actor);ids.append(row['id'])
    return {'cancelled':len(ids),'task_ids':ids}



def _event(con, task_id, kind, actor="PQM task builder", old=None, new=None, metadata=None):
    metadata=dict(metadata or {})
    if nazk_evidence.operation_id():metadata['operation_id']=nazk_evidence.operation_id()
    con.execute("INSERT INTO operational_task_events(task_id,event_type,created_at,actor,old_value,new_value,metadata) VALUES (?,?,?,?,?,?,?)",
                (task_id, kind, now_iso(), actor, old, new, _json(metadata or {})))


@nazk_evidence.correlated
def _create(con, key, task_type, code, priority, source, document, status="new", supplier_name=""):
    existing = con.execute("SELECT id FROM operational_tasks WHERE task_key=?", (key,)).fetchone()
    if existing: return existing[0], False
    if task_type in {'nazk_check', 'amcu_exclusion'}:
        import supplier_manual_classification as classification
        if classification.excluded_from_work(con, code):
            raise ValueError('Неіснуючі / тестові: створення нових операційних завдань недоступне')
    task_id = uuid.uuid4().hex; stamp = now_iso()
    con.execute("""INSERT INTO operational_tasks(id,task_key,task_type,supplier_code,supplier_name_snapshot,
      status,priority,created_at,updated_at,source_context,document_context)
      VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
      (task_id,key,task_type,code,supplier_name or _supplier_name(con,code),status,priority,stamp,stamp,_json(source),_json(document)))
    _event(con, task_id, "created", metadata={"trigger_reason": source.get("trigger_reason")})
    if task_type=="nazk_check":
        check_id=int(source.get("nazk_check_id") or 0)
        if not check_id: raise ValueError("НАЗК-задачу не пов’язано з canonical check")
        con.executemany("INSERT OR IGNORE INTO supplier_nazk_check_channels(check_id,channel) VALUES (?,?)",
                        [(check_id,"supplier"),(check_id,"nazk")])
    creation_default(con,task_type,task_id)
    return task_id, True


def _v329_materialize_nazk_tasks(con, actor="PQM task builder", *, supplier_codes=None,
                           active_applications=None, supplier_names=None, literal_code=False):
    code_key = (lambda value: str(value or "")) if literal_code else _digits
    """Create only NAZK operational tasks from existing supplier-level checks."""
    # Reader runs inside a supplier savepoint; init_db already migrated these
    # tables. executescript in migrate would implicitly commit that savepoint.
    if not literal_code: migrate(con)
    identity = "LITERAL_CODE" if literal_code else "DIGITS"
    allowed={code_key(code) for code in supplier_codes or [] if code_key(code)} if supplier_codes is not None else None
    active_applications = active_applications if active_applications is not None else _active_application_map(con, literal_code=literal_code)
    supplier_names = supplier_names if supplier_names is not None else _supplier_name_map(con, literal_code=literal_code)
    counts={"created":0,"existing":0,"completed":0,"nazk":0}
    checks=[dict(r) for r in con.execute(f"""SELECT c.*,GROUP_CONCAT(m.nazk_source_id) source_ids
      FROM supplier_nazk_checks c
      JOIN supplier_managers sm ON {identity}(sm.supplier_code)={identity}(c.supplier_code) AND sm.is_current=1
        AND ((c.manager_id IS NOT NULL AND c.manager_id=sm.id)
          OR (c.manager_id IS NULL AND NORMALIZE_NAME(c.manager_name)=sm.normalized_name))
      LEFT JOIN supplier_nazk_check_matches m ON m.check_id=c.id
      GROUP BY c.id ORDER BY c.id""")]
    for check in checks:
        code=code_key(check["supplier_code"])
        if allowed is not None and code not in allowed: continue
        apps=active_applications.get(code, [])
        # Imported waiting history without a verified registry cycle is audit
        # evidence, not permission to manufacture another request/task.
        if str(check.get('legacy_key') or '').startswith('web_nazk_history:v1:') and not check.get('source_ids'):
            continue
        if check.get("result")=="refuted":
            for task in con.execute("""SELECT id FROM operational_tasks WHERE task_type='nazk_check'
              AND supplier_code=? AND status NOT IN ('completed','cancelled')
              AND CAST(json_extract(source_context,'$.nazk_check_id') AS INTEGER)=?""",(code,check["id"])):
                con.execute("UPDATE operational_tasks SET status='completed',resolution_code='nazk_refuted',resolved_at=?,updated_at=?,version=version+1 WHERE id=?",(now_iso(),now_iso(),task["id"])); _event(con,task["id"],"nazk_refuted",actor)
                counts["completed"]+=1
            continue
        actionable=check["workflow_status"] in {"needs_review","waiting_response"} or check.get("result")=="confirmed"
        if not actionable or not apps: continue
        import supplier_manual_classification as classification
        if classification.excluded_from_work(con, code): continue
        record_key=(check.get("source_ids") or str(check["id"])).split(",")[0]
        key=f"nazk_check:{code}:{check['manager_id'] or check['manager_name']}:{record_key}"
        existing_cycle=con.execute("""SELECT task_key FROM operational_tasks WHERE task_type='nazk_check'
          AND supplier_code=? AND CAST(json_extract(source_context,'$.nazk_check_id') AS INTEGER)=?
          AND status NOT IN ('completed','cancelled') ORDER BY created_at,id LIMIT 1""",(code,check['id'])).fetchone()
        if existing_cycle:
            key=existing_cycle['task_key']
        elif not check.get('source_ids') and con.execute("""SELECT 1 FROM operational_tasks
          WHERE task_type='nazk_check' AND supplier_code=?
          AND CAST(json_extract(source_context,'$.nazk_check_id') AS INTEGER)=?
          AND resolution_code='nazk_record_no_longer_present'""",(code,check['id'])).fetchone():
            continue
        status="awaiting_response" if check["workflow_status"]=="waiting_response" else "in_progress"
        source={"source_type":"nazk_registry","supplier_code":code,"person_name":check["manager_name"],"nazk_check_id":check["id"],"nazk_record_ids":(check.get("source_ids") or "").split(",") if check.get("source_ids") else [],"detected_at":now_iso(),"active_application_ids":[x["id"] for x in apps],"active_application_count":len(apps),"trigger_reason":"person_match_requires_verification"}
        document={"document_type":"supplier_exclusion","legal_basis":"пп. 3 п. 40","supplier":{"code":code,"name":supplier_names.get(code,"")},"officer":{},"protocol":{"number":"","date":""},"nazk":{"person_name":check["manager_name"],"check_id":check["id"]}}
        _,created=_create(con,key,"nazk_check",code,"critical" if check.get("result")=="confirmed" else "high",source,document,status,supplier_name=supplier_names.get(code,""))
        counts["created" if created else "existing"]+=1; counts["nazk"]+=1
    return counts


def materialize_nazk_tasks(con,actor='PQM task builder',*,supplier_codes=None,active_applications=None,supplier_names=None,literal_code=False):
    if nazk_v33.enabled(): return nazk_v33.reconcile_many(con,supplier_codes,actor,materialize=True)
    return _v329_materialize_nazk_tasks(con,actor,supplier_codes=supplier_codes,active_applications=active_applications,supplier_names=supplier_names,literal_code=literal_code)



def reconcile_duplicate_nazk_tasks(con, task_ids, actor="PQM NАЗК safe correction", *, apply=False):
    """Cancel only explicitly selected redundant cycles covered by another factual check."""
    import nazk_workflow
    result = {"mode": "apply" if apply else "dry-run", "selected": len(set(task_ids)),
              "proposed": 0, "changed": 0, "skipped": 0, "items": []}
    for task_id in dict.fromkeys(task_ids):
        task = con.execute("SELECT * FROM operational_tasks WHERE id=? AND task_type='nazk_check'", (task_id,)).fetchone()
        if not task:
            result["skipped"] += 1
            continue
        source = _loads(task["source_context"])
        check_id = int(source.get("nazk_check_id") or 0)
        check = con.execute("SELECT * FROM supplier_nazk_checks WHERE id=?", (check_id,)).fetchone()
        manager = con.execute("""SELECT * FROM supplier_managers WHERE supplier_code=? AND is_current=1
          ORDER BY id DESC LIMIT 1""", (task["supplier_code"],)).fetchone()
        if not check or not manager or not (
            (check["manager_id"] is not None and int(check["manager_id"]) == int(manager["id"])) or
            (check["manager_id"] is None and nazk_workflow.normalize_name(check["manager_name"]) ==
             nazk_workflow.normalize_name(manager["manager_name"]))
        ):
            result["skipped"] += 1
            continue
        matches = nazk_workflow.registry_matches(con, manager["manager_name"])
        checks = [dict(row) for row in con.execute("""SELECT c.*,GROUP_CONCAT(cm.nazk_source_id) source_ids
          FROM supplier_nazk_checks c LEFT JOIN supplier_nazk_check_matches cm ON cm.check_id=c.id
          WHERE c.supplier_code=? AND (c.manager_id=? OR
            (c.manager_id IS NULL AND NORMALIZE_NAME(c.manager_name)=?))
          GROUP BY c.id""", (task["supplier_code"], manager["id"],
                              nazk_workflow.normalize_name(manager["manager_name"]))).fetchall()]
        covering = nazk_workflow.find_covering_factual_check(checks, matches, exclude_check_id=check_id)
        if not covering:
            result["skipped"] += 1
            result["items"].append({"task_id": task_id, "supplier_code": task["supplier_code"],
                                    "transition": "unchanged", "reason": "no_covering_factual_check"})
            continue
        if task["resolution_code"] == "duplicate_cycle_existing_factual":
            result["skipped"] += 1
            continue
        if not apply:
            result["proposed"] += 1
            result["items"].append({"task_id": task_id, "supplier_code": task["supplier_code"],
                                    "transition": "cancelled", "covering_check_id": covering["check_id"]})
            continue
        stamp = now_iso()
        old_status, old_resolution = task["status"], task["resolution_code"]
        source["duplicate_cycle_provenance"] = covering
        metadata = _loads(task["metadata"])
        metadata["duplicate_cycle_provenance"] = covering
        con.execute("""UPDATE operational_tasks SET status='cancelled',resolution_code=?,resolution_text=?,
          source_context=?,metadata=?,resolved_at=?,resolved_by=?,updated_at=?,version=version+1 WHERE id=?""",
          ("duplicate_cycle_existing_factual",
           "Скасовано — цей самий факт НАЗК уже має канонічний фактичний результат.",
           _json(source), _json(metadata), stamp, actor, stamp, task_id))
        _event(con, task_id, "duplicate_cycle_reconciled_to_existing_factual", actor,
               f"{old_status}:{old_resolution}", "cancelled:duplicate_cycle_existing_factual",
               {"covering_factual_check": covering, "redundant_check_id": check_id})
        nazk_workflow.archive_duplicate_nazk_checks(con, [check_id], covering, actor=actor, timestamp=stamp)
        result["changed"] += 1
        result["items"].append({"task_id": task_id, "supplier_code": task["supplier_code"],
                                "transition": "cancelled", "covering_check_id": covering["check_id"]})
    return result


def _link_apps(con, task_id, applications, relation="active_application"):
    con.executemany("INSERT OR IGNORE INTO operational_task_applications VALUES (?,?,?)",
                    [(task_id,item["id"],relation) for item in applications])


def _snapshot_amcu_target_qualifications(con, task_id, actor="PQM task builder"):
    """Append the exact effective qualifications targeted by an AMKU task."""
    task=con.execute("SELECT supplier_code,status FROM operational_tasks WHERE id=? AND task_type='amcu_exclusion'",
                     (task_id,)).fetchone()
    if not task: raise ValueError("Задачу АМКУ не знайдено")
    rows=con.execute(f"""SELECT DISTINCT q.id qualification_id,rc.id registry_contract_id
      FROM operational_task_applications a
      JOIN qualifications q ON q.submission_id=a.application_id
      JOIN registry_contracts rc ON rc.qualification_id=q.id
      JOIN frameworks f ON f.id=rc.framework_id
      WHERE a.task_id=? AND DIGITS(rc.supplier_code)=DIGITS(?)
        AND {supplier_activity.effective_active_sql('rc','f')}
      ORDER BY q.id,rc.id""",(task_id,task["supplier_code"])).fetchall()
    stamp=now_iso(); inserted=[]
    for row in rows:
        cursor=con.execute("""INSERT OR IGNORE INTO operational_task_qualifications
          (task_id,qualification_id,registry_contract_id,relation_type,linked_at)
          VALUES (?,?,?,'targeted_exclusion',?)""",
          (task_id,row["qualification_id"],row["registry_contract_id"],stamp))
        if cursor.rowcount:
            inserted.append({"qualification_id":row["qualification_id"],
                             "registry_contract_id":row["registry_contract_id"]})
    if inserted:
        _event(con,task_id,"amcu_qualifications_linked",actor,metadata={"links":inserted})
    linked=con.execute("""SELECT COUNT(*) FROM operational_task_qualifications
      WHERE task_id=? AND relation_type='targeted_exclusion'""",(task_id,)).fetchone()[0]
    return {"linked":linked,"inserted":len(inserted),"items":inserted}


def _termination_event_key(profile):
    """Stable identity of one observed termination fact; blanks never invent a new cycle."""
    parts=[str(profile.get(key) or '').strip() for key in
           ('termination_record_date','termination_record_number','termination_decision_details')]
    basis='|'.join(parts) or str(profile.get('edr_status') or '').strip().casefold()
    import hashlib
    return hashlib.sha256(basis.encode('utf-8')).hexdigest()[:20]


def _termination_profile(con, code):
    row=con.execute("SELECT * FROM supplier_edr_profiles WHERE DIGITS(supplier_code)=?",(_digits(code),)).fetchone()
    return dict(row) if row else {}


def termination_candidate(con, code):
    """Read-only canonical eligibility and duplicate explanation for one supplier."""
    code=_digits(code); profile=_termination_profile(con,code); qualifications=_effective_active_applications(con,code)
    raw_status=str(profile.get('edr_status') or '').strip()
    try: status=edr_sync_v2.canonical_edr_status(raw_status)
    except ValueError: status=raw_status  # Unknown legacy data is visible, never eligible.
    terminated=status.casefold() in {'припинено','terminated'}
    event_key=_termination_event_key(profile) if terminated else ''
    active=con.execute("""SELECT id,status FROM operational_tasks
      WHERE task_type='termination_exclusion' AND DIGITS(supplier_code)=?
        AND json_extract(source_context,'$.termination_event_key')=?
        AND status NOT IN ('completed','cancelled') LIMIT 1""",(code,event_key)).fetchone() if event_key else None
    completed=con.execute("""SELECT id,status FROM operational_tasks
      WHERE task_type='termination_exclusion' AND DIGITS(supplier_code)=?
        AND json_extract(source_context,'$.termination_event_key')=?
        AND status='completed' LIMIT 1""",(code,event_key)).fetchone() if event_key else None
    if not terminated: reason='no_longer_eligible'
    elif not qualifications: reason='no_active_qualifications'
    elif active: reason='active_duplicate'
    elif completed: reason='completed_cycle'
    else: reason='eligible'
    return {'supplier_code':code,'eligible':reason=='eligible','reason':reason,
      'edr_status':status,'termination_event_key':event_key,'profile':profile,
      'qualifications':qualifications,'duplicate_task_id':(active or completed)['id'] if active or completed else ''}


def preview_termination_exclusions(con, supplier_codes):
    migrate(con)
    ordered=[]; seen=set()
    for raw in supplier_codes or []:
        code=_digits(raw)
        if code and code not in seen: seen.add(code); ordered.append(code)
    items=[termination_candidate(con,code) for code in ordered]
    reason_labels={'eligible':'Відповідає умовам','no_active_qualifications':'Немає активних кваліфікацій',
      'active_duplicate':'Задача на виключення вже існує','completed_cycle':'Цей факт припинення вже опрацьовано',
      'no_longer_eligible':'Статус ЄДР: не Припинено'}
    public=[]
    for item in items:
        reasons=[]
        if item['eligible']:
            reasons.append(reason_labels['eligible'])
        else:
            if item['edr_status'].casefold() not in {'припинено','terminated'}:
                reasons.append(reason_labels['no_longer_eligible'])
            if not item['qualifications']:
                reasons.append(reason_labels['no_active_qualifications'])
            if item['reason'] in {'active_duplicate','completed_cycle'}:
                reasons.append(reason_labels[item['reason']])
        public.append({'supplier_code':item['supplier_code'],'supplier_name':_supplier_name(con,item['supplier_code']),
          'eligible':item['eligible'],'reason':item['reason'],'reason_label':reason_labels[item['reason']],
          'reasons':reasons,'active_qualifications':len(item['qualifications']),
          'duplicate_task_id':item['duplicate_task_id']})
    eligible=sum(item['eligible'] for item in items)
    return {'selected':len(items),'eligible':eligible,'to_create':eligible,'skipped':len(items)-eligible,'items':public}


def create_termination_exclusions(con, supplier_codes, actor):
    """Explicit confirmed materialization; no refresh/sync caller invokes this function."""
    migrate(con); result={'created':0,'skipped':0,'task_ids':[],'items':[]}
    for raw in dict.fromkeys(_digits(value) for value in supplier_codes or []):
        if not raw: continue
        candidate=termination_candidate(con,raw)
        if not candidate['eligible']:
            result['skipped']+=1; result['items'].append({'supplier_code':raw,'created':False,'reason':candidate['reason']}); continue
        profile=candidate['profile']; semantics=supplier_code_semantics(raw); stamp=now_iso()
        supplier={'internal_id':raw,'code':raw,'type':semantics['entity_type'],
          'code_label':semantics['code_label'],'name':_supplier_name(con,raw),
          'full_name':str(profile.get('full_name') or ''),'short_name':str(profile.get('short_name') or '')}
        termination={'status':str(profile.get('edr_status') or ''),
          'details':str(profile.get('termination_decision_details') or ''),
          'record_date':str(profile.get('termination_record_date') or ''),
          'record_number':str(profile.get('termination_record_number') or '')}
        source={'source_type':'edr_termination','trigger_reason':'supplier_terminated_with_active_qualifications',
          'termination_event_key':candidate['termination_event_key'],'supplier':supplier,
          'termination':termination,'snapshot_created_at':stamp,
          'active_qualification_count':len(candidate['qualifications']),
          'affected_qualifications':[{key:item.get(key) for key in ('qualification_id','framework_id',
            'framework_pretty_id','dk_code','framework_title','qualification_status','qualification_event_date')}
            for item in candidate['qualifications']]}
        document={'document_type':'termination_exclusion_protocol','supplier':supplier,
          'termination':termination,'protocol':{'number':'','date':''},'officer':{}}
        key=f"termination_exclusion:{raw}:{candidate['termination_event_key']}"
        task_id,created=_create(con,key,'termination_exclusion',raw,'high',source,document,
          supplier_name=supplier['name'])
        if not created:
            result['skipped']+=1; result['items'].append({'supplier_code':raw,'created':False,'reason':'active_duplicate'}); continue
        officer=con.execute("SELECT id,full_name FROM authorized_officers WHERE active=1 AND CASEFOLD(full_name)=CASEFOLD(?) LIMIT 1",(actor,)).fetchone()
        if officer:
            con.execute("UPDATE operational_tasks SET assigned_officer_id=? WHERE id=?",(officer['id'],task_id))
            source['responsible_officer']={'id':officer['id'],'full_name':officer['full_name']}
            con.execute("UPDATE operational_tasks SET source_context=? WHERE id=?",(_json(source),task_id))
        for qualification in candidate['qualifications']:
            registry=con.execute(f"""SELECT rc.id FROM registry_contracts rc JOIN frameworks f ON f.id=rc.framework_id
              WHERE rc.qualification_id=? AND DIGITS(rc.supplier_code)=? AND {supplier_activity.effective_active_sql('rc','f')}
              ORDER BY rc.id LIMIT 1""",(qualification['qualification_id'],raw)).fetchone()
            if not registry: continue
            con.execute("""INSERT OR IGNORE INTO operational_task_qualifications
              (task_id,qualification_id,registry_contract_id,relation_type,linked_at)
              VALUES (?,?,?,'targeted_exclusion',?)""",(task_id,qualification['qualification_id'],registry[0],stamp))
            con.execute("""INSERT OR IGNORE INTO operational_task_qualification_decisions
              (task_id,qualification_id,registry_contract_id,updated_at,updated_by) VALUES (?,?,?,?,?)""",
              (task_id,qualification['qualification_id'],registry[0],stamp,actor))
        _event(con,task_id,'termination_evidence_snapshotted',actor,metadata={
          'termination_event_key':candidate['termination_event_key'],
          'qualification_ids':[item['qualification_id'] for item in candidate['qualifications']]})
        result['created']+=1; result['task_ids'].append(task_id)
        result['items'].append({'supplier_code':raw,'created':True,'task_id':task_id})
    return result


def amcu_decision_cycle_covered(con, supplier_code, decision_ids, active_application_ids=()):
    """Require both current AMKU facts and active applications in a prior executed cycle."""
    expected={str(value) for value in decision_ids if str(value)}
    if not expected: return False
    covered={str(row[0]) for row in con.execute("""SELECT DISTINCT d.amcu_decision_id
      FROM operational_task_amcu_decisions d JOIN operational_tasks t ON t.id=d.task_id
      WHERE t.task_type='amcu_exclusion' AND DIGITS(t.supplier_code)=DIGITS(?)
        AND t.status='completed' AND t.resolution_code='amcu_excluded'""",(supplier_code,))}
    if not expected.issubset(covered):
        return False
    active_ids={str(value) for value in active_application_ids if str(value)}
    if not active_ids:
        return True
    linked={str(row[0]) for row in con.execute("""SELECT DISTINCT a.application_id
      FROM operational_task_applications a JOIN operational_tasks t ON t.id=a.task_id
      WHERE t.task_type='amcu_exclusion' AND DIGITS(t.supplier_code)=DIGITS(?)
        AND t.status='completed' AND t.resolution_code='amcu_excluded'""", (supplier_code,))}
    return active_ids.issubset(linked)


def reconcile_amcu_after_qualification_sync(con, actor="PQM Prozorro qualification sync"):
    """Confirm reviewed AMKU tasks from their immutable qualification links."""
    migrate(con)
    result={"checked":0,"completed":0,"unchanged":0,"task_ids":[]}
    tasks=con.execute("""SELECT id,supplier_code,status FROM operational_tasks
      WHERE task_type='amcu_exclusion' AND status='awaiting_sync' ORDER BY created_at,id""").fetchall()
    for task in tasks:
        result["checked"]+=1
        links=[dict(row) for row in con.execute(f"""SELECT l.qualification_id,l.registry_contract_id,
          CASE WHEN {supplier_activity.effective_active_sql('rc','f')} THEN 1 ELSE 0 END effective_active
          FROM operational_task_qualifications l
          LEFT JOIN registry_contracts rc ON rc.id=l.registry_contract_id
          LEFT JOIN frameworks f ON f.id=rc.framework_id
          WHERE l.task_id=? AND l.relation_type='targeted_exclusion'
          ORDER BY l.qualification_id,l.registry_contract_id""",(task["id"],)).fetchall()]
        if not links or any(link["effective_active"] for link in links):
            result["unchanged"]+=1
            continue
        supplier_active=len(_effective_active_applications(con,task["supplier_code"]))
        stamp=now_iso()
        cursor=con.execute("""UPDATE operational_tasks SET status='completed',resolution_code='amcu_excluded',
          resolution_text='Виключення всіх пов’язаних кваліфікацій підтверджено даними Prozorro',
          resolved_at=?,resolved_by=?,updated_at=?,version=version+1
          WHERE id=? AND status='awaiting_sync'""",(stamp,actor,stamp,task["id"]))
        if not cursor.rowcount:
            result["unchanged"]+=1
            continue
        _event(con,task["id"],"amcu_exclusion_confirmed_by_sync",actor,"awaiting_sync","completed",{
          "qualification_ids":[link["qualification_id"] for link in links],
          "registry_contract_ids":[link["registry_contract_id"] for link in links],
          "supplier_effective_active_count":supplier_active,
          "supplier_activity":"active" if supplier_active else "inactive",
          "canonical_predicate":"supplier_activity.effective_active_sql"})
        result["completed"]+=1;result["task_ids"].append(task["id"])
    return result


def reconcile_termination_after_qualification_sync(con, actor="PQM Prozorro qualification sync"):
    """Complete reviewed termination tasks only after every snapshotted exclusion is inactive."""
    migrate(con); result={"checked":0,"completed":0,"unchanged":0,"task_ids":[]}
    tasks=con.execute("""SELECT id,supplier_code FROM operational_tasks
      WHERE task_type='termination_exclusion' AND status='awaiting_sync' ORDER BY created_at,id""").fetchall()
    for task in tasks:
        result["checked"]+=1
        links=[dict(row) for row in con.execute(f"""SELECT l.qualification_id,l.registry_contract_id,
          COALESCE(d.decision,'') decision,
          CASE WHEN {supplier_activity.effective_active_sql('rc','f')} THEN 1 ELSE 0 END effective_active
          FROM operational_task_qualifications l
          LEFT JOIN operational_task_qualification_decisions d ON d.task_id=l.task_id
            AND d.qualification_id=l.qualification_id AND d.registry_contract_id=l.registry_contract_id
          LEFT JOIN registry_contracts rc ON rc.id=l.registry_contract_id
          LEFT JOIN frameworks f ON f.id=rc.framework_id WHERE l.task_id=?
          ORDER BY l.qualification_id,l.registry_contract_id""",(task["id"],))]
        excluded=[link for link in links if link["decision"]=="exclude"]
        if not excluded or any(link["effective_active"] for link in excluded):
            result["unchanged"]+=1; continue
        stamp=now_iso(); supplier_active=len(_effective_active_applications(con,task["supplier_code"]))
        cursor=con.execute("""UPDATE operational_tasks SET status='completed',resolution_code='termination_excluded',
          resolution_text='Виключення визначених кваліфікацій підтверджено даними Prozorro',
          resolved_at=?,resolved_by=?,updated_at=?,version=version+1 WHERE id=? AND status='awaiting_sync'""",
          (stamp,actor,stamp,task["id"]))
        if not cursor.rowcount:result["unchanged"]+=1;continue
        _event(con,task["id"],"termination_exclusion_confirmed_by_sync",actor,"awaiting_sync","completed",{
          "qualification_ids":[link["qualification_id"] for link in excluded],
          "supplier_effective_active_count":supplier_active,
          "supplier_activity":"active" if supplier_active else "inactive",
          "canonical_predicate":"supplier_activity.effective_active_sql"})
        result["completed"]+=1;result["task_ids"].append(task["id"])
    return result


def _warning_date(value):
    text = str(value or "")[:10]
    try: return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError: return None


def subtract_calendar_months(value, months_back):
    index = value.year * 12 + value.month - 1 - months_back
    year, month = divmod(index, 12)
    month += 1
    return date(year, month, min(value.day, calendar.monthrange(year, month)[1]))


def _warning_events(rows, moment=None):
    """Return the one current rolling-window threshold, if any."""
    today = moment or date.today()
    parsed = [(row, _warning_date(row.get("decision_date"))) for row in rows]
    parsed = [(row, day) for row,day in parsed if day and day <= today]
    parsed.sort(key=lambda pair: (pair[1], pair[0]["id"]))
    one_month=[pair for pair in parsed if subtract_calendar_months(today,1) <= pair[1] <= today]
    three_months=[pair for pair in parsed if subtract_calendar_months(today,3) <= pair[1] <= today]
    if len(one_month) >= 3:
        selected=one_month[-3:]
        return [("3_in_1_rolling_month",selected[-1][0],selected[-1][1],selected)]
    if len(three_months) >= 5:
        selected=three_months[-5:]
        return [("5_in_3_rolling_months",selected[-1][0],selected[-1][1],selected)]
    return []


def _next_warning_event(rows, used_ids=(), moment=None):
    available = [row for row in rows if row["id"] not in set(used_ids)]
    events = _warning_events(available, moment)
    return events[0] if events else None


def build(con, actor="PQM task builder", *, include_nazk=False):
    """Generic materialization is NAZK-free unless explicitly opted in."""
    migrate(con); counts={"created":0,"existing":0,"completed":0,"amcu":0,"nazk":0,"warning":0}
    active_applications = _active_application_map(con)
    if include_nazk:
        counts["completed"] += reconcile_stale_nazk_tasks(
            con, actor, active_applications=active_applications)["cancelled"]
        counts["completed"] += reconcile_irrelevant_nazk_managers(con, actor)["cancelled"]
    supplier_names = _supplier_name_map(con)
    amcu_decisions = {}
    for row in con.execute("SELECT * FROM amcu_registry ORDER BY decision_date,row_key"):
        item = dict(row)
        amcu_decisions.setdefault(_digits(item.get("offender_code")), []).append(item)
    # AMCU: one active task per supplier; decisions and applications remain canonical links.
    codes={_digits(row[0]) for row in con.execute(
        "SELECT DISTINCT offender_code FROM amcu_registry WHERE COALESCE(offender_code,'')<>''")}
    codes.intersection_update(active_applications)
    stamp = now_iso()
    for stale in con.execute("""SELECT id,supplier_code FROM operational_tasks
      WHERE task_type='amcu_exclusion' AND status NOT IN ('completed','cancelled')""").fetchall():
        current_status=con.execute("SELECT status FROM operational_tasks WHERE id=?",(stale["id"],)).fetchone()[0]
        if current_status=='awaiting_sync':
            continue
        if _digits(stale["supplier_code"]) in codes:
            continue
        con.execute("""UPDATE operational_tasks SET status='cancelled',resolution_code='no_active_qualifications',
          resolution_text='Постачальник не має поточних активних кваліфікацій',resolved_at=?,
          resolved_by=?,updated_at=?,version=version+1 WHERE id=?""",
          (stamp,actor,stamp,stale["id"]))
        _event(con,stale["id"],"cancelled_no_active_qualifications",actor,
               "active","cancelled",{"canonical_source":"supplier_activity.effective_active_sql"})
        counts["completed"] += 1
    for code in filter(None,codes):
        apps=active_applications.get(code, [])
        active=con.execute("SELECT id,status FROM operational_tasks WHERE task_type='amcu_exclusion' AND supplier_code=? AND status NOT IN ('completed','cancelled')",(code,)).fetchone()
        if not apps: continue
        import supplier_manual_classification as classification
        if not active and classification.excluded_from_work(con, code): continue
        decisions=amcu_decisions.get(code, [])
        decision_ids={x["row_key"] for x in decisions}
        if amcu_decision_cycle_covered(con,code,decision_ids,(x['id'] for x in apps)) and not active:
            continue
        base_key=f"amcu_exclusion:{code}"
        prior=con.execute("SELECT status FROM operational_tasks WHERE task_key=?",(base_key,)).fetchone()
        key=(f"{base_key}:{apps[0]['id']}" if prior and prior["status"] in TERMINAL else base_key)
        source={"source_type":"amcu_registry","supplier_code":code,"detected_at":now_iso(),"active_application_ids":[x["id"] for x in apps],"active_application_count":len(apps),"amcu_decision_ids":[x["row_key"] for x in decisions],"trigger_reason":"supplier_in_amcu_registry_with_active_applications"}
        document={"document_type":"supplier_exclusion","legal_basis":"пп. 7 п. 40","supplier":{"code":code,"name":supplier_names.get(code,"")},"officer":{},"protocol":{"number":"","date":""},"amcu_decisions":[]}
        task_id,created=_create(con,key,"amcu_exclusion",code,"high",source,document,supplier_name=supplier_names.get(code,""))
        counts["created" if created else "existing"]+=1; counts["amcu"]+=1; _link_apps(con,task_id,apps)
        if con.execute("SELECT status FROM operational_tasks WHERE id=?",(task_id,)).fetchone()[0] not in {'awaiting_sync','completed','cancelled'}:
            _snapshot_amcu_target_qualifications(con,task_id,actor)
        stamp=now_iso(); con.executemany("INSERT OR IGNORE INTO operational_task_amcu_decisions VALUES (?,?, '',?,?,?)",[(task_id,x["row_key"],stamp,stamp,actor) for x in decisions])
    if include_nazk:
        nazk_counts=materialize_nazk_tasks(con,actor,active_applications=active_applications,
                                          supplier_names=supplier_names)
        counts["created"]+=nazk_counts["created"]
        counts["existing"]+=nazk_counts["existing"]
        counts["completed"]+=nazk_counts["completed"]
        counts["nazk"]+=nazk_counts["nazk"]
    # Warning threshold: rolling calendar-month windows and immutable references.
    supplier_codes=[row[0] for row in con.execute("SELECT DISTINCT defendant_code FROM violation_reports WHERE status='satisfied' AND COALESCE(decision_date,'')<>''")]
    for raw_code in supplier_codes:
        code=_digits(raw_code); rows=[dict(r) for r in con.execute("""SELECT id,report_id,date_published,decision_date,tender_pretty_id,author_name
          FROM violation_reports WHERE DIGITS(defendant_code)=? AND status='satisfied' AND COALESCE(decision_date,'')<>'' ORDER BY decision_date,id""",(code,))]
        tasks=[dict(r) for r in con.execute("""SELECT * FROM operational_tasks
          WHERE task_type='warning_block' AND supplier_code=? ORDER BY created_at,id""",(code,))]
        task_warning_ids={task["id"]:{r[0] for r in con.execute(
            "SELECT violation_report_id FROM operational_task_warnings WHERE task_id=?",(task["id"],))}
            for task in tasks}
        current_event=(_warning_events(rows) or [None])[0]
        current_ids={r["id"] for r,_ in current_event[3]} if current_event else set()
        active_tasks=[task for task in tasks if task["status"] not in TERMINAL]
        matching_active=next((task for task in active_tasks if task_warning_ids[task["id"]]==current_ids),None)
        if matching_active:
            threshold=current_event[0]
            source=_loads(matching_active["source_context"])
            if matching_active["status"]=="new" and source.get("threshold_type")!=threshold:
                old_threshold=source.get("threshold_type") or ""
                source.update(threshold_type=threshold,rolling_window_to=date.today().isoformat(),
                              rolling_window_from=subtract_calendar_months(
                                  date.today(),1 if threshold.startswith("3_") else 3).isoformat())
                con.execute("UPDATE operational_tasks SET source_context=?,updated_at=?,version=version+1 WHERE id=?",
                            (_json(source),now_iso(),matching_active["id"]))
                _event(con,matching_active["id"],"threshold_reconciled_to_rolling",actor,
                       old_threshold,threshold,{"warning_ids":sorted(current_ids)})
            counts["existing"]+=1; counts["warning"]+=1
            continue
        # Only untouched auto-created tasks are safe to reconcile automatically.
        stamp=now_iso()
        for task in active_tasks:
            user_events=con.execute("""SELECT COUNT(*) FROM operational_task_events
              WHERE task_id=? AND event_type<>'created'""",(task["id"],)).fetchone()[0]
            if task["status"]!="new" or user_events:
                counts["existing"]+=1; counts["warning"]+=1
                matching_active=task
                break
            con.execute("""UPDATE operational_tasks SET status='cancelled',resolution_code='not_applicable',
              resolution_text='Поточний rolling-поріг попереджень не підтверджено',resolved_at=?,
              resolved_by=?,updated_at=?,version=version+1 WHERE id=?""",(stamp,actor,stamp,task["id"]))
            _event(con,task["id"],"cancelled_false_rolling_threshold",actor,"new","cancelled",
                   {"warning_ids":sorted(task_warning_ids[task["id"]])})
            counts["completed"]+=1
        if matching_active:
            continue
        used_ids=set().union(*(task_warning_ids[task["id"]] for task in tasks
                              if task["status"]=="completed")) if tasks else set()
        next_event=_next_warning_event(rows,used_ids)
        for threshold,trigger,trigger_day,selected in ([next_event] if next_event else []):
            key=f"warning_block:{code}:{threshold}:{trigger['report_id'] or trigger['id']}"
            start=trigger_day; end=start+timedelta(days=90)
            refs=[{"id":r["id"],"report_id":r["report_id"],"report_date":r["date_published"],"decision_date":r["decision_date"],"procurement_id":r["tender_pretty_id"],"customer_name":r["author_name"],"url":""} for r,_ in selected]
            source={"source_type":"supplier_warnings","supplier_code":code,"threshold_type":threshold,"threshold_reached_at":start.isoformat(),"warning_ids":[x["report_id"] for x in refs],"warning_count":len(refs),"block_days":90,"blocking_start_date":start.isoformat(),"blocking_end_date":end.isoformat(),"trigger_reason":"warning_threshold_reached"}
            document={"document_type":"supplier_blocking","legal_basis":"п. 52 Порядку № 822","supplier":{"code":code,"name":supplier_names.get(code,"")},"officer":{},"protocol":{"number":"","date":start.isoformat()},"warning_references":refs,"blocking_period":{"days":90,"start_date":start.isoformat(),"end_date":end.isoformat()}}
            task_id,created=_create(con,key,"warning_block",code,"critical",source,document,supplier_name=supplier_names.get(code,""))
            counts["created" if created else "existing"]+=1; counts["warning"]+=1
            if created:
                con.executemany("INSERT INTO operational_task_warnings VALUES (?,?,?,?)",[(task_id,r["id"],r["decision_date"],i+1) for i,(r,_) in enumerate(selected)])
    return counts


def _basis_date(value):
    """Sort only proven calendar dates; absent/invalid dates stay absent."""
    try:
        return date.fromisoformat(str(value or '')[:10]).isoformat()
    except ValueError:
        return None


def task_ui_summary(con, item, tables=None):
    """Additive, task-scoped read model. No materialization or readiness writes."""
    if tables is None:
        tables={r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    task_id=item['id']; kind=item['task_type']; source=item.get('source_context') or {}
    basis=[]
    if kind=='amcu_exclusion' and {'operational_task_amcu_decisions','amcu_registry'} <= tables:
        for r in con.execute('''SELECT a.*,l.extract_url FROM operational_task_amcu_decisions l
          JOIN amcu_registry a ON a.row_key=l.amcu_decision_id WHERE l.task_id=?''',(task_id,)):
            basis.append({'source_id':r['row_key'],'kind':'amcu_decision','number':r['decision_no'],
                          'date':r['decision_date'],'reference':r['extract_url'],
                          'date_provenance':'amcu_registry.decision_date'})
    elif kind=='nazk_check' and {'supplier_nazk_check_matches','nazk_registry'} <= tables and source.get('nazk_check_id'):
        import nazk_registry_evidence
        for r in nazk_registry_evidence.registry_records(con,source['nazk_check_id']):
            basis.append({'source_id':r['source_id'],'kind':'nazk_sentence','number':r.get('sentence_number'),
                          'date':r.get('sentence_date'),'reference':r.get('decision_url'),
                          'date_provenance':r.get('registry_source'), 'match_status':r.get('match_status')})
    elif kind=='warning_block' and {'operational_task_warnings','violation_reports'} <= tables:
        for r in con.execute('''SELECT v.report_id,v.decision_date FROM operational_task_warnings w
          JOIN violation_reports v ON v.id=w.violation_report_id WHERE w.task_id=?''',(task_id,)):
            basis.append({'source_id':r['report_id'],'kind':'warning','number':r['report_id'],
                          'date':r['decision_date'],'reference':None,'date_provenance':'violation_reports.decision_date'})
    elif kind=='termination_exclusion':
        proof=source.get('termination') or {}
        basis.append({'source_id':source.get('termination_event_key'),'kind':'edr_record',
                      'number':proof.get('record_number'),'date':proof.get('record_date'),
                      'reference':None,'date_provenance':'source_context.termination.record_date'})
    for entry in basis:
        entry['sort_date']=_basis_date(entry.get('date'))
    basis.sort(key=lambda entry:(entry['sort_date'] or '',str(entry.get('source_id') or '')),reverse=True)
    state=item.get('nazk_current_state') or {}
    code=(('not_current' if item.get('resolution_code')=='nazk_not_current' else state.get('result'))
          if kind=='nazk_check' else item.get('resolution_code'))
    labels={'confirmed':'НАЗК · Збіг підтверджено','refuted':'НАЗК · Збіг спростовано',
            'insufficient':'НАЗК · Недостатньо інформації','not_current':'НАЗК · Не актуально',
            'nazk_refuted':'НАЗК · Збіг спростовано','nazk_not_current':'НАЗК · Не актуально',
            'amcu_excluded':'Виключення підтверджено Prozorro',
            'termination_excluded':'Виключення підтверджено Prozorro',
            'no_active_qualifications':'Немає активних кваліфікацій','not_applicable':'Не застосовується',
            'legacy_blocking_confirmed':'Блокування підтверджено'}
    result={'code':code or None,'label':labels.get(code) or item.get('resolution_text') or None,
            'at':state.get('result_at') if kind=='nazk_check' else item.get('resolved_at')}
    decision={'number':item.get('protocol_number'),'date':item.get('protocol_date'),
              'reference':item.get('protocol_reference') or item.get('published_reference'), 'documents':[]}
    if kind=='warning_block' and 'operational_task_blocking_decisions' in tables:
        row=con.execute('SELECT * FROM operational_task_blocking_decisions WHERE task_id=?',(task_id,)).fetchone()
        if row:
            decision.update(number=row['protocol_number'],date=row['decision_date'],reference=row['document_url'] or row['prozorro_url'])
    requests=[];authority_requests=[]
    if 'generated_documents' in tables:
        # Local import avoids the document module's dependency on operational_tasks.
        import task_documents
        current_protocol_types=set()
        for doc in task_documents.documents(con,task_id):
            if doc.get('status')!='generated':
                continue
            if doc.get('document_type')=='nazk_supplier_request':
                requests.append(doc)
            elif doc.get('document_type')=='nazk_authority_request':
                authority_requests.append(doc)
            elif doc.get('document_type') in {'amcu_exclusion_protocol','termination_exclusion_protocol'}:
                # Same newest-first order used by the task card's documents[0].
                # Keep distinct protocol types; older versions remain in detail history.
                if doc['document_type'] not in current_protocol_types:
                    decision['documents'].append(doc)
                    current_protocol_types.add(doc['document_type'])
    return {'basis_items':basis,'latest_basis_date':next((x['sort_date'] for x in basis if x['sort_date']),None),
            'result_summary':result,'officer_decision':decision,'supplier_requests':requests,
            'nazk_authority_requests':authority_requests}


def qualification_ui_summary(con,item):
    """Distinct current qualifications and separately labelled captured coverage."""
    code=_digits(item['supplier_code'])
    current={r['id']:bool(r['active']) for r in con.execute(f'''SELECT q.id,
      MAX(CASE WHEN {supplier_activity.effective_active_sql('rc','f')} THEN 1 ELSE 0 END) active
      FROM qualifications q JOIN submissions s ON s.id=q.submission_id
      LEFT JOIN registry_contracts rc ON rc.qualification_id=q.id AND DIGITS(rc.supplier_code)=?
      LEFT JOIN frameworks f ON f.id=rc.framework_id
      WHERE DIGITS(s.supplier_code)=? GROUP BY q.id''',(code,code))}
    linked={r[0] for r in con.execute('SELECT DISTINCT qualification_id FROM operational_task_qualifications WHERE task_id=?',(item['id'],))}
    source=item.get('source_context') or {}
    snapshot=source.get('affected_qualifications')
    proven=item['task_type']=='termination_exclusion' and isinstance(snapshot,list) and bool(source.get('snapshot_created_at'))
    captured={x.get('qualification_id') for x in snapshot or [] if isinstance(x,dict) and x.get('qualification_id')} if proven else set()
    active={key for key,value in current.items() if value}
    confirmations=[event for event in item.get('events',[]) if event.get('event_type') in {
      'amcu_exclusion_confirmed_by_sync','termination_exclusion_confirmed_by_sync'}
      and _basis_date(event.get('created_at')) and isinstance((event.get('metadata') or {}).get('qualification_ids'),list)]
    excluded={key for event in confirmations for key in event['metadata']['qualification_ids'] if isinstance(key,str) and key}
    return {'current':{'total':len(current),'active':len(active),'inactive':len(current)-len(active),
                       'provenance':'current qualifications + effective registry/framework predicate'},
            'coverage':{'linked':len(linked),'captured_active':len(captured) if proven else None,
                        'captured_at':source.get('snapshot_created_at') if proven else None,
                        'historically_excluded':len(excluded) if excluded else None,'historically_remaining':None,
                        'exclusion_provenance':[{'event_type':event['event_type'],'at':event['created_at']} for event in confirmations],
                        'current_linked_active':len(linked & active),
                        'current_linked_inactive':len(linked & current.keys())-len(linked & active),
                        'missing_current':len(linked-current.keys()),
                        'provenance':'creation snapshot' if proven else 'linkage only; historical counts not proven'},
            'residual':{'linked_active':len(linked & active),'outside_linked_active':len(active-linked),
                        'coverage_complete':False,
                        'limitation':'Поточна активність не доводить історичне виключення або поширення конкретного рішення на всі кваліфікації.'}}


def amcu_target_ui_rows(con, item):
    """Exact linked resources; neither current inactivity nor a document proves exclusion."""
    rows=[]
    columns={column[0] for column in con.execute('SELECT * FROM registry_contracts WHERE 0').description}
    milestones_column='rc.milestones_json' if 'milestones_json' in columns else 'NULL'
    submission_columns={column[0] for column in con.execute('SELECT * FROM submissions WHERE 0').description}
    submission_status='s.status' if 'status' in submission_columns else 'NULL'
    for link in con.execute(f'''SELECT l.qualification_id,l.registry_contract_id,l.relation_type,
      q.submission_id,q.status qualification_status,{submission_status} submission_status,
      s.supplier_code,s.framework_id submission_framework_id,f.id framework_id,
      f.dk_code,f.title framework_title,rc.status registry_status,rc.qualification_id contract_qualification_id,
      rc.supplier_code contract_supplier_code,rc.framework_id contract_framework_id,{milestones_column} milestones_json
      FROM operational_task_qualifications l
      LEFT JOIN qualifications q ON q.id=l.qualification_id
      LEFT JOIN submissions s ON s.id=q.submission_id
      LEFT JOIN registry_contracts rc ON rc.id=l.registry_contract_id
      LEFT JOIN frameworks f ON f.id=rc.framework_id
      WHERE l.task_id=? AND l.relation_type='targeted_exclusion'
      ORDER BY l.qualification_id,l.registry_contract_id''',(item['id'],)):
        target=dict(link); limitations=[]; receipts=[]; documents=[]
        if 'milestones_json' not in columns:
            limitations.append('REGISTRY_DOCUMENT_METADATA_NOT_AVAILABLE')
        identity_ok=(bool(target['submission_id'])
          and _digits(target['supplier_code'])==_digits(item['supplier_code'])
          and target['contract_qualification_id']==target['qualification_id']
          and _digits(target['contract_supplier_code'])==_digits(item['supplier_code'])
          and bool(target['contract_framework_id'])
          and target['submission_framework_id']==target['contract_framework_id'])
        if not identity_ok: limitations.append('SOURCE_IDENTITY_NOT_PROVEN')
        if not target['framework_id'] or target['submission_framework_id']!=target['framework_id']:
            limitations.append('FRAMEWORK_IDENTITY_NOT_PROVEN')
        for event in item.get('events',[]):
            proof=event.get('metadata') or {}
            if (identity_ok and event.get('event_type')=='amcu_exclusion_confirmed_by_sync'
                and _basis_date(event.get('created_at'))
                and isinstance(proof.get('qualification_ids'),list)
                and isinstance(proof.get('registry_contract_ids'),list)
                and target['qualification_id'] in proof['qualification_ids']
                and target['registry_contract_id'] in proof['registry_contract_ids']):
                receipts.append({'event_id':event.get('id'),'at':event['created_at'],
                                 'provenance':'task-scoped qualification + contract sync receipt'})
        try:
            milestones=json.loads(target.pop('milestones_json') or '[]')
            if not isinstance(milestones,list): raise ValueError('milestones')
            seen=set()
            for milestone in milestones if identity_ok else []:
                raw=milestone.get('documents') or []
                if isinstance(raw,dict): raw=[d for versions in raw.values() for d in versions]
                for doc in raw:
                    if not isinstance(doc,dict): raise ValueError('document')
                    identity=doc.get('id')
                    if not identity or not doc.get('url'):
                        limitations.append('DOCUMENT_IDENTITY_NOT_PROVEN'); continue
                    key=(identity,doc['url'])
                    if key in seen: continue
                    seen.add(key)
                    documents.append({'document_id':identity,'url':doc['url'],'title':doc.get('title'),
                      'date':doc.get('dateModified') or doc.get('datePublished'),
                      'qualification_id':target['qualification_id'],'registry_contract_id':target['registry_contract_id'],
                      'milestone_id':milestone.get('id'),'milestone_type':milestone.get('type'),
                      'provenance':'exact linked registry_contract.milestones_json',
                      'protocol_identity':'NOT_PROVEN', 'exclusion_proof':False})
        except (ValueError,TypeError,AttributeError):
            limitations.append('DOCUMENT_METADATA_MALFORMED'); documents=[]
        if not receipts: limitations.append('DECISION_SPECIFIC_EXCLUSION_NOT_PROVEN')
        target.update(sync_evidence=receipts,registry_documents=documents,
                      source_identity_proven=identity_ok,limitations=sorted(set(limitations)))
        rows.append(target)
    for target in rows:
        if sum(row['qualification_id']==target['qualification_id'] for row in rows)>1:
            target['limitations'].append('MULTIPLE_LINKED_CONTRACTS_DISPLAYED_SEPARATELY')
    return rows


def _public_rnokpp_source(value):
    """Only fixed labels may enter ordinary views; historical free text is private."""
    labels={"Ручне уточнення УО":"Ручне уточнення УО",
            "operational_manual":"Ручне уточнення УО",
            "operational_unknown":"Невідомо",
            "Невідомо":"Невідомо",
            "Захищене джерело РНОКПП":"Захищене джерело РНОКПП"}
    if value is None or value=="":return ""
    return labels.get(value,"Захищене джерело РНОКПП") if isinstance(value,str) else "Захищене джерело РНОКПП"


def _public_source_context(value,depth=0):
    """Pure read projection. Never persist this projection back into source_context."""
    if depth>32:return None
    if isinstance(value,dict):
        return {key:(_public_rnokpp_source(item) if key.casefold()=="rnokpp_source"
                     else _public_source_context(item,depth+1))
                for key,item in value.items() if key.casefold()!="_protected"}
    if isinstance(value,list):return [_public_source_context(item,depth+1) for item in value]
    return value


def _raw_source_context(con,task_id):
    # Private mutation/audit input: public detail is deliberately a lossy projection.
    row=con.execute("SELECT source_context FROM operational_tasks WHERE id=?",(task_id,)).fetchone()
    if not row:raise KeyError(task_id)
    source=_loads(row["source_context"])
    if not isinstance(source,dict):raise ValueError("Некоректний контекст задачі")
    return source


def _task(con,row,detail=False):
    item=dict(row); item["source_context"]=_public_source_context(_loads(item["source_context"])); item["document_context"]=_loads(item["document_context"]); item["metadata"]=_loads(item["metadata"])
    item["overdue"]=bool(item.get("due_at") and item["due_at"]<now_iso() and item["status"] not in TERMINAL)
    item["needs_action"]=item["status"] in {"new","in_progress","ready_for_document"}
    if "_assigned_officer_name" in item:
        item["assigned_officer_name"]=item.pop("_assigned_officer_name") or ""
    else:
        officer=con.execute("SELECT full_name FROM authorized_officers WHERE id=?",(item.get("assigned_officer_id"),)).fetchone(); item["assigned_officer_name"]=officer[0] if officer else ""
    canonical_officer_id=item.pop("_nazk_responsible_officer_id",None)
    if item.get("task_type")=="nazk_check" and canonical_officer_id is not None:
        item["assigned_officer_id"]=canonical_officer_id
    effective_apps=_effective_active_applications(con,item["supplier_code"]) if detail else None
    item["effective_active_count"]=(len(effective_apps) if detail else int(item["source_context"].get("active_application_count") or 0))
    item["active_application_count"]=item["effective_active_count"]  # backward-compatible API alias
    has_preloaded_nazk="_nazk_id" in item
    preloaded_nazk={key.removeprefix("_nazk_"):item.pop(key) for key in tuple(item) if key.startswith("_nazk_") and item[key] is not None}
    for key in tuple(item):
        if key.startswith("_nazk_"): item.pop(key)
    if item.get("task_type")=="nazk_check":
        if has_preloaded_nazk:
            item["nazk_current_state"]=preloaded_nazk
        else:
            check_id=item["source_context"].get("nazk_check_id")
            check=con.execute("SELECT id,workflow_status,result,manager_name,completed_at,updated_at FROM supplier_nazk_checks WHERE id=?",(check_id,)).fetchone()
            item["nazk_current_state"]=dict(check) if check else {}
    if detail:
        item["effective_applications"]=effective_apps
        item["applications"]=[dict(r) for r in con.execute("""SELECT a.relation_type,s.id,COALESCE(NULLIF(f.pretty_id,''),f.id) framework_id,f.dk_code,f.title
          FROM operational_task_applications a JOIN submissions s ON s.id=a.application_id LEFT JOIN frameworks f ON f.id=s.framework_id WHERE a.task_id=? ORDER BY f.dk_code,s.date_published DESC""",(item["id"],))]
        item["warnings"]=([dict(r) for r in con.execute("""SELECT w.sequence_no,w.warning_date,v.report_id,v.contract_pretty_id,v.date_published,v.decision_date,v.tender_pretty_id,v.author_name
          FROM operational_task_warnings w JOIN violation_reports v ON v.id=w.violation_report_id WHERE w.task_id=? ORDER BY w.sequence_no""",(item["id"],))]
          if item["task_type"]=="warning_block" else [])
        item["amcu_decisions"]=([dict(r) for r in con.execute("""SELECT a.row_key,a.decision_no,a.decision_date,a.authority,a.court_case_no,l.extract_url
          FROM operational_task_amcu_decisions l JOIN amcu_registry a ON a.row_key=l.amcu_decision_id WHERE l.task_id=? ORDER BY a.decision_date,a.row_key""",(item["id"],))]
          if item["task_type"]=="amcu_exclusion" else [])
        if item["task_type"]=="termination_exclusion":
            snapshot=item.get("source_context",{}).get("affected_qualifications") or []
            current={(row["qualification_id"],row["registry_contract_id"]):dict(row) for row in con.execute(f"""SELECT l.qualification_id,l.registry_contract_id,
              rc.status registry_status,q.status qualification_status,
              CASE WHEN {supplier_activity.effective_active_sql('rc','f')} THEN 1 ELSE 0 END effective_active,
              d.decision,d.note,d.updated_at,d.updated_by
              FROM operational_task_qualifications l
              LEFT JOIN registry_contracts rc ON rc.id=l.registry_contract_id
              LEFT JOIN qualifications q ON q.id=l.qualification_id
              LEFT JOIN frameworks f ON f.id=rc.framework_id
              LEFT JOIN operational_task_qualification_decisions d ON d.task_id=l.task_id
                AND d.qualification_id=l.qualification_id AND d.registry_contract_id=l.registry_contract_id
              WHERE l.task_id=? ORDER BY l.qualification_id,l.registry_contract_id""",(item["id"],))}
            by_qualification={key[0]:value for key,value in current.items()}
            item["target_qualifications"]=[{**snap,**by_qualification.get(snap.get("qualification_id"),{})} for snap in snapshot]
            item["termination_evidence"]=item.get("source_context",{}).get("termination") or {}
            item["supplier_snapshot"]=item.get("source_context",{}).get("supplier") or {}
        item["events"]=[_public_identity_event(r) for r in con.execute("SELECT * FROM operational_task_events WHERE task_id=? ORDER BY id",(item["id"],))]
        item["channels"]={r["channel"]:dict(r) for r in con.execute(
            "SELECT * FROM operational_task_channels WHERE task_id=? ORDER BY channel",(item["id"],))}
        item["responses"]=[dict(r) for r in con.execute(
            "SELECT * FROM operational_task_responses WHERE task_id=? ORDER BY recorded_at DESC,id DESC",(item["id"],))]
        if item["task_type"]=="nazk_check":
            current=con.execute('SELECT id,manager_name,manager_tax_id FROM supplier_managers WHERE '+
              ('supplier_code' if nazk_v33.enabled() else 'DIGITS(supplier_code)')+'=? AND is_current=1',
              (item['supplier_code'] if nazk_v33.enabled() else _digits(item['supplier_code']),)).fetchone()
            item["current_manager"]=dict(current) if current else {}
            check_id=item["source_context"].get("nazk_check_id")
            evidence=nazk_evidence.get(con,int(check_id))
            item["nazk_check_id"]=int(check_id)
            item["nazk_evidence"]=evidence
            item["nazk_current_state"]={**item.get("nazk_current_state",{}),**{
              key:evidence.get(key) for key in ("id","workflow_status","result","manager_name","person_tax_id",
                "evidence_date","result_at","result_by","completed_at","responsible_officer_id","responsible_uo_name")}}
            item["nazk_records"]=evidence["registry_records"]
            if nazk_v33.enabled() and item['status'] not in TERMINAL:
                item['nazk_record_coverage']=nazk_v33.coverage(con,item['supplier_code'],nazk_v33.manager(con,item['supplier_code']),item['nazk_records'])
            item["channels"]={key:{**value,"outgoing_number":value.get("document_number",""),
              "reference_url":value.get("evidence_url","")} for key,value in evidence["channels"].items()}
            item["responses"]=[{**value,"response_date":value.get("evidence_date"),
              "incoming_number":value.get("document_number","")+"","reference_url":value.get("evidence_url",""),
              "document_reference":value.get("uploaded_document_name","")+"","summary":value.get("short_summary","")}
              for value in evidence["evidence"]]
            item["assigned_officer_id"]=evidence.get("responsible_officer_id")
            item["assigned_officer_name"]=evidence.get("responsible_uo_name") or ""
            check_manager=item.get("nazk_current_state",{}).get("manager_name") or item["source_context"].get("person_name") or ""
            check_manager_id=con.execute("SELECT manager_id FROM supplier_nazk_checks WHERE id=?",(check_id,)).fetchone()
            edit_manager=con.execute('SELECT id,manager_name,manager_tax_id,manager_tax_id_source FROM supplier_managers WHERE id=? AND '+('supplier_code' if nazk_v33.enabled() else 'DIGITS(supplier_code)')+'=?',(check_manager_id[0] if check_manager_id else None,item['supplier_code'] if nazk_v33.enabled() else _digits(item['supplier_code']))).fetchone()
            item['identity_edit_context']=({'manager_id':edit_manager['id'],'person_name':edit_manager['manager_name'],'value':evidence.get('person_tax_id') or edit_manager['manager_tax_id'] or '', 'manager_value':edit_manager['manager_tax_id'] or '', 'source':_public_rnokpp_source(item['source_context'].get('rnokpp_source') or edit_manager['manager_tax_id_source'] or '')} if edit_manager and con.execute('SELECT NORMALIZE_NAME(?)=NORMALIZE_NAME(?)',(edit_manager['manager_name'],check_manager)).fetchone()[0] else {})
            item["task_person_is_current"]=bool(current and ((check_manager_id and check_manager_id[0] is not None and check_manager_id[0]==current["id"])
                or (check_manager_id and check_manager_id[0] is None and con.execute("SELECT NORMALIZE_NAME(?)=NORMALIZE_NAME(?)",(check_manager,current["manager_name"])).fetchone()[0])))
            resolved_rnokpp=(current_manager_rnokpp(con,item["supplier_code"],item["current_manager"])
              if item["task_person_is_current"] else {"value":"","source":"","identity_confirmed":False})
            if resolved_rnokpp["value"]:
                item["current_manager"]["manager_tax_id"]=resolved_rnokpp["value"]
                item["current_manager"]["manager_tax_id_resolved_source"]=resolved_rnokpp["source"]
                person_rnokpp=evidence.get("person_rnokpp") or resolved_rnokpp["value"]
                evidence["person_rnokpp"]=person_rnokpp
                evidence["person_rnokpp_source"]=("supplier_nazk_checks.person_tax_id"
                  if evidence.get("person_tax_id") else resolved_rnokpp["source"])
                item["nazk_current_state"]["person_rnokpp"]=person_rnokpp
        elif item["task_type"]=="warning_block":
            decision=con.execute("SELECT * FROM operational_task_blocking_decisions WHERE task_id=?",(item["id"],)).fetchone()
            item["blocking_decision"]=dict(decision) if decision else {}
            blocked=con.execute("""SELECT COUNT(*) FROM registry_contracts
              WHERE DIGITS(supplier_code)=? AND LOWER(COALESCE(status,'')) IN ('suspended','blocked')""",(_digits(item["supplier_code"]),)).fetchone()[0]
            item["blocking_factual_state"]="blocked" if blocked else "not_confirmed"
            end=(item.get("source_context") or {}).get("blocking_end_date") or ""
            item["highlighting_active"]=bool(item.get("blocking_decision",{}).get("used_for_blocking") and end>=date.today().isoformat())
        item["document_context"]=build_document_context(item)
        item['qualification_summary']=qualification_ui_summary(con,item)
        if item['task_type']=='amcu_exclusion':
            item['amcu_target_rows']=amcu_target_ui_rows(con,item)
    ui_tables=item.pop('_ui_tables',None)
    item.update(task_ui_summary(con,item,set(ui_tables.split(',')) if ui_tables is not None else None))
    return item




def build_document_context(item):
    """Return reusable structured context only; document rendering belongs to Block 4."""
    context=dict(item.get("document_context") or {})
    context["supplier"]={"code":item.get("supplier_code") or "","name":item.get("supplier_name_snapshot") or ""}
    context["officer"]={"id":item.get("assigned_officer_id"),"name":item.get("assigned_officer_name") or ""}
    if item.get("task_type")=="amcu_exclusion":
        context["effective_active_qualifications"]=item.get("effective_applications") or []
        context["amcu_decisions"]=[{**decision,
          "displayed_text":f"від {decision.get('decision_date') or ''} № {decision.get('decision_no') or ''}",
          "hyperlink":decision.get("extract_url") or ""} for decision in item.get("amcu_decisions") or []]
    elif item.get("task_type")=="termination_exclusion":
        source=item.get("source_context") or {}
        context.update({"supplier":source.get("supplier") or context["supplier"],
          "termination":source.get("termination") or {},
          "affected_qualifications":source.get("affected_qualifications") or [],
          "qualification_decisions":item.get("target_qualifications") or [],
          "protocol":{"number":item.get("protocol_number") or "","date":item.get("protocol_date") or ""}})
    elif item.get("task_type")=="warning_block":
        source=item.get("source_context") or {}
        context.update({"threshold_type":source.get("threshold_type"),"warning_count":source.get("warning_count"),
          "protocol_date":source.get("threshold_reached_at"),"blocking_start_date":source.get("blocking_start_date"),
          "blocking_end_date":source.get("blocking_end_date"),"blocking_days":source.get("block_days") or 90,
          "legal_basis":"п. 52 Порядку № 822","warning_references":item.get("warnings") or [],
          "protocol":item.get("blocking_decision") or {}})
    elif item.get("task_type")=="nazk_check":
        context["nazk"]={"person":item.get("source_context",{}).get("person_name") or "",
          "records":item.get("nazk_records") or [],"channels":item.get("channels") or {}}
    return context


def list_tasks(con,params):
    where=[]; args=[]
    def value(key):
        raw=params.get(key,[""]); return (raw[0] if isinstance(raw,list) else raw).strip()
    officer_filter=value("officer")
    group=value("status_group") or "active"
    if group not in STATUS_GROUPS: raise ValueError("Невідома група статусів")
    grouped=sorted(STATUS_GROUPS[group]); where.append("t.status IN (%s)" % ",".join("?" for _ in grouped)); args.extend(grouped)
    search=value("search").casefold()
    if search:
        search_predicates=["INSTR(CASEFOLD(COALESCE(t.supplier_name_snapshot,'')),?)>0",
            "INSTR(CASEFOLD(COALESCE(c.manager_name,json_extract(t.source_context,'$.person_name'),'')),?)>0",
            "EXISTS(SELECT 1 FROM supplier_managers sm WHERE sm.supplier_code=t.supplier_code AND sm.is_current=1 AND INSTR(CASEFOLD(sm.manager_name),?)>0)"]
        search_args=[search,search,search]
        search_digits=_digits(search)
        if search_digits:
            search_predicates.append("t.supplier_code=?" if re.fullmatch(r'[0-9]{10}',search) else "INSTR(t.supplier_code,?)>0")
            search_args.append(search_digits)
        if re.fullmatch(r'[0-9]{10}',search):
            search_predicates.extend(["c.person_tax_id=?",
                "EXISTS(SELECT 1 FROM supplier_managers sm WHERE sm.supplier_code=t.supplier_code AND sm.is_current=1 AND sm.manager_tax_id=? AND NULLIF(sm.manager_tax_id_verified_at,'') IS NOT NULL AND NULLIF(sm.manager_tax_id_verified_by,'') IS NOT NULL)"])
            search_args.extend([search,search])
        where.append("("+" OR ".join(search_predicates)+")")
        args.extend(search_args)
    if value("date_from"): where.append("SUBSTR(t.created_at,1,10)>=?"); args.append(value("date_from"))
    clause=" WHERE "+" AND ".join(where) if where else ""
    projection="""SELECT t.*,(SELECT group_concat(name) FROM sqlite_master WHERE type='table') _ui_tables,
      COALESCE(nuo.full_name,c.responsible_officer_name,o.full_name) _assigned_officer_name,
      c.responsible_officer_id _nazk_responsible_officer_id,
      c.id _nazk_id,c.workflow_status _nazk_workflow_status,c.result _nazk_result,
      c.manager_name _nazk_manager_name,c.completed_at _nazk_completed_at,c.updated_at _nazk_updated_at
      FROM operational_tasks t LEFT JOIN authorized_officers o ON o.id=t.assigned_officer_id
      LEFT JOIN supplier_nazk_checks c ON c.id=CAST(json_extract(t.source_context,'$.nazk_check_id') AS INTEGER)
      LEFT JOIN authorized_officers nuo ON nuo.id=c.responsible_officer_id"""
    qualified_clause=clause
    officer_args=[]
    if officer_filter=="__unassigned__":
        qualified_clause+=" AND COALESCE(c.responsible_officer_id,t.assigned_officer_id) IS NULL AND NULLIF(TRIM(COALESCE(c.responsible_officer_name,'')),'') IS NULL"
    elif officer_filter.startswith("__legacy_snapshot__:"):
        qualified_clause+=" AND COALESCE(c.responsible_officer_id,t.assigned_officer_id) IS NULL AND TRIM(c.responsible_officer_name)=?"
        officer_args.append(officer_filter.removeprefix("__legacy_snapshot__:"))
    elif officer_filter:
        qualified_clause+=" AND CAST(COALESCE(c.responsible_officer_id,t.assigned_officer_id) AS TEXT)=?"
        officer_args.append(officer_filter)
    facet_args=args+officer_args
    # Keep the LOCAL type facet: all other filters apply, the selected type does not.
    type_counts={row[0]:row[1] for row in con.execute(
        "SELECT t.task_type,COUNT(*)"+projection[projection.index("\n      FROM") :]+
        qualified_clause+" GROUP BY t.task_type",facet_args)}
    if value("type"):
        qualified_clause+=" AND t.task_type=?"; facet_args.append(value("type"))
    rows=con.execute(projection+qualified_clause+" ORDER BY CASE t.priority WHEN 'critical' THEN 0 WHEN 'high' THEN 1 ELSE 2 END,t.created_at DESC",facet_args).fetchall()
    items=[_task(con,row) for row in rows]
    if value('sort')=='latest_basis_date':
        direction=value('direction') or 'desc'
        if direction not in {'asc','desc'}: raise ValueError('Невідомий напрям сортування')
        dated=sorted((x for x in items if x['latest_basis_date']),key=lambda x:(x['latest_basis_date'],x['id']),reverse=direction=='desc')
        items=dated+sorted((x for x in items if not x['latest_basis_date']),key=lambda x:x['id'])
    summary_rows=con.execute("""WITH officer_options AS (
      SELECT CAST(COALESCE(c.responsible_officer_id,t.assigned_officer_id) AS TEXT) value,
        COALESCE(NULLIF(TRIM(nuo.full_name),''),NULLIF(TRIM(c.responsible_officer_name),''),NULLIF(TRIM(o.full_name),''),'') officer_name,
        0 historical_snapshot
      FROM operational_tasks t LEFT JOIN authorized_officers o ON o.id=t.assigned_officer_id
      LEFT JOIN supplier_nazk_checks c ON c.id=CAST(json_extract(t.source_context,'$.nazk_check_id') AS INTEGER)
      LEFT JOIN authorized_officers nuo ON nuo.id=c.responsible_officer_id
      WHERE COALESCE(c.responsible_officer_id,t.assigned_officer_id) IS NOT NULL
      UNION
      SELECT '__legacy_snapshot__:'||TRIM(c.responsible_officer_name),TRIM(c.responsible_officer_name),1
      FROM operational_tasks t LEFT JOIN supplier_nazk_checks c ON c.id=CAST(json_extract(t.source_context,'$.nazk_check_id') AS INTEGER)
      WHERE COALESCE(c.responsible_officer_id,t.assigned_officer_id) IS NULL
        AND NULLIF(TRIM(COALESCE(c.responsible_officer_name,'')),'') IS NOT NULL
    )
    SELECT 'status' kind,status value,NULL officer_name,0 historical_snapshot FROM operational_tasks
    UNION ALL
    SELECT 'officer',value,officer_name,historical_snapshot FROM officer_options""").fetchall()
    all_rows=[row for row in summary_rows if row["kind"]=="status"]
    officer_rows=sorted((row for row in summary_rows if row["kind"]=="officer"),key=lambda row:(str(row["officer_name"] or "").casefold(),str(row["value"])))
    kpis={key:sum(r["value"] in statuses for r in all_rows) for key,statuses in STATUS_GROUPS.items()}
    officers=[{"value":str(row["value"]),"full_name":row["officer_name"] or f"УО · ID {row['value']}",**({"historical_snapshot":True} if row["historical_snapshot"] else {})} for row in officer_rows]
    return {"items":items,"total":len(items),"kpis":kpis,"type_counts":type_counts,"status_group":group,"officers":officers}


def detail(con,task_id):
    row=con.execute("""SELECT t.*,COALESCE(nuo.full_name,c.responsible_officer_name,o.full_name) _assigned_officer_name,
      c.responsible_officer_id _nazk_responsible_officer_id,
      c.id _nazk_id,c.workflow_status _nazk_workflow_status,c.result _nazk_result,
      c.manager_name _nazk_manager_name,c.completed_at _nazk_completed_at,c.updated_at _nazk_updated_at
      FROM operational_tasks t LEFT JOIN authorized_officers o ON o.id=t.assigned_officer_id
      LEFT JOIN supplier_nazk_checks c ON c.id=CAST(json_extract(t.source_context,'$.nazk_check_id') AS INTEGER)
      LEFT JOIN authorized_officers nuo ON nuo.id=c.responsible_officer_id
      WHERE t.id=?""",(task_id,)).fetchone()
    if not row: raise KeyError(task_id)
    result=_task(con,row,True)
    if result['task_type']=='nazk_check':
        source=_raw_source_context(con,task_id)
        result['identity_documents']=identity_document_choices(con,source.get('nazk_check_id'))
    return result


def update(con,task_id,payload,actor):
    current=detail(con,task_id); fields=[]; args=[]
    status=str(payload.get("status") or current["status"])
    if status not in STATUSES: raise ValueError("Невідомий статус задачі")
    if status!=current["status"] and status not in TRANSITIONS[current["status"]]: raise ValueError("Недопустимий перехід статусу")
    resolution=str(payload.get("resolution_code",current.get("resolution_code") or ""))
    if resolution not in RESOLUTIONS: raise ValueError("Невідомий результат задачі")
    officer=payload.get("assigned_officer_id",current.get("assigned_officer_id")) or None
    if current['status'] in TERMINAL and str(officer or '') != str(current.get('assigned_officer_id') or ''):
        raise ValueError('У завершеній задачі відповідальна УО доступна лише для перегляду')
    if officer and not con.execute("SELECT 1 FROM authorized_officers WHERE id=? AND active=1",(officer,)).fetchone(): raise ValueError("Оберіть активну УО")
    if current["task_type"]=="amcu_exclusion" and "amcu_decisions" in payload:
        update_amcu_extracts(con,task_id,payload["amcu_decisions"],actor)
        # The document gate must inspect values persisted by this same atomic save.
        current=detail(con,task_id)
    if current["task_type"]=="termination_exclusion" and "qualification_decisions" in payload:
        update_termination_decisions(con,task_id,payload["qualification_decisions"],actor)
        current=detail(con,task_id)
    if status=="ready_for_document" and not officer: raise ValueError("Призначте відповідальну УО")
    if status=="ready_for_document" and current["task_type"]=="amcu_exclusion" and any(
            not str(x.get("extract_url") or "").strip() for x in current.get("amcu_decisions") or []):
        raise ValueError("Додайте посилання на витяг для всіх рішень АМКУ")
    if status=="ready_for_document" and current["task_type"]=="termination_exclusion":
        targets=current.get("target_qualifications") or []
        if not targets: raise ValueError("У задачі немає зафіксованих кваліфікацій")
        if any(str(item.get("decision") or "") not in {"exclude","keep"} for item in targets):
            raise ValueError("Оберіть рішення для кожної кваліфікації")
        if not str(payload.get("protocol_number",current.get("protocol_number") or "")).strip() or not str(payload.get("protocol_date",current.get("protocol_date") or "")).strip():
            raise ValueError("Збережіть № і дату протоколу")
    if status=='awaiting_sync' and current['task_type']=='amcu_exclusion' and status!=current['status']:
        protocol_number=str(payload.get('protocol_number',current.get('protocol_number') or '')).strip()
        protocol_date=str(payload.get('protocol_date',current.get('protocol_date') or '')).strip()
        if not protocol_number or not protocol_date:
            raise ValueError('Збережіть № і дату протоколу перед переведенням у «Розглянуто»')
        docs=con.execute("""SELECT COUNT(*) FROM generated_documents
          WHERE task_id=? AND document_type='amcu_exclusion_protocol' AND status='generated'""",(task_id,)).fetchone()[0]
        if not docs: raise ValueError('Спочатку сформуйте протокол про виключення')
        snapshot=_snapshot_amcu_target_qualifications(con,task_id,actor)
        if not snapshot['linked']:
            raise ValueError('Не знайдено активних кваліфікацій, які підлягають підтвердженню')
    if status=='awaiting_sync' and current['task_type']=='termination_exclusion' and status!=current['status']:
        if not str(payload.get('protocol_number',current.get('protocol_number') or '')).strip() or not str(payload.get('protocol_date',current.get('protocol_date') or '')).strip():
            raise ValueError('Збережіть № і дату протоколу перед переведенням у «Розглянуто»')
        if not any(item.get('decision')=='exclude' for item in current.get('target_qualifications') or []):
            raise ValueError('Немає жодної кваліфікації з рішенням про виключення')
        docs=con.execute("""SELECT COUNT(*) FROM generated_documents WHERE task_id=?
          AND document_type='termination_exclusion_protocol' AND status='generated'""",(task_id,)).fetchone()[0]
        if not docs:raise ValueError('Спочатку сформуйте протокол про виключення')
    stamp=now_iso(); resolved=stamp if status=="completed" else current.get("resolved_at")
    task_officer=officer
    if current["task_type"]=="nazk_check":
        check_id=nazk_evidence.check_id_for_task(current)
        nazk_evidence.set_responsible_officer(con,check_id,officer,actor,stamp)
        task_officer=None  # responsible UO is canonical on supplier_nazk_checks
    cursor=con.execute("""UPDATE operational_tasks SET status=?,assigned_officer_id=?,resolution_code=?,resolution_text=?,
      protocol_number=?,protocol_date=?,protocol_reference=?,published_reference=?,resolved_at=?,resolved_by=?,updated_at=?,version=version+1 WHERE id=? AND version=?""",
      (status,task_officer,resolution,str(payload.get("resolution_text",current.get("resolution_text") or "")),str(payload.get("protocol_number",current.get("protocol_number") or "")),str(payload.get("protocol_date",current.get("protocol_date") or "")),str(payload.get("protocol_reference",current.get("protocol_reference") or "")),str(payload.get("published_reference",current.get("published_reference") or "")),resolved,actor if resolved else current.get("resolved_by"),stamp,task_id,current["version"]))
    if cursor.rowcount==0: raise ValueError("Задачу вже змінив інший користувач; оновіть сторінку")
    if status!=current["status"]: _event(con,task_id,"status_changed",actor,current["status"],status)
    if officer!=current.get("assigned_officer_id"): _event(con,task_id,"assigned",actor,str(current.get("assigned_officer_id") or ""),str(officer or ""))
    return detail(con,task_id)


def update_termination_decisions(con,task_id,decisions,actor):
    if not isinstance(decisions,list): raise ValueError("Некоректний перелік рішень")
    linked={(row["qualification_id"],row["registry_contract_id"]) for row in con.execute(
      "SELECT qualification_id,registry_contract_id FROM operational_task_qualifications WHERE task_id=?",(task_id,))}
    seen=set(); stamp=now_iso()
    for raw in decisions:
        if not isinstance(raw,dict): raise ValueError("Некоректні дані рішення")
        key=(str(raw.get("qualification_id") or ""),str(raw.get("registry_contract_id") or ""))
        if key not in linked or key in seen: raise ValueError("Кваліфікація не пов’язана з цією задачею")
        seen.add(key); decision=str(raw.get("decision") or "")
        if decision not in {"","exclude","keep"}: raise ValueError("Невідоме рішення щодо кваліфікації")
        con.execute("""UPDATE operational_task_qualification_decisions SET decision=?,note=?,updated_at=?,updated_by=?
          WHERE task_id=? AND qualification_id=? AND registry_contract_id=?""",
          (decision,str(raw.get("note") or "").strip(),stamp,actor,task_id,*key))
    if seen:_event(con,task_id,"termination_qualification_decisions_updated",actor,metadata={"count":len(seen)})


def update_amcu_extracts(con,task_id,decisions,actor):
    if not isinstance(decisions,list): raise ValueError("Некоректний перелік рішень АМКУ")
    linked={row["amcu_decision_id"]:row["extract_url"] for row in con.execute(
        "SELECT amcu_decision_id,extract_url FROM operational_task_amcu_decisions WHERE task_id=?",(task_id,))}
    seen=set(); changed=0
    for item in decisions:
        if not isinstance(item,dict): raise ValueError("Некоректні дані рішення АМКУ")
        decision_id=str(item.get("decision_id") or item.get("row_key") or "")
        if not decision_id or decision_id in seen: raise ValueError("Некоректний ідентифікатор рішення АМКУ")
        seen.add(decision_id)
        if decision_id not in linked: raise ValueError("Рішення АМКУ не пов’язане з цією задачею")
        value=str(item.get("extract_url") or "").strip()
        old=linked[decision_id]
        if old==value: continue
        stamp=now_iso()
        con.execute("UPDATE operational_task_amcu_decisions SET extract_url=?,updated_at=?,updated_by=? WHERE task_id=? AND amcu_decision_id=?",
                    (value,stamp,actor,task_id,decision_id))
        _event(con,task_id,"amcu_extract_url_added",actor,old,value,{"decision_id":decision_id})
        linked[decision_id]=value; changed+=1
    return changed


def set_amcu_extract(con,task_id,decision_id,url,actor):
    update_amcu_extracts(con,task_id,[{"decision_id":decision_id,"extract_url":url}],actor)
    return detail(con,task_id)


CHANNEL_STATES={"not_sent","document_prepared","waiting","response_received","closed","cancelled"}
INFORMATION_RESULTS={"neutral","refutes","confirms"}
NAZK_RESULTS={"confirmed","refuted","insufficient","not_current"}


def record_channel_sent(con,task_id,channel,payload,actor):
    current=detail(con,task_id)
    if current["task_type"]!="nazk_check" or channel not in {"supplier","nazk"}: raise ValueError("Невідомий канал запиту")
    if current["status"] in TERMINAL: raise ValueError("Закриту задачу не можна перевести в очікування")
    sent_at=str(payload.get("sent_at") or "").strip()
    if not sent_at: raise ValueError("Зазначте дату направлення")
    check_id=nazk_evidence.check_id_for_task(current)
    nazk_evidence.record_channel(con,check_id,channel,payload,actor,source_task_id=task_id)
    con.execute("""UPDATE supplier_nazk_checks SET workflow_status='waiting_response',updated_at=?,updated_by=?
      WHERE id=? AND workflow_status NOT IN ('completed','legacy_archived')""",(now_iso(),actor,check_id))
    if current["status"]!="waiting_external":
        con.execute("UPDATE operational_tasks SET status='waiting_external',updated_at=?,version=version+1 WHERE id=?",(now_iso(),task_id))
    _event(con,task_id,"request_sent",actor,current.get("channels",{}).get(channel,{}).get("status","not_sent"),"waiting",{"channel":channel,"sent_at":sent_at})
    nazk_evidence.event(con,check_id,"request_sent",actor,{"task_id":task_id,"channel":channel,"sent_at":sent_at})
    return detail(con,task_id)


def _v329_add_response(con,task_id,payload,actor):
    if not isinstance(payload,dict):raise ValueError('Потрібен об’єкт параметрів доказу')
    if payload.get('information_result')=='refutes':
        return nazk_v33.record_response(con,task_id,payload,actor)
    current=detail(con,task_id); source=str(payload.get("source") or "")
    if current["task_type"]!="nazk_check" or source not in {"supplier","nazk","other"}: raise ValueError("Оберіть джерело інформації")
    result=str(payload.get("information_result") or "neutral")
    if result not in INFORMATION_RESULTS: raise ValueError("Невідомий результат інформації")
    post_close=int(current["status"] in TERMINAL)
    check_id=nazk_evidence.check_id_for_task(current)
    evidence_id=nazk_evidence.add_evidence(
        con,check_id,payload,actor,post_close=bool(post_close),source_task_id=task_id)
    if source in {"supplier","nazk"}:
        con.execute("UPDATE supplier_nazk_check_channels SET status='response_received',recorded_at=?,recorded_by=? WHERE check_id=? AND channel=?",
                    (now_iso(),actor,check_id,source))
    if not post_close:
        if result in {"refutes","confirms"}:
            factual="refuted" if result=="refutes" else "confirmed"
            stamp=now_iso()
            con.execute("""UPDATE supplier_nazk_checks SET result=?,workflow_status='completed',completed_at=?,
              result_at=?,result_by=?,evidence_date=COALESCE(NULLIF(?,''),evidence_date),updated_at=?,updated_by=? WHERE id=?""",
                        (factual,stamp,stamp,actor,str(payload.get("response_date") or "").strip(),stamp,actor,check_id))
            next_status="completed" if factual=="refuted" else ("ready_for_document" if current["effective_active_count"] else "cancelled")
            resolution="nazk_refuted" if factual=="refuted" else ("nazk_confirmed" if next_status!="cancelled" else "no_active_qualifications")
            con.execute("UPDATE operational_tasks SET status=?,resolution_code=?,resolved_at=?,resolved_by=?,updated_at=?,version=version+1 WHERE id=?",
                        (next_status,resolution,now_iso() if next_status in TERMINAL else None,actor if next_status in TERMINAL else None,now_iso(),task_id))
    details={"task_id":task_id,"evidence_id":evidence_id,"source":source,"information_result":result}
    _event(con,task_id,"post_close_information" if post_close else "response_received",actor,metadata=details)
    nazk_evidence.event(con,check_id,"post_close_information" if post_close else "response_received",actor,details)
    return detail(con,task_id)


@nazk_evidence.correlated
def add_response(con,task_id,payload,actor):
    if isinstance(payload,dict) and 'information_source' in payload:
        return nazk_v33.record_information(con,task_id,payload,actor)
    return _v329_add_response(con,task_id,payload,actor)



def _v329_update_response(con,task_id,evidence_id,payload,actor):
    current=detail(con,task_id)
    if current["task_type"]!="nazk_check": raise ValueError("Дія доступна лише для НАЗК-перевірки")
    if current["status"] in TERMINAL: raise ValueError("У завершеній задачі інформація доступна лише для перегляду")
    source=str(payload.get("source") or "")
    if source not in {"supplier","nazk","other"}: raise ValueError("Оберіть джерело інформації")
    information_result=str(payload.get("information_result") or "neutral")
    if information_result not in INFORMATION_RESULTS: raise ValueError("Невідомий результат інформації")
    check_id=nazk_evidence.check_id_for_task(current)
    old,new=nazk_evidence.update_evidence(con,check_id,int(evidence_id),payload,actor)
    changes={key:{"old":old.get(key),"new":new.get(key)} for key in (
        "source","evidence_date","document_number","short_summary","uploaded_document_name",
        "evidence_url","comment","information_result") if old.get(key)!=new.get(key)}
    if changes:
        details={"task_id":task_id,"evidence_id":int(evidence_id),"changes":changes}
        _event(con,task_id,"response_information_edited",actor,metadata=details)
        nazk_evidence.event(con,check_id,"response_information_edited",actor,details)
    return detail(con,task_id)


@nazk_evidence.correlated
def update_response(con,task_id,evidence_id,payload,actor,*,canonical_root=None,allow_protected=False,reconcile_related=True):
    if not isinstance(payload,dict):raise ValueError('Потрібен об’єкт реквізитів документа')
    if canonical_root is not None:
        if payload.get('canonical_root_key',canonical_root)!=canonical_root:raise ValueError('Canonical root не відповідає маршруту')
        return nazk_v33.edit_information(con,task_id,canonical_root,payload,actor,allow_protected=allow_protected,reconcile_related=reconcile_related)
    if isinstance(payload,dict) and 'information_source' in payload:
        return nazk_v33.record_information(con,task_id,payload,actor,evidence_id)
    if nazk_v33.enabled() and con.execute('SELECT 1 FROM nazk_v33_proofs WHERE evidence_id=?',(evidence_id,)).fetchone():
        raise ValueError('Цей доказ уже використаний у рішенні УО; додайте новий документ зі збереженням історії')
    return _v329_update_response(con,task_id,evidence_id,payload,actor)


def information_permission(con,task_id,root_key):
    task=con.execute('SELECT task_type,status,source_context FROM operational_tasks WHERE id=?',(task_id,)).fetchone()
    if not task or task['task_type']!='nazk_check':raise ValueError('НАЗК-задачу не знайдено')
    cid=json.loads(task['source_context']).get('nazk_check_id')
    document=nazk_evidence.canonical_document(con,cid,root_key)
    return 'tasks.identity.correct'if document['used_for_final_decisions']or task['status']=='completed'else'tasks.manage'



def _v329_set_nazk_result(con,task_id,result,actor,comment=""):
    if not con.in_transaction:con.execute('BEGIN IMMEDIATE')
    current=detail(con,task_id)
    if current["task_type"]!="nazk_check" or current["status"] in TERMINAL: raise ValueError("Результат недоступний для цієї задачі")
    if result not in NAZK_RESULTS: raise ValueError("Оберіть результат перевірки")
    check_id=current.get("source_context",{}).get("nazk_check_id")
    covered=nazk_v33.require_refuted(con,check_id)if result=='refuted'else{}
    if covered:
        refs=[]
        for pid in sorted({str(pid)for ids in covered.values()for pid in ids}):
            source_check=int(pid.split(':',1)[1])if pid.startswith('qualification:')else con.execute('SELECT check_id FROM nazk_v33_proofs WHERE id=?',(pid,)).fetchone()[0]
            refs.append({'check_id':source_check,'proof_id':int(pid)if pid.isdigit()else pid})
        context=_raw_source_context(con,task_id);context['used_proof_refs']=refs;context.pop('manual_completion_pending',None)
        con.execute('UPDATE operational_tasks SET source_context=?WHERE id=?',(_json(context),task_id))
    factual=result if result in {"confirmed","refuted"} else ("needs_review" if result=="insufficient" else None)
    workflow="completed" if result in {"confirmed","refuted"} else ("not_current" if result=="not_current" else "in_progress")
    stamp=now_iso()
    con.execute("""UPDATE supplier_nazk_checks SET result=?,workflow_status=?,completed_at=?,result_at=?,result_by=?,
      updated_at=?,updated_by=? WHERE id=?""",
                (factual,workflow,stamp if workflow=="completed" else None,stamp if workflow=="completed" else None,
                 actor if workflow=="completed" else "",stamp,actor,check_id))
    waiting=any(x.get("status")=="waiting" for x in current.get("channels",{}).values())
    if result=="not_current": status,resolution="completed","nazk_not_current"
    elif result=="refuted": status,resolution="completed","nazk_refuted"
    elif result=="confirmed" and current["effective_active_count"]: status,resolution="ready_for_document","nazk_confirmed"
    elif result=="confirmed": status,resolution="cancelled","no_active_qualifications"
    else: status,resolution=("waiting_external" if waiting else "in_progress"),""
    terminal=status in TERMINAL
    con.execute("UPDATE operational_tasks SET status=?,resolution_code=?,resolved_at=?,resolved_by=?,updated_at=?,version=version+1 WHERE id=?",
                (status,resolution,now_iso() if terminal else None,actor if terminal else None,now_iso(),task_id))
    if result=="not_current" and "resolution_text" in {row[1] for row in con.execute("PRAGMA table_info(operational_tasks)")}:
        con.execute("UPDATE operational_tasks SET resolution_text=? WHERE id=?",("НАЗК · Не актуально",task_id))
    metadata={"result":result}
    if comment.strip(): metadata["comment"]=comment.strip()
    task_event={"confirmed":"nazk_result_confirmed","refuted":"nazk_result_refuted","insufficient":"nazk_result_insufficient","not_current":"nazk_result_not_current"}[result]
    check_event={"confirmed":"result_confirmed","refuted":"result_refuted","insufficient":"result_insufficient","not_current":"result_not_current"}[result]
    _event(con,task_id,task_event,actor,metadata=metadata)
    nazk_evidence.event(con,check_id,check_event,actor,{"task_id":task_id,**metadata})
    return detail(con,task_id)


def set_nazk_result(con,task_id,result,actor,comment=''):
    if nazk_v33.enabled():
        if not con.in_transaction: con.execute('BEGIN IMMEDIATE')
        current=detail(con,task_id)
        if current['task_type']=='nazk_check' and result=='refuted': nazk_v33.require_refuted(con,current['nazk_check_id'])
        elif current['task_type']=='nazk_check' and result=='confirmed':
            nazk_v33.capture(con,current['nazk_check_id'],nazk_v33.matches(con,current['nazk_current_state']['manager_name']))
    saved = _v329_set_nazk_result(con,task_id,result,actor,comment)
    if nazk_v33.enabled() and saved['task_type']=='nazk_check' and result=='refuted':
        reconciliation=nazk_v33.reconcile_historical_task(con,saved['nazk_check_id'],actor)
        saved=detail(con,task_id)
        covered=saved.get('nazk_record_coverage')or{}
        saved['save_result']={'operation':'check_completed','covered':sum(bool(v)for v in covered.values()),
                              'total':len(covered),'reconciliation':reconciliation}
    return saved



def _public_identity_event(row):
    item=dict(row);metadata=_loads(item.get('metadata'))
    metadata.pop('_protected',None)
    if item.get('event_type') in {'manager_identity_corrected','manager_identity_admin_corrected'}:
        metadata={key:metadata[key] for key in ('manager_id','unknown','review_required') if key in metadata and (type(metadata[key]) is bool if key!='manager_id' else type(metadata[key]) is int)}
        item['old_value']='';item['new_value']=''
    item['metadata']=metadata
    return item


def identity_audit_source_context(con,task_id):
    # Called only by the existing tasks.identity.audit-authorized route.
    row=con.execute("SELECT task_type FROM operational_tasks WHERE id=?",(task_id,)).fetchone()
    if not row:raise KeyError(task_id)
    return _raw_source_context(con,task_id) if row["task_type"]=="nazk_check" else {}


def identity_audit(con,task_id):
    # Only the separate, centrally authorized audit route exposes full values.
    detail(con,task_id)
    return [dict(row,metadata=_loads(row['metadata'])) for row in con.execute(
      "SELECT * FROM operational_task_events WHERE task_id=? AND event_type IN ('manager_identity_corrected','manager_identity_admin_corrected','historical_evidence_clarified','proof_identity_confirmed','document_version_recorded') ORDER BY id",(task_id,))]


def identity_document_choices(con,check_id):
    """Canonical references belonging to this check; no filename reconstruction."""
    return nazk_evidence.identity_choices(con,check_id)


def identity_document_reference(con,check_id,payload):
    kind=payload.get('identity_source_kind') or 'other'
    if kind not in {'existing','signature','certificate','other'}:raise ValueError('Оберіть джерело ідентифікації')
    reference={'kind':kind}
    if kind=='existing':
        refs=[(k,payload.get(k))for k in ('identity_evidence_id','identity_document_id')if payload.get(k)is not None]
        if len(refs)!=1 or type(refs[0][1])is not int:raise ValueError('Оберіть один наявний документ цієї перевірки')
        key,ident=refs[0];source='evidence'if key=='identity_evidence_id'else'document'
        item=next((x for x in identity_document_choices(con,check_id)if x['kind']==source and x['id']==ident),None)
        if not item:
            graph=nazk_evidence.canonical_graph(con,check_id)
            key=('e:'if source=='evidence'else'd:')+str(ident)
            root=graph['root_of'].get(key)
            # Stable canonical original IDs remain usable; arbitrary superseded
            # children are not accepted as a current identity document.
            if root==key:
                current=nazk_evidence.canonical_document(con,check_id,root,graph)
                item={'url':current.get('evidence_url')or current.get('uploaded_document_url')or current.get('url')}
        if not item:raise ValueError('Документ не належить цій перевірці або недоступний')
        reference.update(canonical_kind=source,canonical_id=ident)
        url=item['url']
    else:url=str(payload.get('identity_document_url')or'').strip()
    try:
        parsed=urlsplit(url)
        valid=parsed.scheme in ('http','https')and bool(parsed.hostname)and not parsed.username and not parsed.password and not any(ch.isspace()for ch in url)
    except ValueError:valid=False
    if not valid:raise ValueError('Зазначте коректне посилання на документ ідентифікації')
    if kind=='signature' and payload.get('signature_reviewed')is not True:raise ValueError('Підтвердьте ручну перевірку електронного підпису на сайті ЦЗО')
    if kind=='signature':reference['signature_reviewed']=True
    reference['title']=str(payload.get('identity_document_title')or'').strip()[:500]
    reference['url']=url
    return reference


def _v329_set_task_manager_tax_id(con,task_id,value,actor,*,payload=None,administrative=False):
    if not con.in_transaction:con.execute('BEGIN IMMEDIATE')
    current=detail(con,task_id);payload=payload or {}
    if not isinstance(payload,dict):raise ValueError('Потрібен об’єкт параметрів корекції')
    if current['task_type']!='nazk_check':raise ValueError('Дія доступна лише для НАЗК')
    terminal=current['status'] in TERMINAL
    if terminal and not administrative:raise ValueError('Завершена картка доступна лише для перегляду')
    reason=str(payload.get('reason') or '').strip()
    correction_source=str(payload.get('source') or 'Ручне уточнення УО').strip()
    if len(correction_source)>500:raise ValueError('Опис джерела надто довгий')
    if len(reason)>2000:raise ValueError('Причина корекції надто довга')
    if administrative and not reason:raise ValueError('Зазначте причину адміністративної корекції')
    source=_raw_source_context(con,task_id)
    check_id=int(source.get('nazk_check_id') or 0)
    check=con.execute('SELECT manager_id,manager_name,person_tax_id FROM supplier_nazk_checks WHERE id=?',(check_id,)).fetchone()
    if not check:raise ValueError('Не підтверджено зв’язок із перевіркою НАЗК')
    manager_id=check['manager_id']
    if manager_id is None and current.get('task_person_is_current'):manager_id=current.get('current_manager',{}).get('id')
    manager=con.execute('SELECT * FROM supplier_managers WHERE id=? AND '+('supplier_code' if nazk_v33.enabled() else 'DIGITS(supplier_code)')+'=?',(manager_id,current['supplier_code'] if nazk_v33.enabled() else _digits(current['supplier_code']))).fetchone()
    if not manager or not con.execute('SELECT NORMALIZE_NAME(?)=NORMALIZE_NAME(?)',(manager['manager_name'],check['manager_name'])).fetchone()[0]:raise ValueError('Особу перевірки не підтверджено')
    if not terminal and (not manager['is_current'] or not current.get('task_person_is_current')):raise ValueError('Поточний керівник змінився. Оновіть картку.')
    old=check['person_tax_id'] or manager['manager_tax_id'] or ''
    if payload:
        if payload.get('expected_manager_id')!=manager_id or payload.get('expected_version')!=current['version'] or payload.get('expected_tax_id')!=old:
            raise ValueError('Дані змінилися. Оновіть картку перед збереженням.')
        manager_value=manager['manager_tax_id'] or ''
        if ('expected_manager_tax_id' in payload and payload['expected_manager_tax_id']!=manager_value) or ('expected_manager_tax_id' not in payload and manager_value and manager_value!=payload.get('expected_tax_id')):
            raise ValueError('Дані керівника змінилися. Оновіть картку.')
    elif old:
        raise ValueError('Для зміни збереженого РНОКПП потрібне підтвердження актуальних даних')
    unknown=payload.get('unknown') is True
    digits='' if unknown else _digits(value)
    if not unknown and (len(digits)!=10 or len(set(digits))==1):raise ValueError('Зазначте дійсний РНОКПП із 10 цифр або явно оберіть «Невідомо»')
    initial_document=None
    if not administrative and not old and digits:
        if payload.get('identity_verified')is not True:raise ValueError('Свідомо підтвердьте документальну перевірку особи та РНОКПП')
        initial_document=identity_document_reference(con,check_id,payload)
        if initial_document['kind']=='other'and not initial_document.get('title')and not reason:
            raise ValueError('Зазначте назву або коротке обґрунтування іншого документа')
        correction_source='Ручне уточнення УО'
        reason=reason or {'signature':'Первинне внесення за перевіреним електронним підписом',
            'certificate':'Первинне внесення за довідкою НАЗК','existing':'Первинне внесення за наявним документом перевірки','other':'Первинне внесення за іншим документом'}[initial_document['kind']]
    if administrative:
        # Storage-boundary invariant: inherited/direct callers and both runtime
        # modes must pass the same documentary checks before any business write.
        document_ref=identity_document_reference(con,check_id,payload)
        document_url=document_ref['url']
        payload={**payload,'identity_document_url':document_url}
        if (payload.get('same_person_confirmed') is not True
                or not re.fullmatch(r'https?://[^\s]+',document_url)
                or not urlsplit(document_url).hostname):
            raise ValueError('Документально підтвердьте виправлення ідентифікатора тієї самої особи')
        if old!=digits and nazk_v33.proof_identity_keys(con,check_id) and payload.get('proof_identity_confirmed') is not True:
            raise ValueError('Окремо підтвердьте належність наявних доказів тій самій особі')
    elif old and not digits:
        raise ValueError('Зміну збереженого ідентифікатора виконайте як захищену корекцію тієї самої особи')
    elif old and digits and old!=digits:
        if not reason or payload.get('identity_verified') is not True:
            raise ValueError('Обґрунтуйте та явно підтвердьте документально встановлену зміну фізичної особи')
        change=nazk_v33.change_tax_identity(con,current['supplier_code'],digits,actor)
        _event(con,task_id,'manager_identity_changed',actor,metadata={'manager_id':change['manager_id'],'reason':reason})
        return detail(con,task_id)
    if digits==old and unknown==bool(source.get('rnokpp_unknown')) and correction_source==source.get('rnokpp_source','Ручне уточнення УО'):return current
    con.execute("""UPDATE supplier_managers SET manager_tax_id=?,manager_tax_id_source=?,
      manager_tax_id_verified_at=?,manager_tax_id_verified_by=?,updated_at=? WHERE id=?""",
       (digits,'operational_unknown' if unknown else 'operational_manual',''if unknown else now_iso(),''if unknown else actor,now_iso(),manager_id))
    # Do not use the old helper that puts a full tax ID in an ordinary event.
    con.execute('UPDATE supplier_nazk_checks SET person_tax_id=?,updated_at=?,updated_by=? WHERE id=?',(digits,now_iso(),actor,check_id))
    source['rnokpp_unknown']=unknown
    source['rnokpp_source']='Ручне уточнення УО'
    if terminal:source['identity_review_required']=True
    con.execute('UPDATE operational_tasks SET source_context=?,version=version+1,updated_at=? WHERE id=?',(_json(source),now_iso(),task_id))
    _event(con,task_id,'manager_identity_admin_corrected' if administrative else 'manager_identity_corrected',actor,
      metadata={'manager_id':manager_id,'unknown':unknown,'review_required':terminal,
                '_protected':{'old':old,'new':digits,'reason':reason,'source':correction_source,
                    'same_person_confirmed':administrative and payload.get('same_person_confirmed') is True,
                    'proof_identity_confirmed':payload.get('proof_identity_confirmed')is True,
                    'identity_document_url':document_ref['url']if administrative else initial_document['url']if initial_document else'',
                    'document_reference':document_ref if administrative else initial_document}})
    if administrative and old!=digits:
        nazk_v33.correct_proof_identity(con,check_id,digits,actor,payload)
    return detail(con,task_id)


@nazk_evidence.correlated
def set_task_manager_tax_id(con,task_id,value,actor,*,payload=None,administrative=False):
    before=detail(con,task_id)
    result=_v329_set_task_manager_tax_id(con,task_id,value,actor,payload=payload,administrative=administrative)
    if nazk_v33.enabled() and not administrative:
        nazk_v33.reconcile(con,result['supplier_code'],actor)
        result=detail(con,task_id)
    reconciliation=None
    if nazk_v33.enabled() and administrative and (payload or {}).get('same_person_confirmed')is True and (payload or {}).get('proof_identity_confirmed')is True:
        reconciliation=nazk_v33.reconcile_historical_task(con,result['nazk_check_id'],actor)
        result=detail(con,task_id)
    old=before.get('identity_edit_context',{}).get('value')or''
    current=result.get('identity_edit_context',{}).get('value')or''
    changed=result['version']!=before['version']
    result['identity_save_result']={'action':('filled'if not old and current else'corrected'if old!=current else'confirmed'if changed else'unchanged'),'changed':changed}
    if reconciliation is not None:result['identity_save_result']['reconciliation']=reconciliation
    return result



def select_nazk_record(con,task_id,payload,actor):
    import task_documents
    current=detail(con,task_id)
    if not isinstance(payload,dict):raise ValueError('Потрібен об’єкт параметрів вибору')
    if current['task_type']!='nazk_check' or current['status'] in TERMINAL:raise ValueError('Вибір запису недоступний у завершеній картці')
    if not current.get('task_person_is_current'):raise ValueError('Особа задачі більше не є поточним керівником')
    if payload.get('expected_version')!=current['version']:raise ValueError('Картка змінилася. Оновіть дані.')
    source=_raw_source_context(con,task_id);source['selected_nazk_record']=str(payload.get('source_id') or '')
    record=next((r for r in current.get('nazk_records',[]) if str(r.get('source_id'))==source['selected_nazk_record']),None)
    if not record:raise ValueError('Запис більше не пов’язаний з перевіркою')
    source['selected_nazk_record_fingerprint']=task_documents.record_fingerprint(record)
    task_documents._authority_record({**current,'source_context':source})
    con.execute('UPDATE operational_tasks SET source_context=?,version=version+1,updated_at=? WHERE id=?',(_json(source),now_iso(),task_id))
    _event(con,task_id,'nazk_authority_record_selected',actor,metadata={'source_id':source['selected_nazk_record'],'fingerprint':source['selected_nazk_record_fingerprint']})
    return detail(con,task_id)


def attach_blocking_decision(con,task_id,payload,actor):
    current=detail(con,task_id)
    if current["task_type"]!="warning_block": raise ValueError("Дія доступна лише для задачі блокування")
    if current['status'] in TERMINAL: raise ValueError('Реквізити завершеної задачі доступні лише для перегляду')
    values=[str(payload.get(k) or "").strip() for k in ("decision_date","protocol_number","prozorro_url","document_url","officer_note")]
    if not values[0]: raise ValueError("Зазначте дату рішення")
    try: date.fromisoformat(values[0])
    except ValueError: raise ValueError('Зазначте коректну дату рішення')
    if not values[1]: raise ValueError("Зазначте № рішення / протоколу")
    try:
        url=urlsplit(values[2]); host=(url.hostname or '').lower()
        valid=url.scheme in ('http','https') and (host=='prozorro.gov.ua' or host.endswith('.prozorro.gov.ua')) and not any(x.isspace() for x in values[2]) and not url.username
    except ValueError: valid=False
    if not valid: raise ValueError("Зазначте валідне посилання на рішення в Prozorro")
    previous=con.execute('SELECT * FROM operational_task_blocking_decisions WHERE task_id=?',(task_id,)).fetchone()
    if previous and previous['used_for_blocking'] and all(previous[k]==v for k,v in zip(('decision_date','protocol_number','prozorro_url','document_url','officer_note'),values)):
        return current
    con.execute("""INSERT INTO operational_task_blocking_decisions(task_id,decision_date,protocol_number,prozorro_url,document_url,officer_note,attached_at,attached_by,used_for_blocking)
      VALUES(?,?,?,?,?,?,?,?,1) ON CONFLICT(task_id) DO UPDATE SET decision_date=excluded.decision_date,protocol_number=excluded.protocol_number,
      prozorro_url=excluded.prozorro_url,document_url=excluded.document_url,officer_note=excluded.officer_note,attached_at=excluded.attached_at,attached_by=excluded.attached_by,used_for_blocking=1""",
      (task_id,*values,now_iso(),actor))
    _event(con,task_id,"protocol_decision_attached",actor,metadata={"protocol_number":values[1],"decision_date":values[0]})
    return detail(con,task_id)


def complete_legacy_blocking(con,task_id,actor):
    current=detail(con,task_id); d=current.get("blocking_decision") or {}
    if current["task_type"]!="warning_block" or current["status"] in TERMINAL: raise ValueError("Задачу не можна завершити")
    if current.get("blocking_factual_state")!="blocked": raise ValueError("Фактичний стан блокування не підтверджено")
    if not d.get("decision_date") or not d.get("protocol_number") or not re.match(r"^https?://",d.get("prozorro_url") or "",re.I):
        raise ValueError("Заповніть дату, номер і валідне посилання на рішення")
    stamp=now_iso(); con.execute("UPDATE operational_tasks SET status='completed',resolution_code='legacy_blocking_confirmed',resolved_at=?,resolved_by=?,updated_at=?,version=version+1 WHERE id=?",(stamp,actor,stamp,task_id))
    _event(con,task_id,"legacy_blocking_confirmed",actor)
    return detail(con,task_id)


def warning_marker_map(con, today=None):
    today=today or date.today().isoformat()
    return {row["report_id"]:{"task_id":row["task_id"],"status":row["status"],"blocking_end_date":row["blocking_end_date"],
      "blocking_start_date":row["blocking_start_date"],"protocol_number":row["protocol_number"],"protocol_date":row["protocol_date"],"used_for_blocking":True,
      "highlighting_active":bool(row["blocking_start_date"] and row["blocking_end_date"] and row["blocking_start_date"]<=today<=row["blocking_end_date"])} for row in con.execute("""SELECT v.report_id,w.task_id,t.status,
      JSON_EXTRACT(t.source_context,'$.blocking_start_date') blocking_start_date,
      JSON_EXTRACT(t.source_context,'$.blocking_end_date') blocking_end_date,d.protocol_number,d.decision_date protocol_date
      FROM operational_task_warnings w JOIN violation_reports v ON v.id=w.violation_report_id
      JOIN operational_tasks t ON t.id=w.task_id JOIN operational_task_blocking_decisions d ON d.task_id=t.id
      WHERE d.used_for_blocking=1""")}
