"""Sandbox Reader v33: bounded sheet cycles over the existing EDR data model.

No Google transport or application startup here. Source reads and existing manager
writers are injected by the shipped server. Legacy EDR/Writer contracts are intact.
"""
from __future__ import annotations
from collections import Counter
from datetime import datetime, timezone, timedelta
import hashlib
import json
import re
import secrets
import time
import zlib
import nazk_v33

import edr_sync_v2 as edr
import supplier_classification as classification
import supplier_manual_classification as manual
from google_verification_contract import verification_instant, KYIV

SHEETS = ('ФОП', 'ЮО')
TTL = 1800
PROCESS = secrets.token_hex(16)
FIELDS = {'D': 'manager_name', 'E': 'edr_status', 'G': 'termination_decision_details',
          'I': 'edr_checked_at', 'J': 'termination_record_date', 'K': 'termination_record_number',
          'L': 'edr_officer', 'M': 'edr_notes', 'N': 'full_name', 'O': 'short_name'}
POSITIONS = {key: ord(key) - 65 for key in FIELDS}
LABELS = {'D':'ПІБ для перевірки','E':'Статус ЄДР','G':'Реквізити рішення про припинення',
          'I':'Дата перевірки','J':'Дата запису','K':'Номер запису','L':'УО',
          'M':'Примітки','N':'Повна назва','O':'Скорочена назва'}

def stamp():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds')

def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,
        separators=(',',':'),default=str).encode()).hexdigest()

def sheet_name(sheet):
    if sheet not in SHEETS:
        raise ValueError('Оберіть аркуш ФОП або ЮО')
    return sheet

def literal(value):
    return manual._clean_code(value)

def text(value):
    return '' if value is None else str(value).strip()

def date_info(value, *, trusted_current=False):
    source = edr.admission_resolver.source_instant(value) if trusted_current else None
    parsed = {'kind':'datetime','value':source} if source is not None else verification_instant(value)
    if parsed['kind'] != 'datetime':
        return {'kind':parsed['kind'],'day':'','known':False,'stamp':''}
    local = parsed['value'].astimezone(KYIV)
    # Legacy midnight is not evidence of a recovered observation time.
    known = bool(source is not None or local.hour or local.minute or local.second or local.microsecond)
    if isinstance(value,str) and len(value.strip()) == 10:
        known = False
    return {'kind':'datetime','day':local.date().isoformat(),'known':known,
            'stamp':str(value) if source is not None else local.isoformat(timespec='milliseconds') if known else local.date().isoformat(),
            'instant':parsed['value'].isoformat()}

def relation(incoming, current):
    if incoming['kind']=='invalid' or current['kind']=='invalid': return 'uncertain'
    if incoming['kind']=='blank': return 'absent' if current['kind']=='blank' else 'uncertain'
    if current['kind']=='blank': return 'newer'
    if incoming['day'] != current['day']: return 'newer' if incoming['day']>current['day'] else 'older'
    if not incoming['known'] or not current['known']: return 'uncertain'
    left=datetime.fromisoformat(incoming['instant']);right=datetime.fromisoformat(current['instant'])
    return 'equal' if left==right else 'newer' if left>right else 'older'

def schema(con):
    con.execute('''CREATE TABLE IF NOT EXISTS google_reader_last(
        sheet TEXT PRIMARY KEY CHECK(sheet IN ('ФОП','ЮО')), completed_at TEXT NOT NULL,
        summary_json TEXT NOT NULL)''')
    con.execute('''CREATE TABLE IF NOT EXISTS google_reader_current(
        sheet TEXT PRIMARY KEY CHECK(sheet IN ('ФОП','ЮО')), cycle_id TEXT UNIQUE NOT NULL,
        phase TEXT NOT NULL, expires REAL NOT NULL, payload TEXT NOT NULL,
        plan_json TEXT NOT NULL DEFAULT '')''')
    if 'plan_json' not in {row[1] for row in con.execute('PRAGMA table_info(google_reader_current)')}:
        con.execute("ALTER TABLE google_reader_current ADD COLUMN plan_json TEXT NOT NULL DEFAULT ''")

