"""Read-only operational supplier classification; identifiers stay literal text.

Subject-nature rules agreed 2026-10-30 (supersede the identifier-length matrix).
Document-only presentation semantics are not
changed. No names, schemes or Google tab positions establish a country.
"""
import json
import hashlib
from copy import deepcopy
from contextlib import contextmanager
from pathlib import Path
import re
import threading
import unicodedata

VERSION = 'subject-nature-20261031-v3'
ENTITY_TYPES = frozenset({'legal_entity','individual_entrepreneur','foreign_legal_entity','unknown'})
_COUNTRIES = json.loads(Path(__file__).with_name('supplier_country_catalog.json').read_text(encoding='utf-8'))['countries']
_ALIASES = {}
for _code,_names in _COUNTRIES.items():
    for _name in [_code,*_names.values()]:
        if isinstance(_name,str):_ALIASES[' '.join(_name.casefold().split())]=_code
_ALIASES.update({'украина':'UA','ukr':'UA'})
_FORMS={'legal_entity':'legal_entity','legalentity':'legal_entity','юо':'legal_entity',
        'юридична особа':'legal_entity','individual_entrepreneur':'individual_entrepreneur',
        'privateentrepreneur':'individual_entrepreneur','фоп':'individual_entrepreneur',
        'фізична особа підприємець':'individual_entrepreneur',
        'фіз особа підприємець':'individual_entrepreneur',
        'joint_activity':'legal_entity','спільна діяльність':'legal_entity',
        'договір про спільну діяльність':'legal_entity',
        'branch':'legal_entity','representative_office':'legal_entity',
        'філія':'legal_entity','відокремлений підрозділ':'legal_entity',
        'представництво':'legal_entity','обʼєднання учасників':'legal_entity',
        'обєднання учасників':'legal_entity','об єднання учасників':'legal_entity',
        'other_organization':'legal_entity',
        'товариство з обмеженою відповідальністю':'legal_entity',
        'акціонерне товариство':'legal_entity','публічне акціонерне товариство':'legal_entity',
        'приватне акціонерне товариство':'legal_entity','приватне підприємство':'legal_entity',
        'державне підприємство':'legal_entity','комунальне підприємство':'legal_entity',
        'казенне підприємство':'legal_entity','пп':'legal_entity','фг':'legal_entity',
        'фермерське господарство':'legal_entity'}
_DASHES = dict.fromkeys(map(ord, '‐‑‒–—―−'), ' ')
_OTHER_NAME=re.compile(
    r'^(?:(?:тов|тзов|прат|пат|ат|дп|кп|кнп|пп|фг)(?:\s|$)|'
    r'товариств\w*\b|акціонерн\w*\s+товариств\w*\b|'
    r'(?:приватн\w*|державн\w*|комунальн\w*|казенн\w*|колективн\w*)\s+'
    r'(?:підприємств\w*|акціонерн\w*|некомерційн\w*)|'
    r'публічн\w*\s+акціонерн\w*|філі\w*\b|відокремлен\w*(?:\s+\w+){0,2}\s+підрозділ\w*\b|'
    r'представництв\w*\b|договір\w*\s+про\s+спільн\w*\s+діяльн\w*\b|'
    r'спільн\w*\s+діяльн\w*\b|фермерськ\w*\s+господарств\w*\b|'
    r'об\s*єднан\w*\s+учасник\w*\b)',re.I)
_LOCK=threading.Lock()
_CACHE={'records':{}}

def _normalized_name(value):
    """Normalize punctuation only for evidence matching; retain source text elsewhere."""
    if not isinstance(value,str):return []
    text=unicodedata.normalize('NFKC',value).casefold().translate(_DASHES)
    # Apostrophe variants in Ukrainian words are spelling variants, not token boundaries.
    text=re.sub(r"['’‘ʼ`´]",'',text)
    tokens=re.findall(r'[^\W_]+',text,flags=re.UNICODE)
    # Repeated adjacent words are common copy/paste noise in Prozorro names.
    collapsed=[]
    for token in tokens:
        if not collapsed or token!=collapsed[-1]:collapsed.append(token)
    return collapsed

