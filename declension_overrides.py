"""Six-column CSV adapter: bounded v2 storage, row quarantine and content CAS."""
from __future__ import annotations
import base64,csv,hashlib,json,os,re,tempfile,threading,time
from contextlib import contextmanager
from pathlib import Path
from declension import CASES,DEFAULT_OVERRIDES_PATH,ENTITY_TYPES,ensure_default_overrides,normalize_lookup

FIELDS=('entity_type','original','genitive','dative','accusative','comment')
EXTRA_CASES=('instrumental','locative','vocative')
FORM_FIELDS=(*FIELDS,*EXTRA_CASES)
MAX_FORM=2000
MAX_COMMENT=4000
MAX_ENVELOPE=32768
_RESERVED=re.compile(r'\[\[pqm-forms-',re.I)
_EXTRA_RE=re.compile(r'\n?\[\[pqm-forms-v2:([A-Za-z0-9_=-]+)\]\]$')
_WRITE_LOCK=threading.Lock()
_AUTO_COMMENT='unresolved auto-added'
_REQUIRED_CASE_RE=re.compile(r'required_case=([a-z,]+)')

class OverrideConflictError(ValueError):
    code='duplicate_declension'
    http_status=409
    def __init__(self,message,current=None):
        super().__init__(message);self.current=current

class OverrideRevisionError(OverrideConflictError):
    code='stale_declension'
    def __init__(self,current,missing=False):
        self.http_status=428 if missing else 409
        super().__init__('Потрібна актуальна версія запису. Оновіть значення, зберігши свої незбережені правки.' if missing else 'Запис змінив інший користувач. Отримайте актуальні значення та перевірте свої незбережені правки.',current)

def _record_id(entity_type,original):
    return hashlib.sha256(f'{entity_type}\0{normalize_lookup(original)}'.encode()).hexdigest()[:20]