def chunks(codes, size=500):
    codes=sorted(set(codes))
    for i in range(0,len(codes),size): yield codes[i:i+size]

def rows_for(con, table, codes, suffix=''):
    result=[]
    for part in chunks(codes):
        marks=','.join('?' for _ in part)
        result.extend(dict(r) for r in con.execute(f'SELECT * FROM {table} WHERE supplier_code IN ({marks}) '+suffix,part))
    return result

def states(con,codes):
    """Use canonical batch classification/verification; preserve literal DB keys."""
    codes=set(codes)
    if not codes: return {}
    profiles={r['supplier_code']:r for r in rows_for(con,'supplier_edr_profiles',codes)}
    managers={};history={}
    for row in rows_for(con,'supplier_managers',codes,'ORDER BY id DESC'):
        history.setdefault(row['supplier_code'],[]).append(row)
        if row['is_current']: managers.setdefault(row['supplier_code'],row)
    overrides={r['supplier_code']:r for r in rows_for(con,'supplier_manual_classifications',codes)}
    automatic=classification.resolve_many(con,codes)
    verifications=edr.current_verification_projections(con,codes)
    known=set(profiles)
    for table in ('submissions','registry_contracts'):
        for part in chunks(codes):
            known.update(r[0] for r in con.execute(f"SELECT DISTINCT supplier_code FROM {table} WHERE supplier_code IN ({','.join('?' for _ in part)})",part))
    suspect={code for code,value in automatic.items() if not str(value.get('classification_source')or'').startswith('submissions/') or value.get('classification_reason')=='identifier_text_conflict'}
    legacy_variants=({r[0].strip(' ') for r in con.execute("SELECT DISTINCT supplier_code FROM submissions WHERE supplier_code<>TRIM(supplier_code)") if isinstance(r[0],str) and r[0].strip(' ') in suspect} if suspect else set())
    output={}
    for code in codes:
        profile=profiles.get(code,{})
        manager=managers.get(code,{})
        verification=verifications.get(code,{})
        event=verification.get('selected_event') or {}
        effective=manual.apply_effective(classification.resolve(automatic,code),overrides.get(code))
        values={letter:text(profile.get(field)) for letter,field in FIELDS.items()}
        values['D']=text(manager.get('manager_name') or profile.get('manager_name'))
        values['I']=text(event.get('occurred_at') or verification.get('verification_date') or profile.get('edr_checked_at'))
        values['L']=text(verification.get('verification_officer_raw') or profile.get('edr_officer'))
        route={key:effective.get(key) for key in ('target_sheet','google_sheet_group','manual_classification_revision','classification_source','classification_status')}
        guard={'values':values,'route':route,'manager':{k:manager.get(k) for k in ('id','manager_name','updated_at','source')},
               'event':event,'history':history.get(code,[]),'known':code in known,'identity_variants':code in legacy_variants}
        output[code]={'publication_time_trusted':bool(edr.admission_resolver.event_proof(event) and edr._is_verification_event(event)),'profile':profile,'values':values,'manager':manager,'route':route,
                      'history':history.get(code,[]),'known':code in known,'classification':effective,'identity_error':bool(code in legacy_variants and effective.get('automatic_classification_reason') in ('country_missing_or_unknown','identifier_not_literal_text','identifier_text_conflict')),'guard':digest(guard)}
    return output

def source_rows(source):
    if source.get('complete') is not True: raise ValueError('Не підтверджено повноту читання Google')
    sheet=sheet_name(source.get('sheet'))
    if tuple(source.get('headers') or ()) != edr.HEADERS: raise ValueError('Некоректні заголовки Google A:O')
    if source.get('opposite_complete') is not True: raise ValueError('Не підтверджено контроль міжаркушевих кодів')
    rows=[]
    for entry in source.get('rows',[]):
        cells=entry['values']
        if not any(text(v) for v in cells): continue
        rawcode=cells[1] if len(cells)>1 else None
        try: code=literal(rawcode)
        except ValueError: code=''
        values={k:cells[i] if len(cells)>i else None for k,i in POSITIONS.items()}
        error=entry.get('error','')
        if len(cells)!=15: error='Неповний рядок джерела'
        rows.append({'code':code,'raw_code':rawcode,'values':values,'row':entry['row'],
                     'sheet':sheet,'error':error,'url':entry.get('url','')})
    counts=Counter(r['code'] for r in rows if r['code'])
    other=Counter(source.get('opposite_codes',[]))
    for row in rows:
        row['duplicate']=bool(counts[row['code']]>1 or other[row['code']]) if row['code'] else False
        row['source_guard']=digest({k:row[k] for k in ('code','values','error','duplicate','sheet')})
    return rows

