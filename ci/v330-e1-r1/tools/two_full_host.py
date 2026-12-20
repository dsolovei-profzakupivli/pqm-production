"""One consolidated derived build and the accepted complete technical Gate57."""
from pathlib import Path
import argparse,json,time,types
import ci_full as F
import resource50000_image as I
from ci_integrity import check,digest
from ci_current import context,load,run_identity
H=I.H;S=I.S;PHASES=F.PHASES


def view(root):return vars(I.isolated_view(root)).copy()


def adapter_proofs(root,record=False):
    folder=root/'evidence/containers/full-gate/gate';items=load(folder/'full-current/clarity-source-receipts.json')
    check({r['sourceClass']for r in items}=={'canonical','verified-csv6a5'},'BOTH_ACTUAL_CLARITY_SOURCE_CLASSES')
    for r in items:
        check(r['status']=='PASS','ACTUAL_CLARITY_SOURCE_GUARDS')
        if r['sourceClass']=='verified-csv6a5':check(r['origin']['commit']=='6a5cd4536ef7d2ef9e724ed3cb85140ea270e7c2'and r['origin']['tree']=='9d02a8d21a72d15f727b40d0ca5bf5da86e3541d','EXACT_CSV_SOURCE_ORIGIN')
    jobs=load(folder/'GATE-RESULT.json')['jobs'];resources=[j for j in jobs if j['kind']=='resource'];check(len(resources)==9,'ALL_NINE_RESOURCE_LEDGERS')
    rows=[]
    for j in resources:
        p=folder/Path(j['result']).name;data=load(p);d=data['phaseWriter'];ledger=p.with_suffix('.writer.jsonl')
        check(data['status']=='PASS'and d['status']=='PASS'and d['readiness']is True and not d['windowIncludesCollectorWait'],'REAL_RESOURCE_OBSERVER_COMPLETE')
        check(d['ledger']==ledger.name and digest(ledger)==d['ledgerSHA256'],'DURABLE_ACTUAL_LEDGER_BYTES')
        events=[json.loads(l)for l in ledger.read_text().splitlines()];check([x['seq']for x in events]==list(range(1,len(events)+1)),'ACTUAL_LEDGER_SEQUENCE')
        by={x['seq']:x for x in events};window=d['applyWindow'];lo,hi=window['start_ns'],window['end_ns'];start,end=window['startSeq'],window['endSeq']
        check(all(type(v)is int for v in(lo,hi,start,end))and lo<=hi and start<end,'EXACT_APPLY_WINDOW')
        check(by[start]['event']=='dispatch'and by[end]['event']=='window-end'and by[start]['monotonic_ns']==lo and by[end]['monotonic_ns']==hi,'ACTUAL_HTTP_WINDOW_EVENTS')
        ready=[r for r in events if r['event']=='READY'];check(len(ready)==1 and ready[0]['seq']<start and ready[0]['monotonic_ns']<=lo,'PRECONNECTED_READY_BEFORE_APPLY')
        samples=[]
        for r in d['attempts']:
            if r['phase']!='apply'or r['status']!='COMMIT':continue
            valid=lo<=r['start_ns']<=r['execute_ns']<=r['end_ns']<=hi and start<r['startSeq']<r['endSeq']<end
            check((r['attribution']=='inside')is valid,'EXACT_REAL_COMMIT_WINDOW_ATTRIBUTION')
            if valid:
                a,b=by[r['startSeq']],by[r['endSeq']]
                check(a['event']=='attempt-start'and b['event']=='commit'and a['attempt']==b['attempt']==r['attempt']and a['token']==b['token']==window['token'],'ACTUAL_SQL_ATTEMPT_COMMIT_EVENTS')
                check(any(e['event']=='execute'and e['attempt']==r['attempt']and a['seq']<e['seq']<b['seq']for e in events),'ACTUAL_SQL_EXECUTE_EVENT')
                samples.append(r['attempt'])
        count=data['phases']['apply']['independentWrites']['count']
        check(type(count)is int and count==d['applySamples']==len(samples)and count>0 and data['phases']['apply']['independentWriteErrors']==[],'NO_SYNTHETIC_OR_OUTSIDE_APPLY_COUNTS')
        rows.append({'job':j['name'],'actualApplySamples':count,'attempts':samples,'ledgerSHA256':d['ledgerSHA256'],'window':window})
    proof={'status':'PASS','run':run_identity(),'image':I.current_image(root)['image'],'source':I.CFG['source'],'clarityClasses':['canonical','verified-csv6a5'],'resources':rows,'productTimeoutsChanged':False}
    file=root/'evidence/host/TWO-ADAPTER-EVIDENCE.json'
    if record:H.save(file,proof)
    else:check(load(file)==proof,'CURRENT_ADAPTER_EXECUTION_RECEIPT')
    return proof


def collect(root):
    from two_collect import collect as accepted
    env=dict(vars(H),current_image=I.current_image)
    types.FunctionType(accepted.__code__,env,'collect',accepted.__defaults__)(root)


def main():
    p=argparse.ArgumentParser();p.add_argument('phase',choices=[*PHASES,'export','final']);p.add_argument('--root',required=True);a=p.parse_args();root=Path(a.root).resolve();context(root,a.phase)
    if a.phase=='export':H.export(root);return
    if a.phase=='final':adapter_proofs(root);print(json.dumps(F.final(root,view(root))));return
    record={'phase':a.phase,'status':'FAIL','startedAt':time.time()}
    try:
        if a.phase=='prepare':S.contract();I.contract();H.prepare(root);S.overlay(root)
        elif a.phase=='verify-reuse':S.verify_reuse(root)
        elif a.phase=='build-derived':
            I.build(root);H.save(root/'evidence/host/IMAGES.json',{'gate':I.current_image(root)['image']})
        elif a.phase in('layout','image-source'):
            H.require_phases(root,['build-derived']);I.isolated_view(root).addressed(root,a.phase)
        elif a.phase=='selfcheck':I.isolated_view(root).probe(root,'selfcheck')
        elif a.phase in('gate','supplement','postidentity'):
            F.execute(root,a.phase,view(root))
            if a.phase=='gate':adapter_proofs(root,record=True)
        elif a.phase=='collect':collect(root)
        record['status']='PASS'
    except BaseException as e:record['error']=H.redacted(type(e).__name__+': '+str(e));raise
    finally:record['finishedAt']=time.time();H.save(root/('evidence/host/PHASE-'+a.phase+'.json'),record)


if __name__=='__main__':main()
