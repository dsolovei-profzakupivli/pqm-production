"""Canonical evidence/provenance storage for one supplier NAZK check cycle."""
from __future__ import annotations

import json
import sqlite3
import hashlib
import re
import uuid
from contextvars import ContextVar
from contextlib import contextmanager
from functools import wraps
from datetime import datetime, timezone
import nazk_registry_evidence

_operation = ContextVar('pqm_evidence_operation', default='')


def operation_id():
    return _operation.get()


@contextmanager
def operation():
    existing = operation_id()
    token = _operation.set(existing or str(uuid.uuid4()))
    try:
        yield operation_id()
    finally:
        _operation.reset(token)


def correlated(fn):
    @wraps(fn)
    def call(*args, **kwargs):
        with operation():
            return fn(*args, **kwargs)
    return call


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _columns(con: sqlite3.Connection, table: str) -> set[str]:
    return {str(row[1]) for row in con.execute(f"PRAGMA table_info({table})")}


def migrate(con: sqlite3.Connection) -> None:
    """Add canonical check-level storage and import legacy task evidence once."""
    if "supplier_nazk_checks" not in {
        str(row[0]) for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }:
        return

    additions = {
        "person_tax_id": "TEXT NOT NULL DEFAULT ''",
        "responsible_officer_id": "INTEGER REFERENCES authorized_officers(id)",
        "responsible_officer_name": "TEXT NOT NULL DEFAULT ''",
        "result_at": "TEXT",
        "result_by": "TEXT NOT NULL DEFAULT ''",
    }
    current = _columns(con, "supplier_nazk_checks")
    for field, definition in additions.items():
        if field not in current:
            con.execute(f"ALTER TABLE supplier_nazk_checks ADD COLUMN {field} {definition}")

    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS supplier_nazk_check_channels (
          check_id INTEGER NOT NULL REFERENCES supplier_nazk_checks(id) ON DELETE CASCADE,
          channel TEXT NOT NULL CHECK(channel IN ('supplier','nazk')),
          status TEXT NOT NULL DEFAULT 'not_sent',
          sent_at TEXT,
          document_number TEXT NOT NULL DEFAULT '',
          evidence_url TEXT NOT NULL DEFAULT '',
          comment TEXT NOT NULL DEFAULT '',
          recorded_at TEXT,
          recorded_by TEXT NOT NULL DEFAULT '',
          source_task_id TEXT,
          PRIMARY KEY(check_id,channel)
        );
        CREATE TABLE IF NOT EXISTS supplier_nazk_check_evidence (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          check_id INTEGER NOT NULL REFERENCES supplier_nazk_checks(id) ON DELETE CASCADE,
          evidence_type TEXT NOT NULL DEFAULT 'response',
          source TEXT NOT NULL DEFAULT 'other',
          evidence_date TEXT,
          document_number TEXT NOT NULL DEFAULT '',
          short_summary TEXT NOT NULL DEFAULT '',
          uploaded_document_name TEXT NOT NULL DEFAULT '',
          uploaded_document_url TEXT NOT NULL DEFAULT '',
          evidence_url TEXT NOT NULL DEFAULT '',
          comment TEXT NOT NULL DEFAULT '',
          information_result TEXT NOT NULL DEFAULT 'neutral',
          post_close INTEGER NOT NULL DEFAULT 0,
          recorded_at TEXT NOT NULL,
          recorded_by TEXT NOT NULL,
          updated_at TEXT,
          updated_by TEXT NOT NULL DEFAULT '',
          source_task_id TEXT,
          legacy_task_response_id INTEGER UNIQUE
        );
        CREATE INDEX IF NOT EXISTS ix_nazk_check_evidence_check
          ON supplier_nazk_check_evidence(check_id,recorded_at,id);
        """
    )

    channel_columns = _columns(con, "supplier_nazk_check_channels")
    if "source_task_id" not in channel_columns:
        con.execute("ALTER TABLE supplier_nazk_check_channels ADD COLUMN source_task_id TEXT")
    evidence_columns = _columns(con, "supplier_nazk_check_evidence")
    for field, definition in {
        "updated_at": "TEXT", "updated_by": "TEXT NOT NULL DEFAULT ''", "source_task_id": "TEXT"
    }.items():
        if field not in evidence_columns:
            con.execute(f"ALTER TABLE supplier_nazk_check_evidence ADD COLUMN {field} {definition}")

    tables = {str(row[0]) for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    check_columns = _columns(con, "supplier_nazk_checks")

    # Stable person snapshot: only the manager identity explicitly linked to this check.
    if "supplier_managers" in tables and "manager_id" in check_columns:
        manager_columns = _columns(con, "supplier_managers")
        if {"id", "manager_tax_id"} <= manager_columns:
            con.execute(
                """UPDATE supplier_nazk_checks AS c SET person_tax_id=COALESCE((
                     SELECT NULLIF(sm.manager_tax_id,'') FROM supplier_managers sm WHERE sm.id=c.manager_id
                   ),'') WHERE COALESCE(c.person_tax_id,'')='' AND c.manager_id IS NOT NULL"""
            )
    if {"result", "completed_at", "updated_by"} <= check_columns:
        con.execute(
            """UPDATE supplier_nazk_checks SET result_at=completed_at,result_by=updated_by
               WHERE result IN ('confirmed','refuted') AND result_at IS NULL"""
        )
    if {"operational_tasks", "operational_task_channels"} <= tables:
        con.execute(
            """INSERT INTO supplier_nazk_check_channels
               (check_id,channel,status,sent_at,document_number,evidence_url,comment,recorded_at,recorded_by,source_task_id)
               SELECT CAST(json_extract(t.source_context,'$.nazk_check_id') AS INTEGER),c.channel,c.status,
                      c.sent_at,COALESCE(c.outgoing_number,''),COALESCE(c.reference_url,''),
                      COALESCE(c.comment,''),c.recorded_at,COALESCE(c.recorded_by,''),t.id
               FROM operational_task_channels c JOIN operational_tasks t ON t.id=c.task_id
               WHERE t.task_type='nazk_check'
                 AND json_extract(t.source_context,'$.nazk_check_id') IS NOT NULL
               ON CONFLICT(check_id,channel) DO UPDATE SET
                 status=excluded.status,sent_at=excluded.sent_at,document_number=excluded.document_number,
                 evidence_url=excluded.evidence_url,comment=excluded.comment,recorded_at=excluded.recorded_at,
                 recorded_by=excluded.recorded_by,source_task_id=excluded.source_task_id
               WHERE supplier_nazk_check_channels.status='not_sent'
                 AND supplier_nazk_check_channels.recorded_at IS NULL"""
        )
        con.execute(
            """INSERT OR IGNORE INTO supplier_nazk_check_channels(check_id,channel)
               SELECT c.id,v.channel FROM supplier_nazk_checks c
               CROSS JOIN (SELECT 'supplier' channel UNION ALL SELECT 'nazk') v"""
        )

    if {"operational_tasks", "operational_task_responses"} <= tables:
        # Filter already imported responses before INSERT: OR IGNORE alone still
        # consumes AUTOINCREMENT IDs on conflicts during every shared task build.
        con.execute(
            """INSERT OR IGNORE INTO supplier_nazk_check_evidence
               (check_id,evidence_type,source,evidence_date,document_number,short_summary,
                uploaded_document_name,evidence_url,comment,information_result,post_close,
                recorded_at,recorded_by,source_task_id,legacy_task_response_id)
               SELECT CAST(json_extract(t.source_context,'$.nazk_check_id') AS INTEGER),'response',r.source,
                      r.response_date,COALESCE(r.incoming_number,''),COALESCE(r.summary,''),
                      COALESCE(r.document_reference,''),COALESCE(r.reference_url,''),'',
                      r.information_result,r.post_close,r.recorded_at,r.recorded_by,t.id,r.id
               FROM operational_task_responses r JOIN operational_tasks t ON t.id=r.task_id
               WHERE t.task_type='nazk_check'
                 AND json_extract(t.source_context,'$.nazk_check_id') IS NOT NULL
                 AND NOT EXISTS (
                   SELECT 1 FROM supplier_nazk_check_evidence e
                   WHERE e.legacy_task_response_id=r.id
                 )"""
        )

    if "operational_tasks" in tables and "authorized_officers" in tables:
        task_columns = _columns(con, "operational_tasks")
        officer_columns = _columns(con, "authorized_officers")
        if not ({"assigned_officer_id", "source_context", "task_type", "updated_at", "id"} <= task_columns
                and {"id", "full_name"} <= officer_columns):
            return
        con.execute(
            """UPDATE supplier_nazk_checks AS c SET
                 responsible_officer_id=COALESCE(c.responsible_officer_id,(
                   SELECT t.assigned_officer_id FROM operational_tasks t
                   WHERE t.task_type='nazk_check'
                     AND CAST(json_extract(t.source_context,'$.nazk_check_id') AS INTEGER)=c.id
                     AND t.assigned_officer_id IS NOT NULL
                   ORDER BY t.updated_at DESC,t.id DESC LIMIT 1)),
                 responsible_officer_name=CASE WHEN COALESCE(c.responsible_officer_name,'')<>''
                   THEN c.responsible_officer_name ELSE COALESCE((
                     SELECT ao.full_name FROM operational_tasks t
                     JOIN authorized_officers ao ON ao.id=t.assigned_officer_id
                     WHERE t.task_type='nazk_check'
                       AND CAST(json_extract(t.source_context,'$.nazk_check_id') AS INTEGER)=c.id
                     ORDER BY t.updated_at DESC,t.id DESC LIMIT 1),'') END"""
        )


def check_id_for_task(task: dict) -> int:
    source = task.get("source_context") or {}
    check_id = int(source.get("nazk_check_id") or 0)
    if not check_id:
        raise ValueError("Задачу не пов’язано з canonical НАЗК-перевіркою")
    return check_id


def get(con: sqlite3.Connection, check_id: int) -> dict:
    row = con.execute(
        """SELECT c.*,COALESCE(o.full_name,c.responsible_officer_name,'') responsible_uo_name
           FROM supplier_nazk_checks c LEFT JOIN authorized_officers o ON o.id=c.responsible_officer_id
           WHERE c.id=?""",
        (check_id,),
    ).fetchone()
    if not row:
        raise KeyError(check_id)
    result = dict(row)
    result["nazk_check_id"] = result["id"]
    result["person_name"] = result.get("manager_name") or ""
    result["person_rnokpp"] = result.get("person_tax_id") or ""
    result["result_actor"] = result.get("result_by") or ""
    result["responsible_officer"] = {
        "id": result.get("responsible_officer_id"),
        "name": result.get("responsible_uo_name") or "",
    }
    result["registry_records"] = nazk_registry_evidence.registry_records(con, check_id)
    result["registry_facts"] = result["registry_records"]
    result["registry_source_ids"] = [item["source_id"] for item in result["registry_records"]]
    result["channels"] = {item["channel"]: dict(item) for item in con.execute(
        "SELECT * FROM supplier_nazk_check_channels WHERE check_id=? ORDER BY channel", (check_id,)
    )}
    for channel_name, channel in result["channels"].items():
        channel["provenance"] = {
            "original_task_id": channel.get("source_task_id"),
            "original_channel": channel_name,
        }
    result["evidence"] = canonical_documents(con, check_id)
    for evidence in result["evidence"]:
        if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='nazk_v33_proofs'").fetchone():
            import nazk_v33
            facts = nazk_v33.check_records(con, check_id) or result['registry_records']
            evidence['covered_source_ids'] = [str(r['source_id']) for r in facts if any(nazk_v33.proof_covers(p,r) for p in evidence['proofs'])]
        else:
            evidence['proofs'] = []
        evidence["source_response_id"] = evidence.get("legacy_task_response_id")
        evidence["provenance"] = {
            "canonical_evidence_id": evidence.get("id"),
            "original_task_id": evidence.get("source_task_id"),
            "original_response_id": evidence.get("legacy_task_response_id"),
        }
    result["responses_info"] = result["evidence"]
    result["documents"] = [dict(item) for item in con.execute(
        """SELECT * FROM supplier_nazk_check_documents WHERE check_id=?
           ORDER BY created_at DESC,id DESC""", (check_id,)
    )]
    tables = {str(item[0]) for item in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    tasks = []
    if "operational_tasks" in tables:
        tasks = [dict(item) for item in con.execute(
            """SELECT id task_id,task_key,status,resolution_code,assigned_officer_id
               FROM operational_tasks WHERE task_type='nazk_check'
                 AND CAST(json_extract(source_context,'$.nazk_check_id') AS INTEGER)=?
               ORDER BY created_at,id""", (check_id,))]
    task_ids = [item["task_id"] for item in tasks]
    task_events = []
    if task_ids and "operational_task_events" in tables:
        marks = ",".join("?" for _ in task_ids)
        task_events = [dict(item) for item in con.execute(
            f"SELECT id event_id,task_id,event_type,created_at,actor FROM operational_task_events WHERE task_id IN ({marks}) ORDER BY id",
            task_ids)]
    check_events = ([dict(item) for item in con.execute(
        "SELECT id event_id,event_type,event_at,event_by FROM supplier_nazk_check_events WHERE check_id=? ORDER BY id",
        (check_id,))] if "supplier_nazk_check_events" in tables else [])
    result["provenance"] = {
        "operational_tasks": tasks,
        "task_response_ids": [item.get("legacy_task_response_id") for item in result["evidence"]
                              if item.get("legacy_task_response_id") is not None],
        "channel_sources": [{"channel": key, "task_id": value.get("source_task_id")}
                            for key, value in result["channels"].items() if value.get("source_task_id")],
        "task_events": task_events,
        "check_events": check_events,
    }
    return result


def event(con: sqlite3.Connection, check_id: int, event_type: str, actor: str, details: dict | None = None) -> None:
    details = dict(details or {})
    if operation_id(): details['operation_id'] = operation_id()
    con.execute(
        """INSERT INTO supplier_nazk_check_events
           (check_id,event_type,event_at,event_by,details_json) VALUES (?,?,?,?,?)""",
        (check_id,event_type,now_iso(),actor,json.dumps(details,ensure_ascii=False)),
    )


def set_responsible_officer(
    con: sqlite3.Connection, check_id: int, officer_id: int | None, actor: str, timestamp: str | None = None
) -> None:
    stamp = timestamp or now_iso()
    officer = None
    if officer_id:
        officer = con.execute(
            "SELECT id,full_name FROM authorized_officers WHERE id=? AND active=1", (officer_id,)
        ).fetchone()
        if not officer:
            raise ValueError("Оберіть активну УО")
    old = con.execute(
        "SELECT responsible_officer_id,responsible_officer_name FROM supplier_nazk_checks WHERE id=?", (check_id,)
    ).fetchone()
    if not old:
        raise KeyError(check_id)
    new_id = int(officer["id"]) if officer else None
    new_name = str(officer["full_name"]) if officer else ""
    if old["responsible_officer_id"] == new_id and str(old["responsible_officer_name"] or "") == new_name:
        return
    con.execute(
        """UPDATE supplier_nazk_checks SET responsible_officer_id=?,responsible_officer_name=?,
           updated_at=?,updated_by=? WHERE id=?""", (new_id, new_name, stamp, actor, check_id)
    )
    con.execute(
        """INSERT INTO supplier_nazk_check_events
           (check_id,event_type,event_at,event_by,details_json) VALUES (?,?,?,?,?)""",
        (check_id, "responsible_uo_changed", stamp, actor,
         json.dumps({"old_officer_id": old["responsible_officer_id"], "new_officer_id": new_id,
                     "old_name": old["responsible_officer_name"], "new_name": new_name}, ensure_ascii=False)),
    )


def set_person_tax_id(
    con: sqlite3.Connection, check_id: int, value: str, actor: str, timestamp: str | None = None
) -> None:
    stamp = timestamp or now_iso()
    con.execute(
        "UPDATE supplier_nazk_checks SET person_tax_id=?,updated_at=?,updated_by=? WHERE id=?",
        (value, stamp, actor, check_id),
    )
    con.execute(
        """INSERT INTO supplier_nazk_check_events
           (check_id,event_type,event_at,event_by,details_json) VALUES (?,?,?,?,?)""",
        (check_id, "person_tax_id_recorded", stamp, actor,
         json.dumps({"person_tax_id": value}, ensure_ascii=False)),
    )


def record_channel(
    con: sqlite3.Connection, check_id: int, channel: str, payload: dict, actor: str,
    source_task_id: str | None = None,
) -> None:
    stamp = now_iso()
    con.execute(
        """INSERT INTO supplier_nazk_check_channels
           (check_id,channel,status,sent_at,document_number,evidence_url,comment,recorded_at,recorded_by,source_task_id)
           VALUES (?,?,'waiting',?,?,?,?,?,?,?) ON CONFLICT(check_id,channel) DO UPDATE SET
           status='waiting',sent_at=excluded.sent_at,document_number=excluded.document_number,
           evidence_url=excluded.evidence_url,comment=excluded.comment,
           recorded_at=excluded.recorded_at,recorded_by=excluded.recorded_by,
           source_task_id=COALESCE(excluded.source_task_id,supplier_nazk_check_channels.source_task_id)""",
        (check_id, channel, str(payload.get("sent_at") or "").strip(),
         str(payload.get("outgoing_number") or "").strip(),
         str(payload.get("reference_url") or "").strip(),
         str(payload.get("comment") or "").strip(), stamp, actor, source_task_id),
    )


def add_evidence(
    con: sqlite3.Connection, check_id: int, payload: dict, actor: str, *, post_close: bool,
    source_task_id: str | None = None,
) -> int:
    stamp = now_iso()
    cursor = con.execute(
        """INSERT INTO supplier_nazk_check_evidence
           (check_id,evidence_type,source,evidence_date,document_number,short_summary,
            uploaded_document_name,uploaded_document_url,evidence_url,comment,information_result,
            post_close,recorded_at,recorded_by,source_task_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (check_id, str(payload.get("evidence_type") or "response").strip(),
         str(payload.get("source") or "other").strip(), str(payload.get("response_date") or "").strip(),
         str(payload.get("incoming_number") or "").strip(), str(payload.get("summary") or "").strip(),
         str(payload.get("uploaded_document_name") or payload.get("document_reference") or "").strip(),
         str(payload.get("uploaded_document_url") or "").strip(),
         str(payload.get("reference_url") or "").strip(), str(payload.get("comment") or "").strip(),
         str(payload.get("information_result") or "neutral").strip(), int(post_close), stamp, actor,
         source_task_id),
    )
    return int(cursor.lastrowid)