def officer_identity_resolver(con):
    """Read-only full roster + explicit account links; ambiguity never picks a row."""
    from application_officers import normalized_officer_name
    roster = {}
    for row in con.execute('SELECT id,full_name FROM authorized_officers'):
        roster.setdefault(normalized_officer_name(row[1]), set()).add(row[0])
    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='auth_users'").fetchone():
        for row in con.execute('SELECT u.username,u.officer_id FROM auth_users u JOIN authorized_officers o ON o.id=u.officer_id'):
            roster.setdefault(normalized_officer_name(row[0]), set()).add(row[1])
    def resolve(value):
        key = normalized_officer_name(text(value))
        if key in ('', 'не визначено'):
            return ('unknown', '')
        ids = roster.get(key, set())
        if len(ids) > 1:
            return ('ambiguous', key)
        return ('id', next(iter(ids))) if ids else ('raw', text(value))
    return resolve


def plan_row(row,state,officer_identity=None):
    code=row['code']; old=state['values']; values={k:text(v) for k,v in row['values'].items()}
    item={'code':code,'name':old.get('N') or values.get('N') or code,'row':row['row'],'url':row['url'],
          'source_guard':row['source_guard'],'pqm_guard':state['guard'],'before':old,
          'source':values,'raw_source':dict(row['values']),'changes':{},'conflicts':[],'status':'unchanged'}
    if officer_identity:
        item['officer_identity_guard']=digest([officer_identity(old.get('L','')),officer_identity(values.get('L',''))])
    def conflict(field,reason):
        item['conflicts'].append({'field':field,'reason':reason,'pqm':old.get(field,''),'google':values.get(field,'')})
    if not state['known']: item['status']='unusable';item['reason']='Код не зіставлено з постачальником PQM';return item
    if row['error']: conflict('B',row['error'])
    if row['duplicate']: conflict('B','Неоднозначний код: повтор у робочих аркушах')
    effective=state.get('classification') or {}
    item['classification_context']={key:effective.get(key) for key in ('entity_type','automatic_entity_type','automatic_subject_nature','classification_status','classification_source','google_sheet_group','target_sheet')}
    item['classification_context']['actual_sheet']=row['sheet']
    if state.get('identity_error'):
        conflict('B','Ідентифікатор має інший історичний текстовий ключ у заявках; потрібна адресна перевірка, дані не об’єднано')
        item['classification_context']['reason_code']='historical_identifier_variant'
    elif state['route']['target_sheet']!=row['sheet']:
        group=effective.get('google_sheet_group')
        reason='Категорія не має цільового аркуша Google' if group=='nonexistent' else 'Класифікацію постачальника не визначено' if not state['route']['target_sheet'] else 'Аркуш не відповідає підсумковій класифікації постачальника'
        conflict('B',reason)
        item['classification_context']['reason_code']='no_target_sheet' if group=='nonexistent' else 'classification_unresolved' if not state['route']['target_sheet'] else 'sheet_mismatch'
    newdate=date_info(row['values']['I']);olddate=date_info(old['I'],trusted_current=state.get('publication_time_trusted',False));priority=relation(newdate,olddate)
    item['verification_precision']={'pqm':olddate['known'],'google':newdate['known']}
    item['verification_dates']={'pqm':olddate.get('stamp',''),'google':newdate.get('stamp','')}
    if newdate['kind']=='invalid': conflict('I','Некоректна дата перевірки Google')
    if olddate['kind']=='invalid': conflict('I','Неможливо підтвердити поточну дату перевірки PQM')
    try: values['E']=edr.canonical_edr_status(values['E'])
    except ValueError as exc: conflict('E',str(exc))
    def same(key):
        if key != 'L':
            return edr._same(FIELDS[key],old[key],values[key])
        if officer_identity:
            left,right=officer_identity(old[key]),officer_identity(values[key])
            return left==right and left[0]!='ambiguous'
        unknown=lambda v: ' '.join(v.split()).casefold() in ('','не визначено')
        return unknown(old[key]) and unknown(values[key]) or edr._same(FIELDS[key],old[key],values[key])
    different=[k for k in ('D','E','L') if not same(k)]
    if officer_identity and any(officer_identity(v)[0]=='ambiguous' for v in (old['L'],values['L'])):
        conflict('L','Неоднозначне зіставлення УО з довідником')
    if priority=='newer':
        for key in ('D','E','L'):
            if not values[key] or (key=='D' and not edr.valid_manager_name(values[key])) or (key=='L' and not edr._has_edr_checking_officer(values[key])):
                conflict(key,'Новіша перевірка неповна: відсутнє необхідне значення '+LABELS[key])
        for key in different: item['changes'][key]=values[key]
        if newdate['stamp']!=old['I']: item['changes']['I']=newdate['stamp']
        manager_observed=state['manager'].get('updated_at')
        if isinstance(manager_observed,str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})',manager_observed):
            try: manager_observed=datetime.fromisoformat(manager_observed.replace('Z','+00:00'))
            except ValueError: pass
        manager_clock=verification_instant(manager_observed)
        if 'D' in different and manager_clock['kind']=='datetime' and newdate.get('instant') and manager_clock['value']>=datetime.fromisoformat(newdate['instant']):
            conflict('D','Поточне ручне рішення керівника не старіше за перевірку Google')
    elif priority in ('equal','uncertain','absent') and different:
        for key in different: conflict(key,'Різні результати за однакового часу' if priority=='equal' else 'Неможливо визначити актуальність різних результатів перевірки')
    for key in ('N','O'):
        incoming=values[key];previous=old[key]
        if previous and not incoming: conflict(key,'Очищення раніше отриманої назви або прочерку');continue
        if incoming==previous or not incoming: continue
        if key=='N' and incoming in ('—','-'): conflict(key,'Повна назва не може бути прочерком');continue
        if not previous or priority=='newer': item['changes'][key]=incoming
        elif priority!='older': conflict(key,'Різні назви за однакового або невизначеного часу перевірки')
    for key in ('G','J','K','M'):
        value=values[key]
        if key=='J' and value:
            if isinstance(row['values'][key],(int,float)):
                value=(datetime(1899,12,30)+timedelta(days=row['values'][key])).date().isoformat()
            else: value=edr.normalized_date(value)
            if not value: conflict('J','Некоректна непорожня дата запису');continue
        if value!=old[key]: item['changes'][key]=value
    if item['conflicts']: item['status']='conflict';item['changes']={}
    elif item['changes']: item['status']='update'
    if 'D' in item['changes']:
        item['manager_change']=edr.classify_manager_transition(state['manager'],
            {'manager_name':state['profile'].get('manager_name')},values['D'],
            [r['manager_name'] for r in state['history']],state['history'])['kind']
    return item

