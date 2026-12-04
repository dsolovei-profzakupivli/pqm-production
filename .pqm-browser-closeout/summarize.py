"""Merge only new Linux evidence for the 66 outstanding layer checks."""
import csv
from hashlib import file_digest
import json
import os
from pathlib import Path
import re
import sys

ROOT = Path(sys.argv[1])
BASE = Path(__file__).with_name('baseline.json')
plan = json.loads(BASE.read_bytes())
run = os.environ.get('GITHUB_RUN_ID','')
helper = os.environ.get('GITHUB_SHA','')
candidate = plan['candidate']
tree = plan['tree']


def words(name):
    path = ROOT/name
    return path.read_text(encoding='utf-8').split() if path.is_file() else []


def key(cell):
    return tuple(cell[name] for name in ('width','height','zoom','theme','winter'))


def appearance(dark, account=False):
    return (dark and all(dark.get(field)=='dark' for field in ('html','body','scheme'))
            and dark.get('page')=='#0b172a' and dark.get('topbar')=='rgb(19, 40, 64)'
            and (not account or (dark.get('account')=='dark' and dark.get('dialog')==dark.get('topbar'))))


def table(name, rows):
    with (ROOT/name).open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def png(name):
    path=ROOT/name
    if not path.is_file():
        return False
    with path.open('rb') as stream:
        return stream.read(8)==b'\x89PNG\r\n\x1a\n'


ROOT.mkdir(parents=True,exist_ok=True)
cells = plan['cells']
targets = {tuple(row['cell']):set(row['missing']) for row in cells if row['missing']}
assert len(cells)==40 and len({tuple(row['cell']) for row in cells})==40
assert len(targets)==2 and all(len(layers)==33 for layers in targets.values())
assert sum(len(row['passing']) for row in cells)==1814
candidate_record = words('candidate.txt')
helper_record = words('helper.txt')
identity_ok = (candidate_record==[candidate,'e60d5a441a0ae6c8b868a861f760cc66b9ee3011',tree]
               and len(helper_record)==3 and helper_record[:2]==[helper,candidate]
               and all(re.fullmatch(r'[0-9a-f]{40}',value) for value in helper_record))
path=ROOT/'remaining.jsonl'
records=[json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()] if path.exists() else []
browser=[row for row in records if row['phase']=='browser']
linux_ok = (len(browser)==1 and browser[0].get('product','').startswith('Chrome/')
            and 'Linux' in browser[0].get('userAgent','') and bool(re.fullmatch(r'[1-9][0-9]*',run))
            and all((row['commit'],row['tree'],row['platform'],row['scenario'])==
                    (candidate,tree,'linux','remaining') for row in records))
run_rows=[row for row in records if row['phase']=='run-finish']
run_ok=(len(run_rows)==1 and run_rows[0]==records[-1]
        and run_rows[0]['status']=='PASS' and run_rows[0]['runErrors']==0 and run_rows[0]['cellErrors']==0
        and not any(row['phase']=='run-error' for row in records) and words('scenario-exit.txt')==['0'])
scope_ok=all(
    (not row.get('cell') or key(row['cell']) in targets)
    and not (row.get('cell') and row['phase'] in ('run-error','run-finish'))
    and (row['phase'] not in ('started','finished') or
         (row.get('cell') and row.get('layer') in targets.get(key(row['cell']),set())))
    for row in records
)

