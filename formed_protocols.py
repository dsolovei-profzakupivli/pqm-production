"""Versioned generated documents. Legacy markers never reconstruct membership."""
import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

def stamp():
    return datetime.now(timezone.utc).isoformat()

def migrate(con):
    con.executescript('''
    CREATE TABLE IF NOT EXISTS formed_protocols (
      id TEXT PRIMARY KEY, protocol_number TEXT NOT NULL, protocol_date TEXT NOT NULL,
      officer TEXT NOT NULL, series_key TEXT NOT NULL, version INTEGER NOT NULL,
      status TEXT NOT NULL CHECK(status IN ('active','cancelled','superseded')),
      created_at TEXT NOT NULL, created_by TEXT NOT NULL,
      cancelled_at TEXT, cancelled_by TEXT, reason TEXT,
      document_path TEXT NOT NULL, document_sha256 TEXT NOT NULL,
      count_all INTEGER NOT NULL, count_admitted INTEGER NOT NULL, count_rejected INTEGER NOT NULL,
      CHECK(count_all=count_admitted+count_rejected), UNIQUE(series_key,version));
    CREATE TABLE IF NOT EXISTS formed_protocol_members (
      protocol_id TEXT NOT NULL REFERENCES formed_protocols(id),
      submission_id TEXT NOT NULL REFERENCES submissions(id),
      position INTEGER NOT NULL, snapshot_json TEXT NOT NULL,
      active INTEGER NOT NULL CHECK(active IN (0,1)),
      PRIMARY KEY(protocol_id,submission_id));
    CREATE UNIQUE INDEX IF NOT EXISTS formed_protocol_active_submission
      ON formed_protocol_members(submission_id) WHERE active=1;
    CREATE UNIQUE INDEX IF NOT EXISTS formed_protocol_active_series
      ON formed_protocols(series_key) WHERE status='active';
    ''')

def active(con, sid):
    row=con.execute('''SELECT p.* FROM formed_protocol_members m JOIN formed_protocols p ON p.id=m.protocol_id
      WHERE m.submission_id=? AND m.active=1 AND p.status='active' ''',(sid,)).fetchone()
    return dict(row) if row else None

def pending(con,sid):
    row=con.execute('''SELECT COALESCE(q.status,'pending') status FROM submissions s
      LEFT JOIN qualifications q ON q.id=s.qualification_id WHERE s.id=?''',(sid,)).fetchone()
    if not row or row['status']!='pending':
        raise ValueError(f'Заявка {sid}: операція дозволена лише у статусі «Очікує рішення»')

def legacy(con,sid):
    row=con.execute('''SELECT generated_protocol_number,generated_protocol_date,
      generated_protocol_decision,protocol_generated_at FROM application_fields WHERE submission_id=?''',(sid,)).fetchone()
    return dict(row) if row and any(row) and not active(con,sid) else None

def available(con,sid):
    pending(con,sid)
    current=active(con,sid)
    if current:
        raise ValueError(f'Заявка {sid} вже включена до протоколу № {current["protocol_number"]} ({current["id"]}). Спочатку скасуйте формування.')
    if legacy(con,sid):
        raise ValueError(f'Заявка {sid}: Legacy — сформований раніше. Спочатку підтвердьте скасування старої позначки.')

def audit(con,sid,user,field,old,new):
    con.execute('''INSERT INTO audit_log(submission_id,changed_at,changed_by,field_name,old_value,new_value)
      VALUES (?,?,?,?,?,?)''',(sid,stamp(),user,field,old,new))

def clear_markers(con,sid):
    con.execute("""UPDATE application_fields SET generated_protocol_number='',generated_protocol_date='',
      generated_protocol_decision='',protocol_generated_at='' WHERE submission_id=?""",(sid,))

def release_legacy(con,sid,user,confirmed,reason):
    if confirmed is not True or not str(reason).strip():
        raise ValueError('Потрібне явне підтвердження і причина скасування legacy-позначки')
    pending(con,sid)
    if active(con,sid): raise ValueError('Ця заявка має новий сформований протокол. Скасуйте його через модалку протоколу.')
    old=legacy(con,sid)
    if not old: raise ValueError('Legacy-позначки немає або її вже скасовано')
    audit(con,sid,user,'legacy_protocol_cancelled',json.dumps(old,ensure_ascii=False),str(reason))
    clear_markers(con,sid)
    return {'cancelled':True,'submission_id':sid}