def preview(con,source):
    rows=source_rows(source);codes={r['code'] for r in rows if r['code']};current=states(con,codes)
    officer_identity=officer_identity_resolver(con)
    items=[];seen=set();bad=0
    for row in rows:
        if not row['code']: bad+=1;continue
        if row['code'] in seen: continue
        seen.add(row['code']);items.append(plan_row(row,current[row['code']],officer_identity))
    summary={'processed':len(codes),'update':0,'unchanged':0,'conflict':0,'unusable':0,'invalid_rows':bad,'fields':{}}
    for item in items:
        summary[item['status']]+=1
        for key in item['changes']: summary['fields'][key]=summary['fields'].get(key,0)+1
    return {'sheet':source['sheet'],'items':items,'summary':summary,'previewed_at':stamp()}

def begin(con,sheet,actor):
    sheet_name(sheet);schema(con)
    try: load(con,sheet)
    except ValueError: pass
    row=con.execute('SELECT phase,expires FROM google_reader_current WHERE sheet=?',(sheet,)).fetchone()
    if row and row['phase'] in ('loading','applying'): raise RuntimeError('Операція цього аркуша вже виконується')
    cycle=secrets.token_hex(16)
    data={'actor':actor,'owner':PROCESS,'processed':0,'total':None,'stage':'loading_source'}
    con.execute("INSERT INTO google_reader_current(sheet,cycle_id,phase,expires,payload) VALUES(?,?,?,?,?) ON CONFLICT(sheet) DO UPDATE SET cycle_id=excluded.cycle_id,phase=excluded.phase,expires=excluded.expires,payload=excluded.payload,plan_json=''",
                (sheet,cycle,'loading',time.time()+TTL,json.dumps(data,ensure_ascii=False)))
    return cycle