def update_evidence(
    con: sqlite3.Connection, check_id: int, evidence_id: int, payload: dict, actor: str
) -> tuple[dict, dict]:
    if not con.in_transaction:con.execute('BEGIN IMMEDIATE')
    # The storage boundary also protects direct/legacy callers.
    protected=con.execute("SELECT 1 FROM nazk_v33_proofs WHERE evidence_id=? AND check_id=? LIMIT 1",(evidence_id,check_id)).fetchone() if con.execute("SELECT 1 FROM sqlite_master WHERE type='table'AND name='nazk_v33_proofs'").fetchone() else None
    terminal=con.execute("SELECT workflow_status FROM supplier_nazk_checks WHERE id=?",(check_id,)).fetchone()
    if protected or (terminal and terminal[0]in ('completed','legacy_archived')):
        raise ValueError('Використаний доказ захищений; додайте append-only уточнення зі збереженням історії')
    row = con.execute(
        "SELECT * FROM supplier_nazk_check_evidence WHERE id=? AND check_id=?", (evidence_id, check_id)
    ).fetchone()
    if not row:
        raise KeyError(evidence_id)
    old = dict(row)
    values = {
        "source": str(payload.get("source", old["source"]) or "").strip(),
        "evidence_date": str(payload.get("response_date", old["evidence_date"]) or "").strip(),
        "document_number": str(payload.get("incoming_number", old["document_number"]) or "").strip(),
        "short_summary": str(payload.get("summary", old["short_summary"]) or "").strip(),
        "uploaded_document_name": str(payload.get("document_reference", old["uploaded_document_name"]) or "").strip(),
        "evidence_url": str(payload.get("reference_url", old["evidence_url"]) or "").strip(),
        "comment": str(payload.get("comment", old["comment"]) or "").strip(),
        "information_result": str(payload.get("information_result", old["information_result"]) or "neutral").strip(),
    }
    con.execute(
        """UPDATE supplier_nazk_check_evidence SET source=?,evidence_date=?,document_number=?,
           short_summary=?,uploaded_document_name=?,evidence_url=?,comment=?,information_result=?,
           updated_at=?,updated_by=? WHERE id=? AND check_id=?""",
        (*values.values(), now_iso(), actor, evidence_id, check_id),
    )
    return old, dict(con.execute(
        "SELECT * FROM supplier_nazk_check_evidence WHERE id=?", (evidence_id,)
    ).fetchone())