def document_info(record, directory=None):
    relative=record.pop('document_path')
    record['filename']=Path(relative).name
    target=(Path(directory)/relative).resolve() if directory is not None else None
    record['document_available']=bool(target and target.is_relative_to(Path(directory).resolve()) and target.is_file())
    record['download_url']='/api/protocol/formed/'+quote(record['id'])+'/download' if record['document_available'] else None
    return record

def detail(con,pid,directory=None):
    row=con.execute('SELECT * FROM formed_protocols WHERE id=?',(pid,)).fetchone()
    if not row: raise ValueError('Сформований протокол не знайдено')
    out=dict(row)
    out['items']=[json.loads(r[0]) for r in con.execute('SELECT snapshot_json FROM formed_protocol_members WHERE protocol_id=? ORDER BY position',(pid,))]
    document_info(out,directory)
    # Connected formations through actual immutable membership, never number/date or audit.
    records=con.execute('''WITH RECURSIVE linked(id) AS (
      SELECT id FROM formed_protocols WHERE id=?
      UNION
      SELECT b.protocol_id FROM linked l
        JOIN formed_protocol_members a ON a.protocol_id=l.id
        JOIN formed_protocol_members b ON b.submission_id=a.submission_id
    ) SELECT p.* FROM formed_protocols p JOIN linked l ON l.id=p.id ORDER BY p.created_at,p.id''',(pid,)).fetchall()
    out['history']=[]
    for row in records:
        entry=document_info(dict(row),directory)
        entry['items']=[json.loads(r[0]) for r in con.execute(
          'SELECT snapshot_json FROM formed_protocol_members WHERE protocol_id=? ORDER BY position',(entry['id'],))]
        out['history'].append(entry)
    return out

def cancel(con,pid,user,confirmed,reason):
    if confirmed is not True or not str(reason).strip(): raise ValueError('Потрібне явне підтвердження і причина скасування')
    record=detail(con,pid)
    if record['status']!='active': raise ValueError('Формування вже скасовано')
    for item in record['items']: pending(con,item['id'])
    con.execute("UPDATE formed_protocols SET status='cancelled',cancelled_at=?,cancelled_by=?,reason=? WHERE id=?",(stamp(),user,str(reason),pid))
    con.execute('UPDATE formed_protocol_members SET active=0 WHERE protocol_id=?',(pid,))
    for item in record['items']:
        clear_markers(con,item['id'])
        audit(con,item['id'],user,'formed_protocol_cancelled',pid,str(reason))
    return {'cancelled':True,'protocol_id':pid,'total':len(record['items'])}

PROTECTED={'protocol_number','protocol_date','protocol_officer','protocol_decision','protocol_remarks',
           'manager_name','compliance_status','compliance_comments','document_package'}

def guard_edit(con,sid,payload):
    row=con.execute('SELECT * FROM application_fields WHERE submission_id=?',(sid,)).fetchone()
    if not row or not any(k in payload and str(payload[k] or '')!=str(row[k] or '') for k in PROTECTED): return
    if active(con,sid) or legacy(con,sid):
        raise ValueError('Спочатку скасуйте формування протоколу / legacy-позначку. Реквізити та рішення не змінено.')