def decode_plan(raw):
    # Versioned local storage only; public Preview and its revision are unchanged.
    if isinstance(raw, bytes) and raw.startswith(b'PQM33Z\0'):
        raw=zlib.decompress(raw[7:])
    return json.loads(raw)

def save(con,sheet,cycle,phase,data):
    # Serialize/compress before acquiring the UPDATE write lease. Large mirror
    # fields repeat in source/changes; compressing them avoids an 80 MB write.
    plan_blob=(b'PQM33Z\0'+zlib.compress(json.dumps(data['plan'],ensure_ascii=False).encode('utf-8'))
               if phase=='ready' and 'plan' in data else None)
    changed=con.execute('UPDATE google_reader_current SET phase=?,expires=?,payload=? WHERE sheet=? AND cycle_id=?',
        (phase,time.time()+TTL,json.dumps({k:v for k,v in data.items() if k!='plan'},ensure_ascii=False),sheet,cycle)).rowcount
    if changed!=1: raise RuntimeError('Цикл замінено або видалено')
    if phase=='ready' and 'plan' in data:
        con.execute('UPDATE google_reader_current SET plan_json=? WHERE sheet=? AND cycle_id=?',
            (plan_blob,sheet,cycle))

def load(con,sheet,cycle=None,*,include_plan=True):
    sheet_name(sheet)
    row=con.execute('SELECT sheet,cycle_id,phase,expires,payload FROM google_reader_current WHERE sheet=?',(sheet,)).fetchone()
    if not row or (cycle and row['cycle_id']!=cycle): raise ValueError('Поточний цикл недоступний; сформуйте Preview')
    data=json.loads(row['payload'])
    if row['phase'] in ('loading','applying') and data.get('owner')!=PROCESS:
        data.update(stage='failed',error='Процес перервано. Збережено лише підтверджені результати; повторний Apply заборонено. Сформуйте новий Preview.')
        save(con,sheet,row['cycle_id'],'failed',data)
        row=con.execute('SELECT * FROM google_reader_current WHERE sheet=?',(sheet,)).fetchone()
    if row['expires']<=time.time() and row['phase'] not in ('loading','applying'):
        raise ValueError('Строк поточного циклу минув; сформуйте Preview')
    if include_plan:
        raw=con.execute('SELECT plan_json FROM google_reader_current WHERE sheet=?',(sheet,)).fetchone()[0]
        if raw: data['plan']=decode_plan(raw)
    return row,data

def status(con,sheet,cycle=None,*,details=True):
    schema(con)
    last=con.execute('SELECT completed_at,summary_json FROM google_reader_last WHERE sheet=?',(sheet_name(sheet),)).fetchone()
    result={'sheet':sheet,'last_success':{'at':last['completed_at'],**json.loads(last['summary_json'])} if last else None,'phase':'idle'}
    try:
        row,data=load(con,sheet,cycle,include_plan=False)
        result.update(cycle_id=row['cycle_id'],phase=row['phase'],expires=row['expires'],
                      **{k:v for k,v in data.items() if k not in ('actor','owner','plan')})
        if details and row['phase'] not in ('loading','applying'):
            raw=con.execute('SELECT plan_json FROM google_reader_current WHERE sheet=?',(sheet,)).fetchone()[0]
            if raw: result['items']=decode_plan(raw)['items']
    except ValueError: pass
    return result