def _revision(raw):
    return hashlib.sha256(json.dumps({k:raw.get(k,'') for k in FIELDS},ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def _text(value,limit,label):
    if not isinstance(value,str):raise ValueError('Поле '+label+' має бути текстом')
    if len(value)>limit or any(ord(c)<32 and c not in '\n\r\t' for c in value):raise ValueError('Неприпустимий розмір або символи поля '+label)
    return value.strip()

def _strict_object(pairs):
    out={}
    for key,value in pairs:
        if key in out:raise ValueError('Duplicate envelope key')
        out[key]=value
    return out

def decode_forms(row,*,preserve_storage=False):
    row={**row};comment=row.get('comment','')
    if not isinstance(comment,str):comment='';row['comment']=''
    row['revision']=_revision(row)
    row.update({k:'' for k in EXTRA_CASES})
    marker=_RESERVED.search(comment)
    if not marker:return row
    match=_EXTRA_RE.search(comment)
    try:
        if not match or marker.start()!=comment.index('[[pqm-forms-v2:') or comment.count('[[pqm-forms-')!=1:raise ValueError('marker')
        encoded=match.group(1)
        if len(encoded)>((MAX_ENVELOPE+2)//3)*4:raise ValueError('size')
        raw=base64.b64decode(encoded,altchars=b'-_',validate=True)
        if len(raw)>MAX_ENVELOPE:raise ValueError('size')
        extra=json.loads(raw.decode('utf-8'),object_pairs_hook=_strict_object)
        if not isinstance(extra,dict) or type(extra.get('version')) is not int or extra['version']!=2 or set(extra)-{'version',*EXTRA_CASES}:raise ValueError('schema')
        values={k:_text(extra.get(k,''),MAX_FORM,k) for k in EXTRA_CASES}
        prefix=comment[:match.start()]
        _text(prefix,MAX_COMMENT,'comment')
        row.update(values);row['comment']=prefix
    except (ValueError,TypeError,UnicodeError,RecursionError):
        row['comment']=comment[:marker.start()].rstrip()
        row['storage_error']=True;row['storage_error_code']='invalid_extra_forms_v2'
        if preserve_storage:row['_raw_comment']=comment
    return row

def encode_forms(row):
    out={field:row.get(field,'') for field in FIELDS}
    if row.get('storage_error'):
        if '_raw_comment' not in row:raise ValueError('Пошкоджений запис потребує контрольованого відновлення')
        out['comment']=row['_raw_comment'];return out
    extra={key:_text(row.get(key,''),MAX_FORM,key) for key in EXTRA_CASES}
    _text(out['comment'],MAX_COMMENT,'comment')
    if _RESERVED.search(out['comment']):raise ValueError('Службове представлення не можна вводити в коментар')
    if any(extra.values()):
        extra['version']=2
        raw=json.dumps(extra,ensure_ascii=False,separators=(',',':')).encode()
        if len(raw)>MAX_ENVELOPE:raise ValueError('Додаткові форми надто великі')
        out['comment']+='\n[[pqm-forms-v2:'+base64.urlsafe_b64encode(raw).decode()+']]'
    return out

def _required_cases(comment):
    m=_REQUIRED_CASE_RE.search(str(comment or '').casefold())
    return tuple(sorted({c for c in (m.group(1).split(',') if m else []) if c in CASES and c!='nominative'}))

def _with_status(row):
    public={k:v for k,v in row.items() if not k.startswith('_')}
    required=_required_cases(public.get('comment',''))
    pending=bool(public.get('storage_error') or required and any(not public.get(c,'').strip() for c in required))
    public.update(id=row.get('id') or _record_id(row['entity_type'],row['original']),revision=row.get('revision') or _revision(encode_forms(row)),required_cases=list(required),needs_completion=pending,status='storage_error' if row.get('storage_error') else 'pending' if pending else 'ready')
    return public

def _load_rows(target):
    if target==DEFAULT_OVERRIDES_PATH:ensure_default_overrides()
    if not target.exists():return []
    rows=[]
    with target.open('r',encoding='utf-8-sig',newline='') as f:
        for raw in csv.DictReader(f,delimiter=';'):
            row=decode_forms({k:str(raw.get(k) or '') for k in FIELDS},preserve_storage=True)
            row['entity_type']=row['entity_type'].strip().casefold();row['original']=row['original'].strip()
            if row['entity_type'] not in ENTITY_TYPES or not row['original']:continue
            row['id']=_record_id(row['entity_type'],row['original']);rows.append(row)
    return rows

def list_overrides(path=DEFAULT_OVERRIDES_PATH):
    return [_with_status(row) for row in _load_rows(Path(path))]

def storage_diagnostic(record_id,path=DEFAULT_OVERRIDES_PATH):
    row=next((r for r in _load_rows(Path(path)) if r['id']==record_id),None)
    if row is None:raise KeyError(record_id)
    raw=row.get('_raw_comment',encode_forms(row)['comment'])
    return {'id':record_id,'revision':row['revision'],'storage_error':bool(row.get('storage_error')),'storage_sha256':hashlib.sha256(raw.encode()).hexdigest(),'raw_comment':raw}

@contextmanager
def _repository_lock(target):
    """Serialize CAS across threads AND processes; readers see atomic replacements."""
    target.parent.mkdir(parents=True,exist_ok=True)
    with _WRITE_LOCK, (target.parent/('.'+target.name+'.lock')).open('a+b') as f:
        if f.seek(0,2)==0:f.write(b'0');f.flush()
        end=time.monotonic()+5
        while True:
            try:
                f.seek(0)
                if os.name=='nt':
                    import msvcrt
                    msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
                else:
                    import fcntl
                    fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic()>=end:raise ValueError('Довідник зайнятий. Повторіть збереження.') from None
                time.sleep(.025)
        try:yield
        finally:
            f.seek(0)
            if os.name=='nt':msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
            else:fcntl.flock(f.fileno(),fcntl.LOCK_UN)

def _validated(payload):
    row={k:_text(payload.get(k,''),MAX_COMMENT if k=='comment' else MAX_FORM,k) for k in FORM_FIELDS}
    row['entity_type']=row['entity_type'].casefold()
    if row['entity_type'] not in ENTITY_TYPES:raise ValueError('Оберіть коректний тип назви')
    if not row['original']:raise ValueError('Вкажіть оригінальну назву')
    if _RESERVED.search(row['comment']):raise ValueError('Службове представлення не можна вводити в коментар')
    required=_required_cases(row['comment'])
    if _AUTO_COMMENT in row['comment'].casefold() and required and all(row[c] for c in required):row['comment']=''
    return row

def _write_atomic(path,rows):
    encoded=[encode_forms(row) for row in rows] # validate BEFORE creating/writing a file
    fd,name=tempfile.mkstemp(prefix='.'+path.name+'.',suffix='.tmp',dir=path.parent);tmp=Path(name)
    try:
        with os.fdopen(fd,'w',encoding='utf-8-sig',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=FIELDS,delimiter=';',lineterminator='\n');writer.writeheader();writer.writerows(encoded);f.flush();os.fsync(f.fileno())
        for attempt in range(6):
            try:os.replace(tmp,path);break
            except PermissionError:
                if attempt==5:raise
                time.sleep(.05*(2**attempt))
    finally:tmp.unlink(missing_ok=True)

def save_override(payload,record_id=None,path=DEFAULT_OVERRIDES_PATH):
    if not isinstance(payload,dict):raise ValueError('Потрібен об’єкт параметрів')
    target=Path(path)
    with _repository_lock(target):
        rows=_load_rows(target);current=next((r for r in rows if r['id']==record_id),None) if record_id else None
        if record_id and current is None:raise KeyError(record_id)
        if current:
            expected=payload.get('expected_revision',payload.get('revision'))
            if not expected:raise OverrideRevisionError(_with_status(current),missing=True)
            if expected!=current['revision']:raise OverrideRevisionError(_with_status(current))
            if current.get('storage_error') and not (payload.get('repair_storage') is True and all(k in payload for k in (*EXTRA_CASES,'comment'))):raise ValueError('Пошкоджений запис: потрібне явне відновлення усіх додаткових форм і коментаря')
        merged={**({k:current.get(k,'') for k in FORM_FIELDS} if current else {}),**{k:v for k,v in payload.items() if k in FORM_FIELDS}}
        stored=_validated(merged)
        if current:
            for field in FORM_FIELDS:
                if field not in payload:stored[field]=current.get(field,'')
        duplicate=next((r for r in rows if r['id']!=record_id and r['entity_type']==stored['entity_type'] and normalize_lookup(r['original'])==normalize_lookup(stored['original'])),None)
        if duplicate:raise OverrideConflictError('Такий тип і оригінальна назва вже є у довіднику')
        for case in CASES:
            if case!='nominative' and (not current or stored[case]!=current.get(case,'')):stored[case]=stored[case].upper()
        if current:rows[rows.index(current)]=stored
        else:rows.append(stored)
        if not current or encode_forms(stored)!=encode_forms(current):_write_atomic(target,rows)
        return _with_status(stored)

def ensure_pending_overrides(items,path=DEFAULT_OVERRIDES_PATH):
    target=Path(path)
    with _repository_lock(target):
        rows=_load_rows(target);changed=False
        for item in items:
            entity=str(item.get('entity_type') or 'other').strip().casefold();original=str(item.get('original') or '').strip();case=str(item.get('grammatical_case') or '').strip().casefold()
            if entity not in ENTITY_TYPES or not original or case not in CASES or case=='nominative':continue
            existing=next((r for r in rows if r['entity_type']==entity and normalize_lookup(r['original'])==normalize_lookup(original)),None)
            if existing:
                if not existing.get('storage_error') and _AUTO_COMMENT in existing.get('comment','').casefold():
                    required=set(_required_cases(existing['comment']));required.add(case);comment=f"{_AUTO_COMMENT}; required_case={','.join(sorted(required))}"
                    if comment!=existing['comment']:existing['comment']=comment;existing.pop('revision',None);changed=True
                continue
            rows.append(_validated({'entity_type':entity,'original':original,'comment':f'{_AUTO_COMMENT}; required_case={case}'}));changed=True
        if changed:_write_atomic(target,rows)
        return [_with_status(r) for r in rows]

def delete_override(record_id,path=DEFAULT_OVERRIDES_PATH):
    target=Path(path)
    with _repository_lock(target):
        rows=_load_rows(target);remaining=[r for r in rows if r['id']!=record_id]
        if len(remaining)==len(rows):raise KeyError(record_id)
        _write_atomic(target,remaining)
