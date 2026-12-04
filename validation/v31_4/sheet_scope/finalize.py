"""Offline functional comparison and sealed artifacts; outside measured cgroups."""
import argparse,csv,hashlib,json,sys
from pathlib import Path
import compare,evidence,core

def validate_selection(cases,selection,stage):
    if stage=='full':
        if len(cases)!=15:raise RuntimeError('Incomplete comparative matrix')
        return True
    expected=[['A','fop'],['A','legal'],['conflicts','fop'],['conflicts','legal']]
    if stage!='first20' or selection.get('stage')!=stage or selection.get('cases')!=expected or selection.get('cycles_per_case')!=5 or selection.get('stop_on_resource_no_go') is not True:raise RuntimeError('Invalid first-stage contract')
    names=['full-'+s+'-'+c for s,c in expected]
    if not cases or [r['case'] for r in cases]!=names[:len(cases)] or len(cases)>4:raise RuntimeError('Unexpected, reordered or duplicate first-stage case')
    return len(cases)==4

def proof_matches(path,callback):
    digest=hashlib.sha256();count=0
    for row in compare.rows(path):digest.update((core.text(row)+'\n').encode());count+=1
    return callback.get('file')==path.name and callback.get('rows')==count and callback.get('sha256')==digest.hexdigest()

def scoped_checks(folder,result):
    checks=[];valid_fingerprints=set()
    scope={'fop':'ФОП','legal':'ЮО'}[result['configuration']]
    for row in result['cycles']:
        cycle=row['cycle'];op=row['operations'][0];prefix=op['prefix']
        plans=list(compare.rows(folder/(prefix+'-plans.jsonl.gz')))
        codes={p['supplier_code'] for p in plans}
        checks.append({'cycle':cycle,'check':'selected_source_sheet_and_scale','pass':len(plans)=={'ФОП':7637,'ЮО':7747}[scope] and all(p['source_sheet']==scope for p in plans)})
        for suffix,field,callback in [('plans','preview_http','plan_callback'),('actual','apply_http','actual_callback')]:
            checks.append({'cycle':cycle,'check':suffix+'_exact_callback_file','pass':proof_matches(folder/(prefix+'-'+suffix+'.jsonl.gz'),op[field]['completion'][callback])})
        def unselected(path):return compare.bag(r for r in compare.rows(path) if r['supplier_code'] not in codes)
        checks.append({'cycle':cycle,'check':'unselected_business_rows_unchanged','pass':unselected(folder/'database-initial.jsonl.gz')==unselected(folder/f'cycle{cycle}-database.jsonl.gz')})
        valid_fingerprints.add(op['preview']['source_fingerprint'])
        receipts=[r for r in compare.rows(folder/f'cycle{cycle}-database.jsonl.gz') if r['table']=='supplier_google_receipts']
        checks.append({'cycle':cycle,'check':'receipts_bound_to_completed_source','pass':all(r['technical']['source_fingerprint'] in valid_fingerprints for r in receipts)})
    return checks