def prepare(con,sheet,cycle,source):
    row,data=load(con,sheet,cycle)
    if row['phase']!='loading': raise ValueError('Некоректний етап Preview')
    plan=preview(con,source)
    data.update(plan=plan,summary=plan['summary'],processed=plan['summary']['processed'],
                total=plan['summary']['processed'],stage='preview_ready',revision=digest(plan))
    save(con,sheet,cycle,'ready',data)

def claim(con,sheet,cycle,revision,actor):
    row,data=load(con,sheet,cycle)
    if data['actor']!=actor: raise PermissionError('Preview належить іншому адміністратору')
    if row['phase'] in ('applying','completed','failed'): return False
    if row['phase']!='ready' or data.get('revision')!=revision: raise ValueError('Потрібна чинна ревізія Preview')
    if not any(i['status'] in ('update','unchanged') for i in data['plan']['items']): raise ValueError('Немає придатних постачальників')
    changed=con.execute("UPDATE google_reader_current SET phase='applying' WHERE sheet=? AND cycle_id=? AND phase='ready'",(sheet,cycle)).rowcount==1
    if changed:
        data.update(processed=0,total=len(data['plan']['items']),stage='rechecking_source',owner=PROCESS,
                    result={'successful':0,'updated':0,'unchanged':0,'conflicts':data['plan']['summary']['conflict'],
                            'skipped_stale':0,'errors':0,'fields':{},'error_items':[],'skipped_stale_items':[]})
        save(con,sheet,cycle,'applying',data)
    return changed

def cancel(con,sheet,cycle,actor):
    row,data=load(con,sheet,cycle)
    if data['actor']!=actor: raise PermissionError('Цикл належить іншому адміністратору')
    if row['phase']!='ready': raise RuntimeError('Скасувати можна лише чинний Preview до Apply')
    save(con,sheet,cycle,'canceled',{'stage':'canceled','actor':actor})

def apply_item(con,item,state,at,callbacks):
    code=item['code'];changes=item['changes'];old=state['profile']
    manager_updated=False
    # Persist profile, current manager and verification event in one savepoint.
    if not old:
        con.execute('INSERT INTO supplier_edr_profiles(supplier_code,synced_at) VALUES(?,?)',(code,at))
    updates={FIELDS[k]:v for k,v in changes.items()}
    updates.update(last_google_received_at=at,source_sheet=item['sheet'],source_row=item['row'])
    if changes: updates['synced_at']=at
    con.execute('UPDATE supplier_edr_profiles SET '+','.join(k+'=?' for k in updates)+' WHERE supplier_code=?',(*updates.values(),code))
    if 'D' in changes:
        name=changes['D'];source='Google Sheets: '+item['sheet'];checked=changes.get('I') or item['source']['I']
        kind=item['manager_change']
        callback={'representation_enrichment':'enrich','manager_reestablished':'reestablish',
                  'missing_current_manager':'establish','real_identity_change':'sync'}.get(kind)
        if not callback: raise ValueError('Не підтверджено тип зміни керівника')
        fn=callbacks[callback]
        with nazk_v33.reader_storage_only():
            result=fn(con,code,name,source,edr.normalized_date(checked),checked) if callback in ('sync','enrich') else fn(con,code,name,source,edr.normalized_date(checked))
        if not any(result.get(k) for k in ('changed','established','enriched','reestablished')):
            raise ValueError('Поточний керівник захищений; дані постачальника не записано')
        manager_updated=callback in ('sync','establish','reestablish') and any(result.get(k) for k in ('changed','established','reestablished'))
        if manager_updated: nazk_v33.mark_reader_manager_change(con,code)
    if 'I' in changes:
        after={**state['values'],**changes}
        event={FIELDS[k]:v for k,v in after.items()};event.update(supplier_code=code,source_sheet=item['sheet'],source_row=item['row'])
        event['snapshot_hash']=edr.row_snapshot_hash(event)
        edr._insert_event(con,item=event,event_type='google_clarity',occurred_at=after['I'],officer=after['L'],
            source='Google Sheets: '+item['sheet'],changed_fields=[FIELDS[k] for k in changes],snapshot=event,created_at=at)
    written=con.execute('SELECT * FROM supplier_edr_profiles WHERE supplier_code=?',(code,)).fetchone()
    if not written or written['last_google_received_at']!=at or any(str(written[FIELDS[k]] or '')!=str(v) for k,v in changes.items()):
        raise RuntimeError('Контрольна звірка профілю після запису не пройшла')
    if 'D' in changes:
        manager=con.execute('SELECT manager_name FROM supplier_managers WHERE supplier_code=? AND is_current=1 ORDER BY id DESC LIMIT 1',(code,)).fetchone()
        if not manager or not edr._same('manager_name',manager[0],changes['D']):
            raise RuntimeError('Контрольна звірка керівника після запису не пройшла')
    # Reuse the existing single last-receipt row so every current consumer keeps
    # its established precedence. This is technical metadata, not a business edit.
    con.execute('''INSERT INTO supplier_google_receipts(supplier_code,received_at,actor,source_sheet,source_row,source_fingerprint)
        VALUES(?,?,?,?,?,?) ON CONFLICT(supplier_code) DO UPDATE SET received_at=excluded.received_at,
        actor=excluded.actor,source_sheet=excluded.source_sheet,source_row=excluded.source_row,source_fingerprint=excluded.source_fingerprint''',
        (code,at,item['actor'],item['sheet'],item['row'],item['source_guard']))
    if con.execute('SELECT received_at FROM supplier_google_receipts WHERE supplier_code=?',(code,)).fetchone()[0]!=at:
        raise RuntimeError('Контрольна звірка квитанції після запису не пройшла')
    return {'manager_updated':bool(manager_updated)}