def _edit_distance_at_most_one(left,right):
    if left==right:return True
    if abs(len(left)-len(right))>1:return False
    i=j=errors=0
    while i<len(left) and j<len(right):
        if left[i]==right[j]:i+=1;j+=1;continue
        errors+=1
        if errors>1:return False
        if len(left)>len(right):i+=1
        elif len(right)>len(left):j+=1
        else:i+=1;j+=1
    return errors+(i<len(left) or j<len(right))<=1

def _word_matches(token,canonical,root):
    return token.startswith(root) or _edit_distance_at_most_one(token,canonical)

def _fop_name_evidence(name,identifier_format_hint):
    tokens=_normalized_name(name)
    if not tokens:return False
    numeric_support=identifier_format_hint in {'ten_digits','nine_digits'}
    if tokens[0]=='фоп' or (numeric_support and _edit_distance_at_most_one(tokens[0],'фоп')):return True
    # Full FOP phrase: punctuation/dash normalization, duplicate-word collapse,
    # inflection and one-character transcription errors in each explicit marker.
    if len(tokens)>=3 and _word_matches(tokens[0],'фізична','фізичн') and \
       _word_matches(tokens[1],'особа','особ') and _word_matches(tokens[2],'підприємець','підпри'):
        return True
    # If a numeric Ukrainian identifier accompanies the explicit physical-person
    # and entrepreneur markers, tolerate one omitted middle word.
    if numeric_support and len(tokens)>=2:
        return ((_word_matches(tokens[0],'фізична','фізичн') and
                 _word_matches(tokens[1],'підприємець','підпри')) or
                (_word_matches(tokens[0],'особа','особ') and
                 _word_matches(tokens[1],'підприємець','підпри')))
    return False

def _normalized_form_key(value):
    if isinstance(value,str):
        literal=unicodedata.normalize('NFKC',value).casefold().strip()
        if literal in _FORMS:return literal
    return ' '.join(_normalized_name(value))

def classify(identifier, organization=None, *, source=''):
    org=organization if isinstance(organization,dict) else {}
    result={'supplier_code':identifier,'entity_type':'unknown','classification_status':'needs_review',
            'classification_reason':'country_missing_or_unknown','registration_country':'',
            'classification_source':source,'classification_version':VERSION,'target_sheet':None,
            'append_allowed':False,'subject_nature':'unknown','subject_nature_sources':[]}
    def conflict(reason):
        result.update(classification_status='conflict',classification_reason=reason);return result
    if not isinstance(identifier,str) or not identifier.strip():
        result['classification_reason']='identifier_not_literal_text';return result
    result['identifier_format_hint']=('eight_digits' if re.fullmatch(r'[0-9]{8}',identifier)
      else 'nine_digits' if re.fullmatch(r'[0-9]{9}',identifier)
      else 'ten_digits' if re.fullmatch(r'[0-9]{10}',identifier) else 'passport_or_other')
    primary=(org.get('identifier') or {}).get('id') if isinstance(org.get('identifier'),dict) else None
    if primary is not None and (not isinstance(primary,str) or primary!=identifier):
        return conflict('source_identifier_conflict')
    address=org.get('address') if isinstance(org.get('address'),dict) else {}
    tokens=[]
    for key in ['countryCode','countryName','countryName_en','countryName_uk','countryName_ru']:
        v=address.get(key)
        if isinstance(v,dict):tokens.extend(v.values())
        else:tokens.append(v)
    countries={_ALIASES[' '.join(t.casefold().split())] for t in tokens
               if isinstance(t,str) and ' '.join(t.casefold().split()) in _ALIASES}
    if len(countries)>1:return conflict('country_evidence_conflict')
    if any(t not in (None,'') and (not isinstance(t,str) or ' '.join(t.casefold().split()) not in _ALIASES) for t in tokens):
        result['classification_reason']='country_evidence_unrecognized';return result
    if not countries:return result
    country=next(iter(countries));result['registration_country']=country
    evidence=[]
    for key in ['legalForm','legalFormCode','organizationType','typeOfEntity']:
        raw=org.get(key)
        if raw in (None,''):continue
        normalized_form=_normalized_form_key(raw) if isinstance(raw,str) else ''
        form=_FORMS.get(normalized_form)
        if form is None and isinstance(raw,str):
            if _fop_name_evidence(raw,'passport_or_other'):
                form='individual_entrepreneur'
            elif _OTHER_NAME.match(normalized_form):
                form='legal_entity'
        if not form:return conflict('unrecognized_explicit_legal_form')
        evidence.append((form,'primary.'+key))
    primary_id=org.get('identifier') if isinstance(org.get('identifier'),dict) else {}
    for key,name in [('identifier.legalName',primary_id.get('legalName')),('name',org.get('name'))]:
        if not isinstance(name,str):continue
        tokens=_normalized_name(name)
        normalized_name=' '.join(tokens)
        if _fop_name_evidence(name,result['identifier_format_hint']):
            evidence.append(('individual_entrepreneur','primary.'+key))
        if _OTHER_NAME.match(normalized_name):evidence.append(('legal_entity','primary.'+key))
    kinds={kind for kind,_ in evidence}
    result['subject_nature_sources']=[src for _,src in evidence]
    if len(kinds)>1:return conflict('subject_nature_evidence_conflict')
    if kinds:result['subject_nature']='fop' if next(iter(kinds))=='individual_entrepreneur' else 'not_fop'
    if country!='UA':
        # Existing transport enum retained; it does not assert legal form.
        result.update(entity_type='foreign_legal_entity',classification_status='nonresident',
                      classification_reason='nonresident_append_blocked');return result
    if not kinds:
        result['classification_reason']='subject_nature_not_established';return result
    established=next(iter(kinds))
    result.update(entity_type=established,classification_status='resolved',classification_reason='established_subject_nature',
                  target_sheet='ЮО' if established=='legal_entity' else 'ФОП',append_allowed=True)
    return result

