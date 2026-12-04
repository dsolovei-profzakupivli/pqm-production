"""Build the separate, fail-closed closeout matrix from the addressed Linux run."""
from collections import Counter
import csv
from hashlib import file_digest
import json
import os
from pathlib import Path
import re
import sys

ROOT = Path(sys.argv[1]).resolve()
ROOT.mkdir(parents=True, exist_ok=True)
COMMIT = '49946a7405d3bd7ca5e922c5d553094176a37c97'
TREE = '0d7ae5e7c35ab6891957b262c0f66e265359a2e9'
SIZES = ((900, 768), (1366, 768), (1440, 900), (1600, 900), (1920, 1080))
EXPECTED = {(w,h,z,t,s) for w,h in SIZES for z in (0.9,1) for t in ('light','dark') for s in (False,True)}
RETAINED = {(900,768,1,'light',False), (900,768,1,'light',True)}
PRIOR_FILES = {
    'prior-matrix.jsonl':'8a7a820840ae20ccbdafade883dde071fcff839b5a0d23121796b66996f68137',
    'matrix-900x768-1-light-control.png':'6c037a3f026350bfa4918dc100c7d1083f1dfeca9c17b84e19a303fc524a2158',
    'matrix-900x768-1-light-winter.png':'08a081bf6cce56b0922295fa4338cd2ebdea19554551482f5f1fda7b63d377cc',
}
GROUPS = {
    'Linux native zoom, screen size, theme and seasonal state': ['matrix'],
    'Linux functional popup layers': ['matrix'],
    'Linux full seasonal cycles and year-round cat': ['cycle-light','cycle-dark','decorations-light','decorations-dark','calendar-cat'],
    'Linux Sandbox early switch, opt-out and Kyiv boundaries': ['calendar-early-off','calendar-early-on','calendar-production-marker'],
}


def records(name):
    file = ROOT / f'{name}.jsonl'
    if not file.is_file():
        return []
    return [json.loads(line) for line in file.read_text(encoding='utf8').splitlines()]


def key(cell):
    return tuple(cell[k] for k in ('width','height','zoom','theme','winter'))