def execute(con,sheet,cycle,source,callbacks):
    row,data=load(con,sheet,cycle)
    if row['phase']!='applying': raise ValueError('Apply не був одноразово прийнятий')
    plan=data['plan'];incoming={r['code']:r for r in source_rows(source) if r['code']}
    result={'planned':plan['summary']['update'],'successful':0,'updated':0,'unchanged':0,
            'conflicts':plan['summary']['conflict'],'skipped_stale':0,'errors':0,'manager_updates':0,'fields':{},'error_items':[],'skipped_stale_items':[]}
    processed=0;items=plan['items']
    for part in (items[i:i+50] for i in range(0,len(items),50)):
        con.execute('BEGIN IMMEDIATE')
        try:
            live=states(con,[i['code'] for i in part])
            officer_identity=officer_identity_resolver(con)
            for item in part:
                processed+=1
                if item['status'] not in ('update','unchanged'): continue
                fresh=incoming.get(item['code']);state=live[item['code']]
                identity_stale=bool(fresh and 'officer_identity_guard' in item and item['officer_identity_guard']!=digest([officer_identity(state['values'].get('L','')),officer_identity(fresh['values'].get('L',''))]))
                if not fresh or fresh['source_guard']!=item['source_guard'] or state['guard']!=item['pqm_guard'] or identity_stale:
                    reason='Рядок відсутній у свіжому читанні Google' if not fresh else 'Дані Google змінилися після Preview' if fresh['source_guard']!=item['source_guard'] else 'Зіставлення УО змінилося після Preview' if identity_stale else 'Дані PQM змінилися після Preview'
                    result['skipped_stale']+=1;result['skipped_stale_items'].append({'code':item['code'],'reason':reason});continue
                con.execute('SAVEPOINT reader_supplier')
                try:
                    saved_item=apply_item(con,{**item,'sheet':sheet,'row':fresh['row'],'actor':data['actor']},state,stamp(),callbacks)
                    con.execute('RELEASE reader_supplier')
                except Exception as exc:
                    con.execute('ROLLBACK TO reader_supplier');con.execute('RELEASE reader_supplier')
                    result['errors']+=1;result['error_items'].append({'code':item['code'],'error':str(exc)});continue
                result['successful']+=1
                result['manager_updates']+=int(saved_item['manager_updated'])
                result['updated' if item['changes'] else 'unchanged']+=1
                for key in item['changes']: result['fields'][key]=result['fields'].get(key,0)+1
            data.update(result=result,processed=processed,total=len(items),stage='applying')
            save(con,sheet,cycle,'applying',data);con.commit()
            # Yield only after the durable portion commit. Back-to-back write
            # leases otherwise starve independent SQLite writers despite short
            # individual transactions. No timeout or supplier boundary changes.
            if processed < len(items): time.sleep(.05)
        except Exception:
            con.rollback();raise
    final='failed' if result['errors'] else 'completed'
    completed_at=stamp()
    if not result['errors'] and result['successful']:
        con.execute('INSERT INTO google_reader_last VALUES(?,?,?) ON CONFLICT(sheet) DO UPDATE SET completed_at=excluded.completed_at,summary_json=excluded.summary_json',
                    (sheet,completed_at,json.dumps({k:result[k] for k in ('successful','updated','unchanged','conflicts','skipped_stale','manager_updates')},ensure_ascii=False)))
    data.update(result=result,stage=final,finished_at=completed_at)
    save(con,sheet,cycle,final,data);con.commit()
    return result

