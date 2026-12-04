"""Offline functional comparison and sealed artifacts; outside measured cgroups."""
import argparse,csv,hashlib,json,sys
from pathlib import Path
import compare,evidence,core

def finalize(output):
    checks=[];summary=[];images=set();versions=set();failures=[]
    cases=json.loads((output/'cases.json').read_text(encoding='utf8'))
    if len(cases)!=15:raise RuntimeError('Incomplete comparative matrix')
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
    for scenario in ('A','conflicts','actual'):
        baseline=output/('full-'+scenario+'-global')
        for config in ('fop','legal','fop-legal','legal-fop'):
            checks.extend(dict(scenario=scenario,configuration=config,**r) for r in compare.check(baseline,output/('full-'+scenario+'-'+config),cycles=5,scope={'fop':'ФОП','legal':'ЮО'}.get(config)))
    (output/'equivalence.json').write_text(json.dumps(checks,ensure_ascii=False,indent=2),encoding='utf8')
    (output/'resource-summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf8')
    result={'kind':'COMPARATIVE_EXPERIMENT_NOT_E6','equivalence_checks':len(checks),'functional_failures':[r for r in checks if not r['pass']],
        'resource_no_go_cases':failures,'image_ids':list(images),'python_sqlite_versions':list(versions),
        'product_scopes':['ФОП','ЮО'],'global_product_mode':False,'automatic_sequence_product_mode':False}
    (output/'FINAL.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    result['overall']='COMPARATIVE_NO_GO' if result['functional_failures'] or failures else 'COMPARATIVE_PASS_NOT_E6_GO'
    (output/'FINAL.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    return 1 if result['functional_failures'] or failures else 0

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
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);p.add_argument('--seal-only',action='store_true');a=p.parse_args();code=0
    try:
        if not a.seal_only:code=finalize(a.output)
    finally:seal(a.output)
    raise SystemExit(code)