def csv_write(name, fields, rows):
    with (ROOT / name).open('w', encoding='utf-8-sig', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


scenarios = {name: records(name) for name in dict.fromkeys(name for modes in GROUPS.values() for name in modes)}


def status(rows):
    if not rows:
        return 'NOT_RUN'
    if any((row['commit'],row['tree'],row['platform']) != (COMMIT,TREE,'linux') for row in rows):
        return 'ERROR'
    if any(row.get('error') or row.get('status') == 'FAIL' for row in rows):
        return 'FAIL'
    versions = [row for row in rows if row.get('phase') == 'browser']
    if not (len(versions) == 1 and versions[0]['product'].startswith('Chrome/') and 'Linux' in versions[0]['userAgent']):
        return 'ERROR'
    return 'PASS' if rows[-1].get('phase') == 'complete' and rows[-1].get('status') == 'PASS' else 'BLOCKED'


def appearance(value, theme, account=False):
    return (value and all(value.get(key) == theme for key in ('html','body','scheme'))
            and value.get('page') == ('#0b172a' if theme == 'dark' else '#f5f7f8')
            and value.get('topbar') == ('rgb(19, 40, 64)' if theme == 'dark' else 'rgb(255, 255, 255)')
            and (not account or (value.get('account') == theme and value.get('dialog') == value.get('topbar'))))


def digest(path):
    if path.is_file():
        with path.open('rb') as stream:
            return file_digest(stream, 'sha256').hexdigest()
    return None


prior_valid = all(digest(ROOT/name) == expected for name,expected in PRIOR_FILES.items())
prior = records('prior-matrix') if prior_valid else []
prior_rows = [row for row in prior if row.get('cell') and key(row['cell']) in RETAINED]
prior_valid = prior_valid and all((row['commit'],row['tree'],row['platform']) == (COMMIT,TREE,'linux') for row in prior)
if not prior_valid:
    prior_rows = []
matrix_current = scenarios['matrix']
matrix = matrix_current + prior_rows
counts = Counter(key(row['cell']) for row in matrix if row.get('phase') == 'matrix-finish' and row.get('status') == 'PASS')
starts = {key(row['cell']):row for row in matrix if row.get('phase') == 'matrix-start'}
finishes = {key(row['cell']):row for row in matrix_current if row.get('phase') == 'matrix-finish'}
attempted = {key(row['cell']) for row in matrix_current if row.get('cell')}
zoom_complete = (prior_valid and attempted == EXPECTED - RETAINED and set(counts) == EXPECTED
                 and all(value == 1 for value in counts.values()))
zoom_rows = []
for width,height,zoom,theme,winter in sorted(EXPECTED):
    cell = (width,height,zoom,theme,winter)
    start = starts.get(cell,{})
    observed = start.get('observed',{})
    finish = finishes.get(cell,{})
    theme_ok = cell in RETAINED or (appearance(start.get('themeObserved'),theme)
        and appearance(start.get('appearance',{}).get('applied'),theme,account=True)
        and appearance(finish.get('themeObserved'),theme))
    native_ok = (start.get('cell',{}).get('measuredZoom') == zoom and
                 (observed.get('outerWidth'), observed.get('outerHeight')) == (width,height) and
                 observed.get('overflow') is False and str(observed.get('styleZoom')) in ('1','1.0') and
                 observed.get('star') is winter)
    has_error = any(row.get('phase') == 'error' and row.get('cell') and key(row['cell']) == cell for row in matrix_current)
    status_cell = ('FAIL' if has_error else 'PASS' if counts[cell] == 1 and theme_ok and native_ok
                   else 'ERROR' if counts[cell] else 'NOT_RUN')
    zoom_rows.append({'width':width,'height':height,'zoom':zoom,'theme':theme,'winter':winter,
                      'measured_zoom':start.get('cell',{}).get('measuredZoom',''),
                      'viewport':f"{observed['innerWidth']}x{observed['innerHeight']}" if observed else '',
                      'actual_theme':theme if counts[cell] and theme_ok else start.get('themeObserved',{}).get('html',''),
                      'source_run':47292977712 if cell in RETAINED and prior_valid else os.environ.get('GITHUB_RUN_ID',''),
                      'status':status_cell, 'screenshot':f'matrix-{width}x{height}-{zoom:g}-{theme}-{ "winter" if winter else "control"}.png' if counts[cell] else ''})
csv_write('native-zoom-matrix.csv',list(zoom_rows[0]),zoom_rows)
zoom_complete = zoom_complete and all(row['status'] == 'PASS' and (ROOT/row['screenshot']).is_file()
                                      for row in zoom_rows)

layer_rows = []
current = None
for row in matrix:
    if row.get('phase') == 'started':
        current = row['layer']
    if row.get('phase') in ('finished','error') and row.get('cell'):
        layer_rows.append({**row['cell'],'layer':row.get('layer', current),'mode':row.get('mode',''),
                           'status':row.get('status','FAIL'),'scroll':row.get('scroll',{}).get('vertical',''),
                           'source_run':47292977712 if key(row['cell']) in RETAINED else os.environ.get('GITHUB_RUN_ID',''),
                           'detail': row.get('error','')})
        current = None
csv_write('popup-matrix.csv',['width','height','zoom','measuredZoom','theme','winter','layer','mode','status','scroll','source_run','detail'],layer_rows)
core_layers = {'work queue statistics settings','work queue filter drawer','personal settings','registry filter drawer',
               '#statusFilter','#marketplaceDecisionFilter','registry toolbar menu','registry nested dropdowns',
               '#columnsDialog','#cardsDialog','browser profile prompt','supplier registry dropdowns','EDR monitoring filters',
               'new chat','chat message reaction menu','notification toast','appeals confirmation'}
catalogue_path=ROOT/'surface-catalogue.json'
catalogue=json.loads(catalogue_path.read_bytes()) if catalogue_path.is_file() else {}
static_modals={'#'+row['id'] for row in catalogue.get('static_index_layers',[]) if row['tag']=='dialog' and row['id']}
static_modals -= {'#accountSettingsDialog','#newChatDialog'}  # Recorded by their user-facing scenario names.
dynamic_modals={'#historyColumnsDialog','#formedProtocolDialog','.system-width-dialog','#auditValueDialog'}
cells_with_layers={cell:{row['layer'] for row in layer_rows if key(row)==cell and row['status']=='PASS'} for cell in EXPECTED}
required_layers=core_layers | static_modals | dynamic_modals
popup_missing=[{'cell':cell,'missing':sorted(required_layers - cells_with_layers[cell])} for cell in sorted(EXPECTED)
               if not required_layers <= cells_with_layers[cell]]
keys_expected = [('ArrowUp','')] + [('ArrowDown',value) for value in
    ('individual_entrepreneur','legal_entity','foreign_legal_entity','unknown','unknown')] + [
    ('ArrowUp',value) for value in ('foreign_legal_entity','legal_entity','individual_entrepreneur','')]
keyboard_cells = {key(row['cell']) for row in matrix_current if row.get('layer')=='work queue filter drawer'
                  and row.get('phase')=='finished' and row.get('status')=='PASS'
                  and [(entry.get('key'),entry.get('value')) for entry in row.get('keyboardValues',[])] == keys_expected
                  and row.get('actualTheme')==row['cell']['theme']}
settings_theme_cells = {key(row['cell']) for row in matrix_current if row.get('layer')=='personal settings'
                        and row.get('phase')=='finished' and row.get('status')=='PASS'
                        and appearance(row.get('appearance'),row['cell']['theme'],account=True)}
popup_complete=(zoom_complete and bool(static_modals) and not popup_missing and
                keyboard_cells == settings_theme_cells == EXPECTED - RETAINED)

motion_complete = all(
    [row['mark'] for row in scenarios['cycle-'+theme] if row.get('check')=='sleigh natural cycle'] == [6500,30000,96500,123000,170000,187000]
    and all(any(row.get('phase')=='theme-verified' and appearance(row.get('appearance',{}).get('applied'),theme,account=True)
                for row in scenarios[mode+'-'+theme]) for mode in ('cycle','decorations'))
    and any(row.get('check')=='motion and reduced-motion assertions' and row.get('status')=='PASS' for row in scenarios['decorations-'+theme])
    and any(row.get('phase')=='snowman-sequence' and row.get('status')=='PASS' for row in scenarios['decorations-'+theme])
    for theme in ('light','dark')) and any(row.get('check')=='natural bilateral blink in light post-season messages' for row in scenarios['calendar-cat'])
cat_labels = ('light winter Work Queue','dark winter opted out Work Queue','dark opted out after reload',
              'dark post-season Registry','light post-season messages','light midsummer messages')
motion_complete = motion_complete and {
    row.get('label') for row in scenarios['calendar-cat'] if row.get('check')=='cat cursor and neutral animation'
    and row.get('cat')=='on' and appearance(row.get('themeObserved'),row['label'].split()[0])
} == set(cat_labels)
calendar_complete=(all(any(row.get('check')=='Sandbox early-access matrix' and row.get('status')=='PASS' for row in scenarios[mode])
                       for mode in ('calendar-early-off','calendar-early-on'))
                   and any(row.get('check')=='early switch respects opt-out' and row.get('winter')=='off'
                           and row.get('cat')=='on' for row in scenarios['calendar-early-on'])
                   and any(row.get('phase')=='negative-non-sandbox' and row.get('status')=='PASS' for row in scenarios['calendar-production-marker']))

group_rows = []
for index,(name,modes) in enumerate(GROUPS.items()):
    observed = {mode:status(scenarios[mode]) for mode in modes}
    if all(value == 'PASS' for value in observed.values()):
        summary = 'PASS'
    elif 'FAIL' in observed.values():
        summary = 'FAIL'
    elif 'ERROR' in observed.values():
        summary = 'ERROR'
    elif all(value == 'NOT_RUN' for value in observed.values()):
        summary = 'NOT_RUN'
    else:
        summary = 'BLOCKED'
    if summary == 'PASS' and not [zoom_complete, popup_complete, motion_complete, calendar_complete][index]:
        summary = 'ERROR'
    group_rows.append({'group':name,'gate':'47284657667: GO','prior_browser_status':'NOT_RUN',
                       'status':summary,'evidence':' | '.join(mode+'.jsonl' for mode in modes),
                       'scenario_statuses':json.dumps(observed)})
csv_write('browser-closeout-matrix.csv',list(group_rows[0]),group_rows)

identity = (ROOT/'candidate.txt').read_text(encoding='utf8').split() if (ROOT/'candidate.txt').is_file() else []
helper = (ROOT/'helper.txt').read_text(encoding='utf8').split() if (ROOT/'helper.txt').is_file() else []
identity_ok = (identity == [COMMIT,'e60d5a441a0ae6c8b868a861f760cc66b9ee3011',TREE]
               and len(helper) == 3 and helper[:2] == [os.environ.get('GITHUB_SHA'),COMMIT]
               and all(re.fullmatch(r'[0-9a-f]{40}', field) for field in helper))
exit_file = ROOT/'scenario-exits.log'
all_exits_ok = (exit_file.is_file() and Counter(exit_file.read_text(encoding='utf-8').splitlines()) ==
                Counter(mode + ' PASS' for mode in scenarios))
verdict = 'GO' if identity_ok and all_exits_ok and all(row['status'] == 'PASS' for row in group_rows) else 'NO-GO'
report = {'verdict':verdict,'original_gate':{'run_id':47284657667,'verdict':'GO'},
          'browser_run_id':os.environ.get('GITHUB_RUN_ID'),'identity_validated':identity_ok,
          'candidate':identity,'helper':helper,'native_zoom_cells':sum(row['status'] == 'PASS' for row in zoom_rows),
          'current_pass_cells':sum(row['status'] == 'PASS' and key(row) not in RETAINED for row in zoom_rows),
          'prior_browser':{'run_id':47292977712,'verdict':'NO-GO','retained_cells':sum(
              row['status'] == 'PASS' and key(row) in RETAINED for row in zoom_rows)},
          'scenario_exits_verified':all_exits_ok,
          'popup_records':len(layer_rows),'popup_missing':popup_missing,'groups':group_rows}
(ROOT/'browser-closeout-results.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')

checksums = []
for file in sorted(ROOT.iterdir()):
    if file.is_file() and file.name != 'SHA256SUMS':
        with file.open('rb') as stream:
            checksums.append(f'{file_digest(stream,"sha256").hexdigest()}  {file.name}\n')
(ROOT/'SHA256SUMS').write_text(''.join(checksums),encoding='utf8')
print(json.dumps(report,indent=2))
raise SystemExit(0 if verdict == 'GO' or not os.environ.get('GITHUB_ACTIONS') else 1)
