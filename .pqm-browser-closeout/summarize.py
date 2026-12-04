"""Build the separate, fail-closed closeout matrix from the addressed Linux run."""
from collections import Counter
import csv
from hashlib import file_digest
import json
import os
from pathlib import Path
import sys

ROOT = Path(sys.argv[1]).resolve()
ROOT.mkdir(parents=True, exist_ok=True)
COMMIT = '49946a7405d3bd7ca5e922c5d553094176a37c97'
TREE = '0d7ae5e7c35ab6891957b262c0f66e265359a2e9'
SIZES = ((900, 768), (1366, 768), (1440, 900), (1600, 900), (1920, 1080))
EXPECTED = {(w,h,z,t,s) for w,h in SIZES for z in (0.9,1) for t in ('light','dark') for s in (False,True)}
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


matrix = scenarios['matrix']
counts = Counter(key(row['cell']) for row in matrix if row.get('phase') == 'matrix-finish' and row.get('status') == 'PASS')
starts = {key(row['cell']):row for row in matrix if row.get('phase') == 'matrix-start'}
zoom_complete = set(counts) == EXPECTED and all(value == 1 for value in counts.values())
zoom_rows = []
for width,height,zoom,theme,winter in sorted(EXPECTED):
    cell = (width,height,zoom,theme,winter)
    start = starts.get(cell,{})
    observed = start.get('observed',{})
    status_cell = 'PASS' if counts[cell] == 1 else 'FAIL' if any(
        row.get('phase') == 'error' and row.get('cell') and key(row['cell']) == cell for row in matrix) else 'NOT_RUN'
    zoom_rows.append({'width':width,'height':height,'zoom':zoom,'theme':theme,'winter':winter,
                      'measured_zoom':start.get('cell',{}).get('measuredZoom',''),
                      'viewport':f"{observed['innerWidth']}x{observed['innerHeight']}" if observed else '',
                      'status':status_cell, 'screenshot':f'matrix-{width}x{height}-{zoom:g}-{theme}-{ "winter" if winter else "control"}.png' if counts[cell] else ''})
csv_write('native-zoom-matrix.csv',list(zoom_rows[0]),zoom_rows)
zoom_complete = zoom_complete and all(row['measured_zoom'] == row['zoom'] and (ROOT/row['screenshot']).is_file()
                                      for row in zoom_rows)

layer_rows = []
current = None
for row in matrix:
    if row.get('phase') == 'started':
        current = row['layer']
    if row.get('phase') in ('finished','error') and row.get('cell'):
        layer_rows.append({**row['cell'],'layer':row.get('layer', current),'mode':row.get('mode',''),
                           'status':row.get('status','FAIL'),'scroll':row.get('scroll',{}).get('vertical',''),
                           'detail': row.get('error','')})
        current = None
csv_write('popup-matrix.csv',['width','height','zoom','measuredZoom','theme','winter','layer','mode','status','scroll','detail'],layer_rows)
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
popup_complete=bool(static_modals) and not popup_missing

motion_complete = all(
    [row['mark'] for row in scenarios['cycle-'+theme] if row.get('check')=='sleigh natural cycle'] == [6500,30000,96500,123000,170000,187000]
    and any(row.get('check')=='motion and reduced-motion assertions' and row.get('status')=='PASS' for row in scenarios['decorations-'+theme])
    and any(row.get('phase')=='snowman-sequence' and row.get('status')=='PASS' for row in scenarios['decorations-'+theme])
    for theme in ('light','dark')) and any(row.get('check')=='natural bilateral blink in light post-season messages' for row in scenarios['calendar-cat'])
calendar_complete=(all(any(row.get('check')=='Sandbox early-access matrix' and row.get('status')=='PASS' for row in scenarios[mode])
                       for mode in ('calendar-early-off','calendar-early-on'))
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
               and len(helper) == 3 and helper[:2] == [os.environ.get('GITHUB_SHA'),COMMIT])
verdict = 'GO' if identity_ok and all(row['status'] == 'PASS' for row in group_rows) else 'NO-GO'
report = {'verdict':verdict,'original_gate':{'run_id':47284657667,'verdict':'GO'},
          'browser_run_id':os.environ.get('GITHUB_RUN_ID'),'identity_validated':identity_ok,
          'candidate':identity,'helper':helper,'native_zoom_cells':sum(counts.values()),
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