def fail(con,sheet,cycle,error):
    row,data=load(con,sheet,cycle)
    if row['phase']=='completed': return
    # A crash after a committed portion retains that portion's real counters.
    data.update(stage='failed',error=str(error))
    save(con,sheet,cycle,'failed',data)

def conflicts(preview):
    rows=[]
    for item in preview.get('items',[]):
        for conflict in item['conflicts']:
            rows.append([item['code'],item['name'],LABELS.get(conflict['field'],'Код / аркуш'),
                         conflict['pqm'],conflict['google'],conflict['reason'],item['url']])
    return rows


def conflicts_xlsx(plan):
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font
    book=Workbook();tab=book.active;tab.title='Конфлікти Google'
    tab.append(['Код','Найменування','Поле','PQM','Google Sheets','Причина','Рядок Google Sheets','Перевірка PQM · вихідна дата/час','Перевірка Google Sheets · вихідна дата/час'])
    items={item['code']:item for item in plan['items']}
    for values in conflicts(plan):
        item=items[values[0]]
        tab.append([*values,item.get('before',{}).get('I',''),item.get('source',{}).get('I','')])
        for cell in tab[tab.max_row]:
            cell.data_type='s';cell.alignment=Alignment(vertical='top',wrap_text=True)
        tab.cell(tab.max_row,1).number_format='@'
        context=item.get('classification_context') or {}
        if context:
            tab.cell(tab.max_row,6).value=values[5]+' · Фактичний аркуш: '+str(context.get('actual_sheet') or '∅')+'; автоматичний тип: '+str(context.get('automatic_entity_type') or '∅')+'; підсумковий тип: '+str(context.get('entity_type') or '∅')+'; група: '+str(context.get('google_sheet_group') or '∅')+'; очікуваний аркуш: '+str(context.get('target_sheet') or 'немає')
        if values[2]==LABELS['I']:
            for column,side in ((4,'pqm'),(5,'google')):
                value=(item.get('verification_dates') or {}).get(side)
                if value:
                    parsed=datetime.fromisoformat(value)
                    tab.cell(tab.max_row,column).value=parsed.strftime('%d.%m.%Y, %H:%M') if (item.get('verification_precision') or {}).get(side) else parsed.strftime('%d.%m.%Y')
        url=values[-1]
        if url.startswith('https://docs.google.com/spreadsheets/'):
            tab.cell(tab.max_row,7).value='Відкрити рядок';tab.cell(tab.max_row,7).hyperlink=url;tab.cell(tab.max_row,7).style='Hyperlink'
    for cell in tab[1]:cell.font=Font(bold=True)
    for key,width in zip('ABCDEFGHI',(18,38,28,38,38,55,48,38,38)):tab.column_dimensions[key].width=width
    tab.freeze_panes='A2';tab.auto_filter.ref=tab.dimensions
    output=BytesIO();book.save(output);return output.getvalue()