def finalize(output,stage='full'):
    checks=[];summary=[];images=set();versions=set();failures=[]
    cases=json.loads((output/'cases.json').read_text(encoding='utf8'))
    selection=json.loads((output/'selection.json').read_text(encoding='utf8')) if stage=='first20' else {}
    complete=validate_selection(cases,selection,stage)
    for row in cases:
        folder=output/row['case'];result=json.loads((folder/'result.json').read_text(encoding='utf8'))
        ready=json.loads((folder/'ready.json').read_text(encoding='utf8'))
        image=json.loads((folder/'docker-before.json').read_text(encoding='utf8'))['Image'];images.add(image)
        versions.add((ready['python'],ready['sqlite']))
        if ready['runtime_identity']['mode']!='sha256' or ready['runtime_identity']['files']!=396:raise RuntimeError('Linux runtime identity missing')
        verdict=json.loads((folder/'resource-verdict.json').read_text(encoding='utf8'))
        if verdict['verdict']!='COMPARATIVE_PASS_NOT_E6_GO':failures.append(row['case'])
        for cycle in result['cycles']:
            for op in cycle['operations']:
                prefix=op['prefix']
                with __import__('gzip').open(folder/(prefix+'-http-preview.json.gz'),'rt',encoding='utf8') as f:preview=json.load(f)
                if preview['source_fingerprint']!=op['preview']['source_fingerprint'] or preview['snapshot_id']!=op['preview']['snapshot_id'] or preview['experimental_scope']!=op['scope']:raise RuntimeError('Preview HTTP body/binding mismatch')
                del preview
                with __import__('gzip').open(folder/(prefix+'-actual-status.json.gz'),'rt',encoding='utf8') as f:actual=json.load(f)
                if compare.bag(actual['state']['last_supplier_results'])!=compare.bag(compare.rows(folder/(prefix+'-actual.jsonl.gz'))):raise RuntimeError('Actual HTTP result/proof mismatch')
                del actual
        for path in folder.glob('cycle*-*.xlsx'):
            evidence.write_rows(path.with_suffix('.cells.jsonl.gz'),evidence.workbook_rows(path))
        summary.append({'case':row['case'],**verdict})
    if len(images)!=1 or len(versions)!=1:raise RuntimeError('Non-comparable images/Python/SQLite')
    if stage=='full':
        for scenario in ('A','conflicts','actual'):
            baseline=output/('full-'+scenario+'-global')
            for config in ('fop','legal','fop-legal','legal-fop'):
                checks.extend(dict(scenario=scenario,configuration=config,**r) for r in compare.check(baseline,output/('full-'+scenario+'-'+config),cycles=5,scope={'fop':'ФОП','legal':'ЮО'}.get(config)))
    else:
        for row in cases:
            folder=output/row['case'];report=json.loads((folder/'result.json').read_text(encoding='utf8'))
            checks.extend(dict(case=row['case'],**r) for r in scoped_checks(folder,report))
    (output/'equivalence.json').write_text(json.dumps(checks,ensure_ascii=False,indent=2),encoding='utf8')
    (output/'resource-summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf8')
    result={'kind':'COMPARATIVE_EXPERIMENT_NOT_E6','stage':stage,'stage_complete':complete,'global_linux_comparison':'PERFORMED' if stage=='full' else 'NOT_RUN_NO_COMPARABLE_CURRENT_CONTROL; no percentage improvement claimed','equivalence_checks':len(checks),'functional_failures':[r for r in checks if not r['pass']],
        'resource_no_go_cases':failures,'image_ids':list(images),'python_sqlite_versions':list(versions),
        'product_scopes':['ФОП','ЮО'],'global_product_mode':False,'automatic_sequence_product_mode':False}
    (output/'FINAL.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    result['overall']='COMPARATIVE_NO_GO' if result['functional_failures'] or failures or not complete else 'COMPARATIVE_PASS_NOT_E6_GO'
    (output/'FINAL.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    return 1 if result['functional_failures'] or failures or not complete else 0

def seal(output):
    records=[]
    for path in sorted(output.rglob('*')):
        if not path.is_file() or path.name=='SHA256SUMS':continue
        h=hashlib.sha256()
        with path.open('rb') as handle:
            for block in iter(lambda:handle.read(1048576),b''):h.update(block)
        records.append(h.hexdigest()+'  '+path.relative_to(output).as_posix())
    (output/'SHA256SUMS').write_text('\n'.join(records)+'\n',encoding='utf8')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);p.add_argument('--seal-only',action='store_true');p.add_argument('--stage',choices=('full','first20'),default='full');a=p.parse_args();code=0
    try:
        if not a.seal_only:code=finalize(a.output,a.stage)
    finally:seal(a.output)
    raise SystemExit(code)