def _revision(con):
    main=next((r[2] for r in con.execute('PRAGMA database_list') if r[1]=='main'),'')
    if not main:return None
    def stamp(p):
        try:s=p.stat();return (s.st_ino,s.st_size,s.st_mtime_ns)
        except FileNotFoundError:return None
    p=Path(main)
    return (str(p.resolve()),stamp(p),stamp(Path(str(p)+'-wal')),VERSION)

def build_index(con):
    """Compatible batch entrypoint using the shared primary/result accessor."""
    return resolve_many(con)

# Primary access is shared by point and batch consumers. Classification rules
# and manual composition remain in their existing pure functions.
_POLICY_INPUTS = hashlib.sha256(json.dumps(
    [_COUNTRIES, _ALIASES, _FORMS, _OTHER_NAME.pattern, _OTHER_NAME.flags],
    ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')).hexdigest()


@contextmanager
def _classification_snapshot(con):
    owned = not con.in_transaction
    before = _revision(con) if owned else None
    token = {'connection': con, 'active': False, 'stable': False}
    if owned:
        con.execute('BEGIN')
    try:
        # Pin this newly owned read snapshot before comparing the coarse gate.
        # An arbitrary caller transaction must never borrow this proof.
        if owned:
            schema = con.execute('PRAGMA schema_version').fetchone()[0]
            token.update(active=True, stable=before is not None and _revision(con) == before,
                         revision=before, schema=schema, changes=con.total_changes)
        yield token
    finally:
        token['active'] = False
        if owned:
            con.rollback()


def _batch_snapshot_key(con, token):
    if not (token.get('connection') is con and token.get('active')
            and token.get('stable') and con.in_transaction
            and token['changes'] == con.total_changes):
        return None
    if con.execute('PRAGMA schema_version').fetchone()[0] != token['schema']:
        return None
    current = _revision(con)
    return (current, _POLICY_INPUTS) if current == token['revision'] else None


def _primary_records(con, supplier_codes=None):
    """Exact legacy latest-primary ordering; no decision/synced_at fallback."""
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if 'submissions' not in tables:
        return {}
    columns = {r[1] for r in con.execute('PRAGMA table_info(submissions)')}
    if not {'supplier_code', 'id', 'raw_json'} <= columns:
        return {}
    order = "COALESCE(date_published,'') DESC," if 'date_published' in columns else ''
    source_date = "COALESCE(date_published,'')" if 'date_published' in columns else "''"
    scalar = '''SELECT supplier_code,id,json_extract(payload,'$.tenderers[0].identifier.id'),
      json_extract(payload,'$.tenderers[0].address.countryName'),
      json_extract(payload,'$.tenderers[0].address.countryName_en'),
      json_extract(payload,'$.tenderers[0].address.countryName_uk'),
      json_extract(payload,'$.tenderers[0].address.countryName_ru'),
      json_extract(payload,'$.tenderers[0].address.countryCode'),
      json_extract(payload,'$.tenderers[0].legalForm'),
      json_extract(payload,'$.tenderers[0].legalFormCode'),
      json_extract(payload,'$.tenderers[0].organizationType'),
      json_extract(payload,'$.tenderers[0].typeOfEntity'),
      json_extract(payload,'$.tenderers[0].identifier.legalName'),
      json_extract(payload,'$.tenderers[0].name'),source_date'''
    if supplier_codes is not None:
        codes = list(dict.fromkeys(supplier_codes))
        if not codes:
            return {}
        if len(codes) == 1:
            sql = scalar + f''' FROM (SELECT supplier_code,id,
              CASE WHEN json_valid(raw_json) THEN raw_json ELSE '{{}}' END payload,
              {source_date} source_date FROM submissions WHERE supplier_code=?
              ORDER BY {order} id DESC LIMIT 1)'''
            return {row[0]: tuple(row) for row in con.execute(sql, (codes[0],))}
        result = {}
        for offset in range(0, len(codes), 500):
            batch = codes[offset:offset + 500]
            placeholders = ','.join('?' for _ in batch)
            sql = f'''WITH ranked AS (SELECT supplier_code,id,
              CASE WHEN json_valid(raw_json) THEN raw_json ELSE '{{}}' END payload,
              {source_date} source_date,
              ROW_NUMBER() OVER(PARTITION BY supplier_code ORDER BY {order} id DESC) rn
              FROM submissions WHERE COALESCE(supplier_code,'')<>''
                AND supplier_code IN ({placeholders})) ''' + scalar + ' FROM ranked WHERE rn=1'
            result.update((row[0], tuple(row)) for row in con.execute(sql, batch))
        return result
    sql = f'''WITH ranked AS (SELECT supplier_code,id,
      CASE WHEN json_valid(raw_json) THEN raw_json ELSE '{{}}' END payload,
      {source_date} source_date,
      ROW_NUMBER() OVER(PARTITION BY supplier_code ORDER BY {order} id DESC) rn
      FROM submissions WHERE COALESCE(supplier_code,'')<>'') ''' + scalar + ' FROM ranked WHERE rn=1'
    return {row[0]: tuple(row) for row in con.execute(sql)}


def _alias_context(con, records, *, complete=False):
    """Preserve all Unicode-whitespace conflicts without reading any raw JSON."""
    wanted = {re.sub(r'\s', '', code) for code in records if isinstance(code, str)}
    variants = {key: [] for key in wanted}
    if not wanted:
        return {}
    candidates = records if complete else (row[0] for row in con.execute(
        "SELECT DISTINCT supplier_code FROM submissions WHERE COALESCE(supplier_code,'')<>''"))
    for code in candidates:
        if isinstance(code, str):
            key = re.sub(r'\s', '', code)
            if key in variants:
                variants[key].append(code)
    return {code: tuple(sorted(variants[re.sub(r'\s', '', code)]))
            for code in records if isinstance(code, str)}


def _primary_organization(row):
    fields = row[3:14]
    address = dict(zip(['countryName', 'countryName_en', 'countryName_uk',
                        'countryName_ru', 'countryCode'], fields[:5]))
    if isinstance(address['countryName'], str) and address['countryName'].startswith('{'):
        try:
            address['countryName'] = json.loads(address['countryName'])
        except ValueError:
            pass
    return {'identifier': {'id': row[2], 'legalName': fields[9]},
            'address': address, 'name': fields[10],
            **dict(zip(['legalForm', 'legalFormCode', 'organizationType', 'typeOfEntity'], fields[5:9]))}


def resolve_many(con, supplier_codes=None, *, _snapshot=None):
    """Read/validate current primary inputs before reusing any cached result.

    Cache entries are pure results, never database state. In-flight or rolled
    back snapshots cannot poison another reader: its inputs are read anew.
    """
    codes = None if supplier_codes is None else list(dict.fromkeys(supplier_codes))
    with _classification_snapshot(con) as owned_snapshot:
        snapshot = _snapshot if _snapshot is not None else owned_snapshot
        batch_key = _batch_snapshot_key(con, snapshot) if codes is None else None
        if batch_key is not None:
            with _LOCK:
                batch = _CACHE.get('batch')
                if batch is not None and batch[0] == batch_key and all(
                        code in _CACHE['records'] and _CACHE['records'][code][0] == fingerprint
                        for code, fingerprint in batch[1]):
                    return {code: deepcopy(_CACHE['records'][code][1]) for code, _ in batch[1]}
        records = _primary_records(con, codes)
        aliases = _alias_context(con, records, complete=codes is None)
        result = {}
        fingerprints = []
        for code in records if codes is None else codes:
            row = records.get(code)
            context = aliases.get(code, ())
            fingerprint = (VERSION, _POLICY_INPUTS, row, context)
            fingerprints.append((code, fingerprint))
            # SQL is outside this lock; a miss only runs the existing small
            # pure classifier while preventing duplicate same-input work.
            with _LOCK:
                cached = _CACHE['records'].get(code)
                if cached is not None and cached[0] == fingerprint:
                    value = cached[1]
                else:
                    value = (classify(code, _primary_organization(row),
                                      source=f'submissions/{row[1]}/tenderers[0]')
                             if row is not None else classify(code))
                    if len(context) > 1:
                        value.update(entity_type='unknown', classification_status='conflict',
                            classification_reason='identifier_text_conflict',
                            target_sheet=None, append_allowed=False)
                    _CACHE['records'][code] = (fingerprint, deepcopy(value))
                result[code] = deepcopy(value)
        if batch_key is not None and _batch_snapshot_key(con, snapshot) == batch_key:
            with _LOCK:
                # Metadata references the same records, never a second result store.
                _CACHE['batch'] = (batch_key, tuple(fingerprints))
        return result


def resolve_one(con, supplier_code):
    return resolve_many(con, [supplier_code])[supplier_code]


def resolve(index,identifier):
    return dict(index.get(identifier) or classify(identifier))

def public_fields(result):
    labels={
      'established_subject_nature':'Тип підтверджено первинними даними або погодженим розглядом',
      'subject_nature_not_established':'Природу суб’єкта не встановлено; формат коду недостатній',
      'country_missing_or_unknown':'Країна постачальника не визначена у Prozorro',
      'country_evidence_unrecognized':'Країну в первинних даних не вдалося розпізнати',
      'country_evidence_conflict':'Суперечливі дані країни постачальника',
      'subject_nature_evidence_conflict':'Суперечливі дані про природу суб’єкта',
      'source_identifier_conflict':'Ідентифікатор не збігається з первинними даними',
      'identifier_text_conflict':'Відмінні текстові ідентифікатори не можна автоматично об’єднати',
      'nonresident_append_blocked':'Реєстраційні дані вказують на іноземну країну',
      'unrecognized_explicit_legal_form':'Організаційно-правову форму в заявці не вдалося розпізнати',
      'identifier_not_literal_text':'У заявці немає ідентифікатора в точному текстовому форматі'}
    return {**{k:v for k,v in result.items() if k!='supplier_code'},
            'classification_reason_label':labels.get(result['classification_reason'],'Потрібна перевірка типу постачальника')}


def compact_presentation(result):
    country=result.get('automatic_registration_country',result.get('registration_country',''))
    country=country if country in _COUNTRIES else ''
    subject=result.get('effective_subject_type') or ('individual_entrepreneur' if result.get('subject_nature')=='fop' else 'legal_entity' if result.get('subject_nature')=='not_fop' else 'unknown')
    label={'legal_entity':'ЮО','individual_entrepreneur':'ФОП','physical_person':'ФО','individual':'ФО','person':'ФО'}.get(subject,result.get('effective_subject_type_label') if subject!='unknown' else 'Не визначено') or 'Не визначено'
    return {'supplier_type_compact':label if subject == 'nonexistent' else label+' · '+(country or '—'),
            'registration_country_name':_COUNTRIES.get(country,{}).get('name_uk') or 'Країну реєстрації не визначено'}