def create(con,items,document_payload,directory,builder,user,*,files=None):
    """Caller holds BEGIN IMMEDIATE from validation until successful commit."""
    ids=[x['id'] for x in items]
    if not ids or len(ids)!=len(set(ids)): raise ValueError('Потрібен непорожній склад без дублікатів')
    for sid in ids: available(con,sid)
    # Never allow a concurrent PATCH between readiness and the locked snapshot.
    for item in items:
        row=con.execute('SELECT * FROM application_fields WHERE submission_id=?',(item['id'],)).fetchone()
        if not row or any(str(row[k] or '')!=str(item.get("stored_protocol_officer" if k == "protocol_officer" and "stored_protocol_officer" in item else k) or '') for k in PROTECTED):
            raise ValueError('Дані заявки змінилися. Повторіть перевірку готовності протоколу.')
    number=document_payload['protocol_number'];date=document_payload['protocol_date'];officer=document_payload['officer']
    try:
        parsed=datetime.strptime(date,'%Y-%m-%d') if re.fullmatch(r'\d{4}-\d{2}-\d{2}',date) else datetime.strptime(date,'%d.%m.%Y')
    except (ValueError,TypeError): raise ValueError('Некоректна дата протоколу: використайте dd.mm.yyyy або yyyy-mm-dd')
    display_date=parsed.strftime('%d.%m.%Y')
    key=json.dumps([number,display_date,officer],ensure_ascii=False)
    if con.execute("SELECT 1 FROM formed_protocols WHERE series_key=? AND status='active'",(key,)).fetchone():
        raise ValueError('Протокол із цими реквізитами вже активний. Спочатку скасуйте його формування.')
    version=con.execute('SELECT COALESCE(MAX(version),0)+1 FROM formed_protocols WHERE series_key=?',(key,)).fetchone()[0]
    pid=uuid.uuid4().hex
    safe=re.sub(r'[<>:"/\\|?*\x00-\x1f]','_',str(number)).strip(' .') or 'protocol'
    filename=f'Протокол № {safe} від {display_date}.docx'
    relative=Path('_formed')/pid/filename
    output=files.reserve('formed',pid,relative) if files else Path(directory)/relative
    try:
        if files: builder(document_payload,output,files=files)
        else: builder(document_payload,output)  # Legacy direct-call ABI.
    except BaseException as primary:
        if files: files.capture(output,primary)
        raise
    else:
        if files: files.capture(output)
    if not output.is_file() or not output.stat().st_size: raise ValueError('DOCX не створено')
    with output.open('rb') as stream: digest=hashlib.file_digest(stream,'sha256').hexdigest()
    created=stamp();admitted=sum(x['protocol_decision']=='admit' for x in items);rejected=sum(x['protocol_decision']=='reject' for x in items)
    con.execute('''INSERT INTO formed_protocols(id,protocol_number,protocol_date,officer,series_key,version,status,
      created_at,created_by,document_path,document_sha256,count_all,count_admitted,count_rejected)
      VALUES (?,?,?,?,?,?,'active',?,?,?,?,?,?,?)''',(pid,number,date,officer,key,version,created,user,str(relative),digest,len(items),admitted,rejected))
    for position,item in enumerate(items):
        con.execute('INSERT INTO formed_protocol_members VALUES (?,?,?,?,1)',(pid,item['id'],position,json.dumps(item,ensure_ascii=False)))
        con.execute('''UPDATE application_fields SET generated_protocol_number=?,generated_protocol_date=?,
          generated_protocol_decision=protocol_decision,protocol_generated_at=? WHERE submission_id=?''',(number,date,created,item['id']))
        audit(con,item['id'],user,'formed_protocol_created','',pid)
    # Shadow is default OFF; uses the same caller-owned transaction after all
    # legacy members/markers have succeeded. No source dates come from protocol.
    import supplier_evidence_shadow_hooks_v3 as evidence_shadow
    for item in items:
        evidence_shadow.application_decision(con,item['id'],item['protocol_decision'],created)
    return {'generated':True,'protocol_id':pid,'protocol_number':number,'protocol_date':date,'total':len(items),
            'admitted':admitted,'rejected':rejected,'filename':filename,'download_url':'/api/protocol/formed/'+pid+'/download'}

def enrich(con,items):
    if not items: return
    marks=','.join('?' for _ in items)
    records={r['submission_id']:dict(r) for r in con.execute(f'''SELECT m.submission_id,p.id,p.protocol_number
      FROM formed_protocol_members m JOIN formed_protocols p ON p.id=m.protocol_id
      WHERE m.active=1 AND p.status='active' AND m.submission_id IN ({marks})''',[r['id'] for r in items])}
    for item in items:
        item['formed_protocol_id']=records.get(item['id'],{}).get('id')
        item['legacy_protocol']=not item['formed_protocol_id'] and bool(item.get('protocol_generated_at') or item.get('generated_protocol_number') or item.get('generated_protocol_date') or item.get('generated_protocol_decision'))


# N09: only the transaction-owning document callers use this operation scope.
# It never commits, rolls back, retries, scans for historical orphans, or deletes
# a directory. Reconciliation runs AFTER the caller's DB context has exited.
class GenerationFileGuard(RuntimeError):
    pass