combined=[]
layer_rows=[]
for prior in cells:
    w,h,z,theme,winter=prior['cell']
    requested=tuple(prior['cell'])
    original=prior['source']
    layers={name:(original,'matrix.jsonl',lines) for name,lines in prior['passing'].items()}
    status='PASS'
    screenshot=prior['screenshot']
    if requested in targets:
        status='NOT_RUN'
        rows=[(line,row) for line,row in enumerate(records,1) if row.get('cell') and key(row['cell'])==requested]
        start=[row for _,row in rows if row['phase']=='matrix-start']
        started=[row['layer'] for _,row in rows if row['phase']=='started']
        finished=[(line,row) for line,row in rows if row['phase']=='finished']
        close=[row for _,row in rows if row['phase']=='matrix-finish']
        geo=[row for _,row in rows if row['phase']=='chat-geometry' and row.get('stage')=='stable-before-click']
        click=[row for _,row in rows if row['phase']=='chat-geometry' and row.get('stage')=='actual-pointerdown']
        chat=[row for _,row in rows if row['phase']=='chat-read-verified']
        context_ok = (len(start)==1 and start[0]['measuredZoom']==z and appearance(start[0]['themeObserved'])
            and appearance(start[0]['appearance']['applied'],account=True)
            and (start[0]['observed']['outerWidth'],start[0]['observed']['outerHeight'])==(w,h)
            and start[0]['observed']['winter']=='off' and start[0]['observed']['overflow'] is False
            and str(start[0]['observed']['styleZoom']) in ('1','1.0')
            and abs(start[0]['observed']['dpr']-z)<.01)
        scoped = (len(set(started))==len(started)
                  and len({row['layer'] for _,row in finished})==len(finished)
                  and all(row['layer'] in prior['missing'] and row['layer'] in started for _,row in finished))
        if identity_ok and linux_ok and scope_ok and context_ok and scoped:
            for line,row in finished:
                if row['status']=='PASS':
                    layers[row['layer']]=(int(run),'remaining.jsonl',[line])
        if rows:
            status='FAIL' if any(row['phase']=='cell-error' for _,row in rows) else 'INCOMPLETE'
            shot=f'remaining-{w}x{h}-{z:g}-{theme}-control.png'
            if (len(layers)==47 and len(close)==1 and close[0]['status']=='PASS' and close[0]['passed']==33
                    and len(geo)==1 and geo[0]['button'] and geo[0]['topbar'] and geo[0]['point'] and geo[0]['hit']['target']
                    and len(click)==1 and click[0]['target'] and click[0]['button'] and click[0]['topbar'] and click[0]['point']
                    and len(chat)==1 and chat[0]['messageId']==71017 and png(shot) and status!='FAIL'):
                status='PASS'
                screenshot=shot
    combined.append(dict(width=w,height=h,zoom=z,theme=theme,winter=winter,native_zoom_status='PASS',
                         native_observed=prior['nativeZoom'],viewport='x'.join(map(str,prior['viewport'])),
                         native_source_run=original,baseline_popup_passes=len(prior['passing']),
                         addressed_popup_passes=len(layers)-len(prior['passing']),popup_status=status,
                         baseline_evidence=f"matrix.jsonl:{prior['start']}"+(f",{prior['finish']}" if prior['finish'] else ''),
                         screenshot=screenshot,screenshot_source_run=int(run) if screenshot.startswith('remaining-') else original))
    for name in sorted(set(prior['passing'])|set(prior['missing'])):
        source,filename,lines=layers.get(name,('', '', []))
        layer_rows.append(dict(width=w,height=h,zoom=z,theme=theme,winter=winter,layer=name,
            status='PASS' if lines else 'NOT_CONFIRMED',source_run=source,evidence=filename,lines=','.join(map(str,lines))))

table('browser-closeout-matrix.csv',combined)
table('popup-matrix.csv',layer_rows)
closed=sum(row['popup_status']=='PASS' for row in combined)
added=sum(row['addressed_popup_passes'] for row in combined)
verdict='GO' if identity_ok and linux_ok and run_ok and scope_ok and closed==40 and added==66 else 'NO-GO'
report=dict(verdict=verdict,original_gate=plan['originalGate'],prior_runs=plan['priorRuns'],
            correction=plan['correction'],prior_groups=plan['priorGroups'],browser_run_id=run,
            identity_validated=identity_ok,candidate=candidate_record,helper=helper_record,
            linux_verified=linux_ok,scope_verified=scope_ok,scenario_exit_verified=run_ok,
            native_zoom_cells=40,popup_complete_cells=closed,addressed_checks=added,outstanding=66-added)
(ROOT/'browser-closeout-results.json').write_bytes((json.dumps(report,indent=2)+'\n').encode())
(ROOT/'baseline.json').write_bytes(BASE.read_bytes())
checks=[]
for file in sorted(ROOT.iterdir()):
    if file.is_file() and file.name!='SHA256SUMS':
        with file.open('rb') as stream:
            checks.append(f'{file_digest(stream,"sha256").hexdigest()}  {file.name}\n')
(ROOT/'SHA256SUMS').write_bytes(''.join(checks).encode())
print(json.dumps(report,indent=2))
raise SystemExit(int(verdict!='GO' and bool(os.environ.get('GITHUB_ACTIONS'))))
