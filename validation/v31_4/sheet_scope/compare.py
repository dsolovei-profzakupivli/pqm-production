"""Offline exact business/plan/cell comparisons; never drives synchronization."""
import collections,gzip,json
from pathlib import Path
import core as c

def rows(path):
    with gzip.open(path,'rt',encoding='utf8') as f:
        yield from map(json.loads,f)

def bag(values):return collections.Counter(c.digest(v) for v in values)

def check(global_dir, scoped_dir, cycles=2, scope=None):
    global_dir=Path(global_dir);scoped_dir=Path(scoped_dir);checks=[]
    for folder in (global_dir,scoped_dir):
        report=json.loads((folder/'result.json').read_text(encoding='utf8'))
        expected={}
        for cycle_row in report['cycles']:
            for op in cycle_row['operations']:
                expected[op['scope']]=op['preview']['source_fingerprint']
            valid=set(expected.values())
            receipts=[r for r in rows(folder/f"cycle{cycle_row['cycle']}-database.jsonl.gz") if r['table']=='supplier_google_receipts']
            checks.append({'case':folder.name,'cycle':cycle_row['cycle'],'check':'receipt_fingerprints_bound_to_actual_source','pass':all(r['technical']['source_fingerprint'] in valid for r in receipts)})
    for cycle in range(1,cycles+1):
        prefix=f'cycle{cycle}-'
        plan_file=global_dir/(prefix+'all-plans.jsonl.gz')
        codes={r['supplier_code'] for r in rows(plan_file) if scope is None or r['source_sheet']==scope}
        baseline=(r for r in rows(plan_file) if scope is None or r['source_sheet']==scope)
        selected=(r for p in scoped_dir.glob(prefix+'*-plans.jsonl.gz') for r in rows(p))
        checks.append({'cycle':cycle,'check':'exact_plans','pass':bag(baseline)==bag(selected)})
        # IDs allocated in a different commit order are technical; all business
        # columns remain exact. Foreign-key integrity is independently checked.
        def business(path):
            return bag({k:v for k,v in r.items() if k!='technical'} for r in rows(path) if scope is None or r['supplier_code'] in codes)
        checks.append({'cycle':cycle,'check':'exact_business_database','pass':business(global_dir/f'cycle{cycle}-database.jsonl.gz')==business(scoped_dir/f'cycle{cycle}-database.jsonl.gz')})
        if scope is not None:
            def unselected(path):return bag(r for r in rows(path) if r['supplier_code'] not in codes)
            checks.append({'cycle':cycle,'check':'unselected_rows_unchanged','pass':unselected(scoped_dir/'database-initial.jsonl.gz')==unselected(scoped_dir/f'cycle{cycle}-database.jsonl.gz')})
        for mode in ('conflicts','actual'):
            p=global_dir/(prefix+'all-'+mode+'.cells.jsonl.gz')
            peers=list(scoped_dir.glob(prefix+'*-'+mode+'.cells.jsonl.gz'))
            if not p.exists() and not peers:continue
            def cells(paths):
                return bag(r for file in paths for r in rows(file) if not r['header'] and (scope is None or str(r['cells'][0][0]) in codes))
            checks.append({'cycle':cycle,'check':mode+'_exact_cells_styles','pass':p.exists() and cells([p])==cells(peers)})
            if p.exists():
                headers=bag(r for r in rows(p) if r['header'])
                checks.append({'cycle':cycle,'check':mode+'_headers','pass':all(bag(r for r in rows(peer) if r['header'])==headers for peer in peers)})
    return checks

if __name__=='__main__':
    import sys
    result=check(*sys.argv[1:3]);print(json.dumps(result,ensure_ascii=False,indent=2));raise SystemExit(not all(r['pass'] for r in result))