class GenerationFiles:
    def __init__(self, database, protocols, generated):
        self.database = Path(database).absolute()
        self._safe_chain(self.database)
        self.database_identity = self._identity(self.database.stat())
        self.roots = {'formed': Path(protocols).absolute(), 'task': Path(generated).absolute(),
                      'violation': Path(protocols).absolute()}
        self.entries = []

    @staticmethod
    def _identity(value):
        return value.st_dev, value.st_ino

    @staticmethod
    def _safe_chain(path):
        import os, stat
        if '..' in path.parts or os.path.normcase(str(path)) != os.path.normcase(str(path.resolve())):
            raise GenerationFileGuard('N09 noncanonical or traversing artifact path: '+str(path))
        for part in reversed((path, *path.parents)):
            try: value = part.lstat()
            except FileNotFoundError: continue
            if (stat.S_ISLNK(value.st_mode) or getattr(value, 'st_file_attributes', 0) & 0x400
                    or getattr(part, 'is_junction', lambda: False)()):
                raise GenerationFileGuard('N09 link/reparse artifact path: '+str(part))

    def reserve(self, kind, ident, relative):
        import os
        relative = Path(relative)
        if (kind not in self.roots or relative.is_absolute() or '..' in relative.parts
                or not relative.parts or relative.drive):
            raise GenerationFileGuard('N09 invalid artifact destination')
        root = self.roots[kind]; target = root / relative
        self._safe_chain(target)
        root.mkdir(parents=True, exist_ok=True)
        self._safe_chain(root)
        # UUID document directories are exclusive. Flat violation outputs use
        # an exclusive file reservation instead; neither overwrites an old file.
        if target.parent != root:
            if target.parent.name != str(ident):
                raise GenerationFileGuard('N09 document directory/identity mismatch')
            target.parent.parent.mkdir(parents=True, exist_ok=True)
            self._safe_chain(target.parent.parent)
            target.parent.mkdir(exist_ok=False)
        self._safe_chain(target.parent)
        fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, 'O_NOFOLLOW', 0), 0o666)
        initial = os.fstat(fd)
        os.close(fd)
        entry = {'kind': kind, 'id': str(ident), 'relative': str(relative), 'path': target,
                 'rootIdentity': self._identity(root.stat()),
                 'parentIdentity': self._identity(target.parent.stat()), 'sealed': False,
                 'fingerprint': (initial.st_dev, initial.st_ino, 0, hashlib.sha256(b'').hexdigest()),
                 'state': 'reserved', 'invalid': None}
        self.entries.append(entry)
        return target

    def _entry(self, target):
        target = Path(target)
        try: return next(e for e in self.entries if e['path'] == target)
        except StopIteration: raise GenerationFileGuard('N09 unowned artifact path: '+str(target)) from None

    def tempfile(self, target):
        import os, tempfile
        parent = self._entry(target)
        self._guard(parent, sealed=False)
        fd, name = tempfile.mkstemp(prefix='.n09-', suffix='.docx', dir=Path(target).parent)
        value = os.fstat(fd); path = Path(name); root = self.roots[parent['kind']]
        self.entries.append({'kind': parent['kind'], 'id': parent['id'], 'path': path,
            'relative': str(path.relative_to(root)), 'rootIdentity': parent['rootIdentity'],
            'parentIdentity': parent['parentIdentity'], 'sealed': False, 'state': 'writing', 'invalid': None,
            'fingerprint': (value.st_dev, value.st_ino, 0, hashlib.sha256(b'').hexdigest())})
        return fd, name

    def begin_write(self, target):
        entry = self._entry(target)
        self._guard(entry)
        if entry['state'] != 'rendered': raise GenerationFileGuard('N09 invalid renderer write transition')
        entry['state'] = 'writing'; entry['sealed'] = False

    def _finish_writer(self, entry):
        # Only an explicitly registered renderer write may change CONTENT.
        # Identity is always the one obtained from exclusive creation/handoff.
        self._guard(entry, writing=True)
        fingerprint = self._fingerprint(entry['path'])
        if fingerprint[:2] != entry['fingerprint'][:2]:
            entry['invalid'] = 'N09 renderer file identity changed'
            raise GenerationFileGuard(entry['invalid'])
        entry['fingerprint'] = fingerprint; entry['state'] = 'rendered'; entry['sealed'] = True

    def publish(self, source, target):
        import os
        source, target = Path(source), Path(target)
        produced, reserved = self._entry(source), self._entry(target)
        self._guard(reserved, sealed=False)
        if produced['state'] == 'writing': self._finish_writer(produced)
        else: self._guard(produced)
        if produced['state'] != 'rendered' or reserved['state'] not in ('reserved', 'writing'):
            raise GenerationFileGuard('N09 invalid renderer ownership handoff')
        fingerprint = produced['fingerprint']
        self._guard(reserved, sealed=False); self._guard(produced)
        os.replace(source, target)
        # Transfer the VERIFIED SOURCE identity/hash. Never adopt the pathname's
        # current inode after replace; the following guard must match the source.
        reserved['fingerprint'] = fingerprint; reserved['state'] = 'rendered'; reserved['sealed'] = False
        produced['state'] = 'moved'
        self._guard(reserved, sealed=False)

    def capture(self, target, primary=None):
        try:
            entry = self._entry(target)
            self._guard(entry, sealed=False)
            if primary is None and entry['fingerprint'][2] == 0:
                raise GenerationFileGuard('N09 renderer did not publish a nonempty owned artifact: '+str(target))
            entry['sealed'] = True
        except BaseException as exc:
            if primary is None: raise
            self._diagnostic(primary, 'CAPTURE_UNCONFIRMED', {'path': str(target), 'error': repr(exc)})

    @staticmethod
    def _fingerprint(path):
        import os, stat
        fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0))
        try:
            before = os.fstat(fd)
            if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
                raise GenerationFileGuard('N09 artifact is not an exclusive regular file: '+str(path))
            digest = hashlib.sha256()
            while True:
                chunk = os.read(fd, 1024*1024)
                if not chunk: break
                digest.update(chunk)
            after = os.fstat(fd); current = path.lstat()
            if ((before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns) !=
                    (after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns)
                    or (after.st_dev,after.st_ino) != (current.st_dev,current.st_ino)):
                raise GenerationFileGuard('N09 artifact changed during fingerprint: '+str(path))
            return after.st_dev, after.st_ino, after.st_size, digest.hexdigest()
        finally: os.close(fd)

    def _guard(self, entry, *, sealed=True, writing=False):
        if entry.get('invalid'): raise GenerationFileGuard(entry['invalid'])
        try:
            path = entry['path']; root = self.roots[entry['kind']]
            self._safe_chain(path)
            if (not path.is_relative_to(root) or self._identity(root.stat()) != entry['rootIdentity']
                    or self._identity(path.parent.stat()) != entry['parentIdentity']):
                raise GenerationFileGuard('N09 artifact root/parent ownership changed: '+str(path))
            actual = self._fingerprint(path); expected = entry['fingerprint']
            if actual[:2] != expected[:2] or (not writing and actual != expected):
                raise GenerationFileGuard('N09 artifact identity/content changed: '+str(path))
        except BaseException as exc:
            # A refusal is irreversible for this entry. Repeated capture or a
            # restored pathname cannot clear it or acquire another fingerprint.
            entry['invalid'] = str(exc)
            raise

    def _unlink(self, entry):
        import os
        path = entry['path']
        if os.unlink in os.supports_dir_fd and hasattr(os, 'O_DIRECTORY'):
            fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | getattr(os, 'O_NOFOLLOW', 0))
            try:
                if self._identity(os.fstat(fd)) != entry['parentIdentity']:
                    raise GenerationFileGuard('N09 unlink parent handle mismatch')
                self._guard(entry)
                value = os.stat(path.name,dir_fd=fd,follow_symlinks=False)
                if self._identity(value) != entry['fingerprint'][:2]:
                    raise GenerationFileGuard('N09 unlink identity mismatch')
                os.unlink(path.name,dir_fd=fd)
            finally: os.close(fd)
        else:
            self._guard(entry)
            path.unlink()


    def _registration(self, entry):
        import os, sqlite3
        from contextlib import closing
        self._safe_chain(self.database)
        if self._identity(self.database.stat()) != self.database_identity:
            raise GenerationFileGuard('N09 database identity changed')
        # A dedicated RO connection: no changes to any existing connection
        # factory, timeout, transaction boundary or schema. No replay.
        specs = [('formed', 'formed_protocols', 'id', 'document_path', 'document_sha256'),
                 ('task', 'generated_documents', 'id', 'storage_name', 'sha256'),
                 ('violation', 'violation_report_reviews', 'report_id', 'generated_protocol_filename', None)]
        with closing(sqlite3.connect(self.database.resolve(strict=True).as_uri()+'?mode=ro', uri=True, timeout=5)) as con:
            con.row_factory = sqlite3.Row
            con.execute('PRAGMA query_only=ON'); con.execute('BEGIN')
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            own_table = next(s[1] for s in specs if s[0] == entry['kind'])
            if own_table not in tables: raise GenerationFileGuard('N09 registration schema unavailable')
            binding = False; reference = False
            for kind, table, key, column, checksum in specs:
                if table not in tables: continue
                fields = [key, column] + ([checksum] if checksum else [])
                for row in con.execute('SELECT '+','.join(fields)+' FROM '+table):
                    stored = row[column]
                    if not stored: continue
                    path = self.roots[kind] / str(stored).replace('\\', '/')
                    candidates = [path.resolve()]
                    if kind == 'violation': candidates.append((self.roots[kind]/Path(stored).name).resolve())
                    same = any(os.path.normcase(str(p)) == os.path.normcase(str(entry['path'])) for p in candidates)
                    if not same: continue
                    if kind == entry['kind'] and str(row[key]) == entry['id']:
                        if checksum and (not entry['sealed'] or row[checksum] != entry['fingerprint'][3]):
                            return 'BINDING_UNKNOWN'
                        binding = True
                    else: reference = True
            # Violation regeneration replaces the current pointer, but the
            # committed old/new filename event retains previous documents.
            if 'violation_report_review_events' in tables:
                for row in con.execute("SELECT report_id,old_value,new_value FROM violation_report_review_events WHERE field_name='generated_protocol_filename'"):
                    for column in ('old_value','new_value'):
                        if not row[column]: continue
                        path = (self.roots['violation']/Path(row[column]).name).resolve()
                        if os.path.normcase(str(path)) != os.path.normcase(str(entry['path'])): continue
                        if entry['kind']=='violation' and str(row['report_id'])==entry['id'] and column=='new_value':
                            binding = True
                        else: reference = True
            if self._identity(self.database.stat()) != self.database_identity:
                raise GenerationFileGuard('N09 database changed during reconciliation')
            if reference: return 'OTHER_COMMITTED_REFERENCE'
            return 'COMMITTED' if binding else 'ABSENT'

    @staticmethod
    def _diagnostic(primary, outcome, details):
        import logging
        message = 'N09 '+outcome+' '+json.dumps(details, ensure_ascii=False)
        primary.add_note(message)
        try:
            logging.getLogger('pqm').error(message)
        except BaseException as log_error:
            primary.add_note('N09 DIAGNOSTIC_LOGGING_FAILED '+repr(log_error))

    def failed(self, primary):
        for entry in self.entries:
            details = {'kind': entry['kind'], 'id': entry['id'], 'path': str(entry['path'])}
            try:
                registration = self._registration(entry)
                details['registration'] = registration
                if registration != 'ABSENT':
                    if registration == 'COMMITTED': self._guard(entry)
                    self._diagnostic(primary, 'KEEP_'+registration, details)
                    continue
                self._safe_chain(entry['path'])
                if not entry['path'].exists() and not entry['path'].is_symlink():
                    self._diagnostic(primary, 'ALREADY_ABSENT', details); continue
                if entry.get('state') == 'writing': self._finish_writer(entry)
                self._guard(entry)
                self._unlink(entry)
                self._diagnostic(primary, 'OWNED_UNREGISTERED_REMOVED', details)
            except BaseException as cleanup_error:
                details['error'] = repr(cleanup_error)
                self._diagnostic(primary, 'UNRESOLVED_OR_CLEANUP_FAILED', details)


from contextlib import contextmanager as _generation_context

@_generation_context
def generation_files(database, protocols, generated):
    files = GenerationFiles(database, protocols, generated)
    try:
        yield files
    except BaseException as primary:
        files.failed(primary)
        raise
