"""One addressed follow-up run; reuse stock checkout/exec/gate/seal helpers.

Never grants acceptance. A warm FAIL remains FAIL/exit1; the owner decision and
the independent causal review are recorded separately from actual test results.
"""
from pathlib import Path
import argparse,hashlib,json,os,subprocess,sys,traceback
import ci,evidence,portable

PREVIOUS={
 'sandbox':{'sha':'893e8e13953ad2db4d3ea8c8f23428b653d82304','seal':'ed5458f66d5b0b028713834e930b5af93345e6082a5c5862488c9dc321f871c9'},
 'production':{'sha':'24ad49b89241698f6d3ad830a159ae8d219e5bf5','seal':'486daf6fd5139ea91e105f404bc51f30643a74d5554ac0920c5906e18571b506'}}

def previous_receipt(root,environment):
    expected=PREVIOUS[environment];raw=(root/'MANIFEST.json').read_bytes()
    if portable.sha(raw)!=expected['seal']or(root/'SEAL.sha256').read_text().split()[0]!=expected['seal']:raise ValueError('Previous seal differs')
    manifest=json.loads(raw)
    if str(manifest['runID'])!='49625513943'or str(manifest['runAttempt'])!='1'or manifest['testedSHA']!=expected['sha']or manifest['environment']!=environment:raise ValueError('Previous candidate/run binding differs')
    for name,value in manifest['files'].items():
        p=(root/name).resolve();p.relative_to(root.resolve());data=p.read_bytes()
        if portable.sha(data)!=value['sha256']or len(data)!=value['bytes']:raise ValueError('Previous sealed member differs: '+name)
    return {'sourceRun':49625513943,'attempt':1,'environment':environment,'testedSHA':expected['sha'],
            'manifestSHA256':expected['seal'],'membersVerified':len(manifest['files']),
            'sourceAcceptanceStatus':manifest['acceptanceStatus'],
            'reuse':'previous scoped PASS only; no inheritance of warm FAIL, NOT_RUN or overall acceptance'}

def main():
    p=argparse.ArgumentParser();p.add_argument('--environment',choices=list(PREVIOUS),required=True)
    p.add_argument('--root',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--previous',type=Path,required=True);a=p.parse_args()
    out=a.out.resolve();out.mkdir(parents=True,exist_ok=False);root=a.root.resolve()
    failures=[];commands=[]
    def stock(*args):
        return subprocess.run([sys.executable,'-B',str(portable.HERE/'ci.py'),*map(str,args)],check=False).returncode
    def execute(name):
        image=(out/'image-id.txt').read_text().strip()if name!='build'else None
        anchor={'checkout':str(root),'imageID':image}
        command=evidence.expected_command(name,a.environment,anchor,out)
        code=stock('exec','--root',root,'--out',out,'--environment',a.environment,'--name',name,'--',*command)
        commands.append({'name':name,'exitCode':code})
        if code:failures.append(name)
        return code
    try:
        if ci.git(portable.HERE,'rev-parse','HEAD')!=os.environ['GITHUB_SHA']:raise ValueError('Service checkout/head mismatch')
        portable.dump(out/'inherited-evidence.json',previous_receipt(a.previous,a.environment))
        if os.environ['PQM_TESTED_SHA']!=PREVIOUS[a.environment]['sha']:raise ValueError('Candidate SHA mismatch')
        if stock('checkout','--root',root,'--environment',a.environment,'--sha',os.environ['PQM_TESTED_SHA'],'--out',out/'identity-before'):raise ValueError('Initial checkout identity failed')
        if execute('build'):raise ValueError('Build prerequisite failed')
        image=subprocess.check_output(['docker','image','inspect','pqm-ci:tested','--format','{{.Id}}'],text=True).strip()
        (out/'image-id.txt').write_text(image+'\n')
        (out/'image-inspect.json').write_bytes(subprocess.check_output(['docker','image','inspect','pqm-ci:tested']))
        if stock('bind','--out',out,'--name','build'):raise ValueError('Build binding failed')
        if execute('runtime'):raise ValueError('Runtime identity prerequisite failed')
        if a.environment=='sandbox':
            argv=['docker','run','--rm','--network','none','--mount',f'type=bind,src={portable.HERE},dst=/control,readonly',
                  '--mount',f'type=bind,src={out},dst=/evidence','--entrypoint','python',image,'-B',
                  '/control/historical_store.py','prepare','--out','/evidence']
            with(out/'historical-prepare.log').open('wb')as log:prepare=subprocess.run(argv,stdout=log,stderr=subprocess.STDOUT)
            portable.dump(out/'historical-prepare.json',{'command':argv,'imageID':image,'exitCode':prepare.returncode,
                'scope':'create only disposable two-blob store, using same image UID; no host ownership/config changes'})
            if prepare.returncode:failures.append('historical-prepare')
            elif not execute('native'):
                if stock('gate','--environment',a.environment,'--out',out):failures.append('native-proof')
        # Independent of native outcome, dependent only on a successful image/runtime.
        execute('sql')
    except BaseException:
        failures.append('precondition-or-execution-error');(out/'completion-error.log').write_text(traceback.format_exc());traceback.print_exc()
    finally:
        if(out/'identity-before/checkout.json').exists():
            if stock('checkout','--root',root,'--environment',a.environment,'--sha',os.environ['PQM_TESTED_SHA'],'--out',out/'identity-after'):failures.append('postidentity')
        portable.dump(out/'summary.json',{'status':'FAIL'if failures else'COMPLETED_SCOPED','scope':'addressed completion only',
            'commands':commands,'errors':failures,'deploymentAllowed':False,'releaseGO':False,
            'ownerDecision':'Variant B; accepted performance limitation requires separate causal review; actual warm FAIL unchanged',
            'notExecuted':['Production Native','49+57+7+2','browser41','resources','historical lookup matrix']})
        # Raw evidence seal, not a replacement for unchanged strict acceptance consumer.
        if stock('seal','--environment',a.environment,'--out',out):failures.append('evidence-seal')
    return 1 if failures else 0

if __name__=='__main__':raise SystemExit(main())
