"""Prepare synthetic browser evidence. No Live service, credentials or business writes."""
import ast
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from validation.test_v313_exports import mixed,server
from validation.test_v313_followup import committed_outcomes
import edr_review_exports as review


def main():
    output=Path(os.environ['PQM_V313_OUTPUT']);output.mkdir(parents=True,exist_ok=True)
    app=(ROOT/'app.js').read_text(encoding='utf-8')
    component=app[app.index('let supplierEdrTimer=null'):app.index('function edrMonitoringParams()')]
    component+=app[app.index('function supplierEdrDatesHtml('):app.index('function nazkRegistrySourceNotice(')]
    # Keep the historical test file untouched; reuse its presentation-only harness.
    parsed=ast.parse((ROOT/'validation/v31_2/browser.py').read_text(encoding='utf-8'))
    prefix=next(ast.literal_eval(n.value) for n in parsed.body if isinstance(n,ast.Assign)
                and any(isinstance(t,ast.Name) and t.id=='prefix' for t in n.targets))
    prefix+="let currentMe={role:'admin'};globalThis.__edrToasts=[];toast=(message)=>globalThis.__edrToasts.push(message);\n"
    handlers='\n'.join(line for line in app.splitlines() if any(line.startswith("$('#"+name+"').onclick=") for name in ('supplierEdrConflictExport','supplierEdrPlannedExport','supplierEdrFilteredExport','supplierEdrApplyExport')))
    (output/'component.js').write_text(prefix+component+'\nloadSupplierEdrStatus=async()=>({});\n'+handlers,encoding='utf-8')
    parsed=ast.parse((ROOT/'sandbox_runtime.py').read_text(encoding='utf-8'))
    fn=next(n for n in parsed.body if isinstance(n,ast.FunctionDef) and n.name=='decorate_html')
    namespace={'ROOT':ROOT,'os':os}
    exec(compile(ast.Module(body=[fn],type_ignores=[]),'<decorate-only>','exec'),namespace)
    with patch.dict(os.environ,{'PQM_SANDBOX':'1'}):html=namespace['decorate_html']((ROOT/'index.html').read_bytes())
    (output/'shell.html').write_bytes(html)
    cards=[]
    for i in range(77):
        card=mixed(str(i+1).zfill(8));card['changes']=card['changes'][:1];card['ready_to_apply']=i<7
        if i<6:card['changes'][0]['action']='update';card['conflicts']=[];card['bucket']='business_changes'
        if i==6:card['changes'].append(mixed()['changes'][1])
        cards.append(card)
    cards=review.decorate(cards)
    native=committed_outcomes()
    actual=native['cards']
    unavailable={}
    store=review.Snapshots(clock=lambda:2000)
    for kind in ('preview','actual'):
        try:store.get('unavailable',('synthetic','session'),kind)
        except review.SnapshotUnavailable as error:unavailable[kind]=str(error)
    data={'suppliers':cards,'summary':review.metrics(cards,{'total_rows':77,'eligible':7}),
          'conflicts_total':71,'conflicts':[],'details_complete':True,'source_fingerprint':'a'*64,
          'state_digest':'b'*64,'sandbox_partial_apply':True,'export_snapshot_id':'synthetic-preview-id','actual_cards':actual,'actual_summary':native['summary'],'rollback_state':native['rollback_state'],'saved_profiles':native['saved'],'unavailable_messages':unavailable}
    (output/'browser-fixture.json').write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
    (output/'sample-actual.xlsx').write_bytes(native['xlsx'])
    (output/'sample.xlsx').write_bytes(server.supplier_edr_preview_xlsx({'mode':'conflicts','suppliers':cards[6:7]}))
    subprocess.run([os.environ.get('PQM_NODE') or shutil.which('node'),str(ROOT/'validation/v3132_browser.cjs')],
                   cwd=ROOT,check=True)


if __name__=='__main__':main()