def canonical_graph(con, check_id):
    """Typed explicit version edges only; neither filenames nor dates identify a root."""
    evidence = {int(r['id']): dict(r) for r in con.execute(
        'SELECT * FROM supplier_nazk_check_evidence WHERE check_id=? ORDER BY id', (check_id,))}
    documents = {int(r['id']): dict(r) for r in con.execute(
        'SELECT * FROM supplier_nazk_check_documents WHERE check_id=? ORDER BY id', (check_id,))}
    nodes = {**{'e:'+str(i): r for i, r in evidence.items()},
             **{'d:'+str(i): r for i, r in documents.items()}}
    parent, heads, revisions, events, explicit_proofs = {}, {}, {}, {}, {}
    processing, processing_proofs, edits = {}, {}, {}

    def root(key):
        seen = set()
        while key in parent:
            if key in seen:
                raise ValueError('Циклічний зв’язок версій документа')
            seen.add(key)
            key = parent[key]
        return key

    for row in con.execute('SELECT * FROM supplier_nazk_check_events WHERE check_id=? ORDER BY id', (check_id,)):
        row = dict(row)
        try:
            details = json.loads(row['details_json'] or '{}')
        except (TypeError, ValueError):
            continue
        if not isinstance(details, dict):
            continue
        kind = row['event_type']
        if kind == 'information_processed_v332' and type(details.get('evidence_id')) is int:
            if isinstance(details.get('before'),dict):
                edits.setdefault(details['evidence_id'],[]).append({'before':details['before'],
                    'processing':processing.get(details['evidence_id'],{}),'at':row['event_at'],
                    'actor':row['event_by'],'operation_id':details.get('operation_id'),'event_id':row['id']})
            processing[details['evidence_id']] = {**details.get('information', {}),
                'processed_at': row['event_at'], 'processed_by': row['event_by']}
            if isinstance(details.get('proof_ids'),list):
                processing_proofs[details['evidence_id']]=(row['id'],set(details['proof_ids']))
        if kind not in ('historical_evidence_clarified', 'document_version_recorded'):
            continue
        eid = details.get('evidence_id')
        if type(eid) is not int or 'e:'+str(eid) not in nodes:
            raise ValueError('Версію документа не підтверджено в цій перевірці')
        child = 'e:'+str(eid)
        if kind == 'document_version_recorded':
            original = str(details.get('canonical_root_key') or '')
            previous = str(details.get('previous_key') or '')
            if original not in nodes or root(original) != original:
                raise ValueError('Не підтверджено canonical root документа')
            if previous != heads.get(original, original):
                raise ValueError('Попередня версія документа не відповідає історії')
        else:
            e, d = details.get('original_evidence_id'), details.get('original_document_id')
            if (type(e) is int) == (type(d) is int):
                raise ValueError('Неоднозначний первинний документ уточнення')
            original = ('e:'+str(e)) if type(e) is int else ('d:'+str(d))
            if original not in nodes:
                raise ValueError('Первинний документ не належить цій перевірці')
            original = root(original)
        if child == original or child in parent:
            raise ValueError('Повторний або циклічний зв’язок версії документа')
        parent[child] = original
        heads[original] = child
        revisions[original] = row['id']
        events.setdefault(original, []).append({**row, 'details': details})
        if isinstance(details.get('proof_ids'), list):
            proof_ids = details['proof_ids']
            if any(type(i) is not int for i in proof_ids):
                raise ValueError('Некоректний зв’язок версії з доказом')
            if proof_ids:
                found = {r[0] for r in con.execute('SELECT id FROM nazk_v33_proofs WHERE check_id=? AND id IN ('+
                    ','.join('?' for _ in proof_ids)+')', [check_id, *proof_ids])}
                if found != set(proof_ids):
                    raise ValueError('Доказ версії не належить цій перевірці')
            explicit_proofs[original] = set(proof_ids)
    roots = {key for key in nodes if key not in parent}
    root_of = {key: root(key) for key in nodes}
    proofs = ([dict(r) for r in con.execute('SELECT * FROM nazk_v33_proofs WHERE check_id=? ORDER BY id', (check_id,))]
              if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='nazk_v33_proofs'").fetchone() else [])
    active_by_root = {}
    for key in roots:
        head=heads.get(key,key)
        processed=processing_proofs.get(int(head[2:])) if head.startswith('e:') else None
        if processed and processed[0]>revisions.get(key,0):
            if not processed[1].issubset({p['id']for p in proofs}):
                raise ValueError('Опрацювання посилається на сторонній доказ')
            active_by_root[key]=processed[1]
        elif key in explicit_proofs:
            active_by_root[key] = explicit_proofs[key]
        else:
            active_by_root[key] = {p['id'] for p in proofs if p.get('evidence_id') is not None
                and root_of.get('e:'+str(p['evidence_id'])) == key}
    active_ids = set().union(*active_by_root.values()) if active_by_root else set()
    active_ids.update(p['id'] for p in proofs if p.get('evidence_id') is None)
    check=dict(con.execute('SELECT *FROM supplier_nazk_checks WHERE id=?',(check_id,)).fetchone())
    manager=con.execute('SELECT *FROM supplier_managers WHERE id=?',(check['manager_id'],)).fetchone()
    return {'check_id': check_id, 'check':check,'manager':dict(manager)if manager else{},'edits':edits,
            'nodes': nodes, 'root_of': root_of, 'roots': roots,
            'heads': heads, 'revisions': revisions, 'events': events, 'processing': processing,
            'proofs': proofs, 'active_by_root': active_by_root, 'active_proof_ids': active_ids}


def canonical_document(con, check_id, root_key, graph=None):
    graph = graph or canonical_graph(con, check_id)
    if not re.fullmatch(r'[ed]:[1-9][0-9]*', str(root_key)) or root_key not in graph['roots']:
        raise ValueError('Документ не належить цій перевірці')
    current_key = graph['heads'].get(root_key, root_key)
    row = dict(graph['nodes'][current_key])
    versions = [key for key in graph['nodes'] if graph['root_of'][key] == root_key]
    token = hashlib.sha256(json.dumps({'root': root_key, 'head': current_key,
        'event': graph['revisions'].get(root_key, 0), 'row': row}, ensure_ascii=False,
        sort_keys=True).encode()).hexdigest()
    if current_key.startswith('d:'):
        row = {**row, 'evidence_date': row.get('document_date'), 'evidence_url': row.get('url'),
               'uploaded_document_name': row.get('title'), 'short_summary': '', 'comment': '',
               'recorded_at': row.get('created_at'), 'recorded_by': row.get('created_by'),
               'information_result': 'refutes' if row.get('document_type') in
                   ('qualification_certificate', 'documentary_refutation') else 'neutral'}
    active = graph['active_by_root'].get(root_key, set())
    row['proofs'] = [{k: p[k] for k in ('id','kind','certificate_date','source_id','fingerprint')}
        for p in graph['proofs'] if p['id'] in active]
    row['processing'] = graph['processing'].get(row['id'], {}) if current_key.startswith('e:') else {}
    if not row['processing'] and row['proofs']:
        certificate = next((p for p in row['proofs'] if p['kind'] == 'certificate'), None)
        row['processing'] = {'information_source': 'certificate' if certificate else 'other',
            'information_result': 'refutes', 'certificate_date': certificate['certificate_date'] if certificate else '',
            'record_ids': sorted({str(p['source_id']) for p in row['proofs'] if p['source_id']})}
    row.update(canonical_root_key=root_key, canonical_current_key=current_key,
        canonical_version=token, canonical_kind='evidence' if current_key.startswith('e:') else 'document',
        canonical_id=int(current_key[2:]), canonical_root_id=int(root_key[2:]),
        canonical_version_count=len(versions)+sum(len(graph['edits'].get(int(key[2:]),[]))for key in versions if key.startswith('e:')), canonical_versions=[{
            'document':dict(graph['nodes'][key]),'key': key, 'date': graph['nodes'][key].get('evidence_date', graph['nodes'][key].get('document_date')),
            'number': graph['nodes'][key].get('document_number'),
            'url': graph['nodes'][key].get('evidence_url') or graph['nodes'][key].get('uploaded_document_url') or graph['nodes'][key].get('url'),
            'actor': graph['nodes'][key].get('recorded_by', graph['nodes'][key].get('created_by')),
            'at': graph['nodes'][key].get('recorded_at', graph['nodes'][key].get('created_at')),
            'current': key == current_key} for key in versions])
    usage=document_usage(con,check_id,root_key,graph)
    row['used_for_final_decisions']=bool(usage)or graph['check']['workflow_status']=='completed'
    row['canonical_edit_context']={k:graph['check'][k]for k in ('manager_id','person_tax_id')}
    row['canonical_edit_context']['manager_tax_id']=graph['manager'].get('manager_tax_id')or''
    if graph['check']['workflow_status']=='completed'and not graph['check'].get('person_tax_id'):
        import nazk_v33
        row['canonical_edit_context']['historical_identity']=nazk_v33.document_bound_historical_identity(con,graph['check'],root_key,graph)
    row['canonical_edit_history']=[e for key in versions if key.startswith('e:')for e in graph['edits'].get(int(key[2:]),[])]
    return row


def canonical_documents(con, check_id):
    graph = canonical_graph(con, check_id)
    return [canonical_document(con, check_id, key, graph) for key in
            sorted(graph['roots'], key=lambda key: (key[0], int(key[2:]))) ]


def effective_proof_ids(con, check_id, graph=None):
    return (graph or canonical_graph(con, check_id))['active_proof_ids']


def identity_choices(con, check_id):
    return [{'kind': row['canonical_kind'], 'id': row['canonical_id'],
        'url': row.get('evidence_url') or row.get('uploaded_document_url') or row.get('url'),
        'number': row.get('document_number'), 'date': row.get('processing', {}).get('certificate_date') or row.get('evidence_date'),
        'title': row.get('uploaded_document_name') or row.get('short_summary') or row.get('title') or 'Наявний документ',
        'canonical_root_key': row['canonical_root_key'], 'canonical_version': row['canonical_version']}
        for row in canonical_documents(con, check_id)
        if row.get('evidence_url') or row.get('uploaded_document_url') or row.get('url')]


def document_usage(con,check_id,root_key,graph=None):
    graph=graph or canonical_graph(con,check_id)
    ids={str(i)for i in graph['active_by_root'].get(root_key,set())}
    if root_key.startswith('d:'):ids.add('qualification:'+str(check_id))
    if 'usage_rows'not in graph:
        all_ids={str(p['id'])for p in graph['proofs']}|{'qualification:'+str(check_id)}
        marks=','.join('?'for _ in all_ids)
        graph['usage_rows']=[dict(r)for r in con.execute("""SELECT t.id,t.supplier_code,t.status,t.version,t.source_context
          FROM operational_tasks t WHERE t.task_type='nazk_check'AND
          ((?AND CAST(json_extract(t.source_context,'$.nazk_check_id')AS INTEGER)=?)OR
           (t.status IN ('completed','cancelled')AND EXISTS(SELECT 1 FROM json_tree(t.source_context)j WHERE j.key='proof_id'AND CAST(j.atom AS TEXT)IN ("""+
          marks+')))) ORDER BY t.id',[graph['check']['workflow_status']=='completed',check_id,*sorted(all_ids)])]
        graph['coverage_events']={}
        for raw in con.execute("SELECT check_id,details_json FROM supplier_nazk_check_events WHERE event_type='cycle_covered_by_documentary_results'AND EXISTS(SELECT 1 FROM json_tree(details_json)j WHERE j.path LIKE '$.coverage%'AND CAST(j.atom AS TEXT)IN ("+marks+'))',[*sorted(all_ids)]):
            graph['coverage_events'].setdefault(raw['check_id'],[]).append(json.loads(raw['details_json']).get('coverage',{}))
        if graph['coverage_events']:
            cids=list(graph['coverage_events']);found={r['id']for r in graph['usage_rows']}
            graph['usage_rows'].extend(dict(r)for r in con.execute("SELECT id,supplier_code,status,version,source_context FROM operational_tasks WHERE task_type='nazk_check'AND status IN ('completed','cancelled')AND CAST(json_extract(source_context,'$.nazk_check_id')AS INTEGER)IN ("+','.join('?'for _ in cids)+')',cids)if r['id']not in found)
    result=[]
    for row in graph['usage_rows']:
        context=json.loads(row['source_context']);refs=[]
        for values in(context.get('historical_coverage')or{}).get('records',{}).values():refs.extend(values)
        refs.extend(context.get('used_proof_refs')or[])
        for saved in graph['coverage_events'].get(context.get('nazk_check_id'),[]):
            refs.extend({'proof_id':p}for values in saved.values()for p in values)
        used=[r for r in refs if str(r.get('proof_id'))in ids]
        origin=context.get('nazk_check_id')==check_id and graph['check']['workflow_status']=='completed'
        if origin or used:result.append({'task_id':row['id'],'supplier_code':row['supplier_code'],
            'status':row['status'],'version':row['version'],'proof_refs':used,'source_check':origin})
    return result
