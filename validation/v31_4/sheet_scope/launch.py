"""Future Linux-only host controller. No Live credentials or deployment commands."""
import argparse,gzip,hashlib,json,os,platform,shutil,subprocess,sys,threading,time,uuid
from pathlib import Path
from client import Client,run_case
from linux_metrics import Cgroup,assess,LIMIT,SAFETY
BASE='6e17870868249c786545adf92d8c05cad83890b6'
ACCEPTED_TREE='c2856a56fd9d4164c73d846c07c89c81d1e470f6'
FIRST_STAGE=[('A','fop'),('A','legal'),('conflicts','fop'),('conflicts','legal')]

def selected_cases(expected,stage):
    if stage=='full':return expected
    if stage!='first20' or expected[:4]!=FIRST_STAGE:raise RuntimeError('Unknown or inconsistent stage selection')
    return list(FIRST_STAGE)

def require_continue(status,stage):
    if status=='INCOMPLETE':raise RuntimeError('Controlled container shutdown failed')
    if stage=='first20' and status!='COMPARATIVE_PASS_NOT_E6_GO':raise RuntimeError('Stage stopped after resource NO-GO; no further cases authorized')

def command(args,**kw):return subprocess.run(args,check=True,**kw)
def inspect(container):return json.loads(subprocess.check_output(['docker','inspect',container]))[0]
def execute(root,output,sha,tree,stage='full'):
    if platform.system()!='Linux' or os.geteuid()!=0:raise RuntimeError('Linux host/root read access to cgroup and smaps required')
    if subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip()!=sha:raise RuntimeError('Candidate SHA mismatch')
    if subprocess.check_output(['git','rev-parse','HEAD^{tree}'],cwd=root,text=True).strip()!=tree:raise RuntimeError('Candidate tree mismatch')
    if stage=='full':
        if subprocess.check_output(['git','rev-parse','HEAD^'],cwd=root,text=True).strip()!=BASE:raise RuntimeError('Candidate parent mismatch')
    elif stage=='first20':
        if subprocess.check_output(['git','rev-parse','HEAD~2'],cwd=root,text=True).strip()!=BASE or subprocess.check_output(['git','rev-parse','HEAD~1^{tree}'],cwd=root,text=True).strip()!=ACCEPTED_TREE:raise RuntimeError('Accepted experiment ancestry mismatch')
    else:raise RuntimeError('Unknown experiment stage')
    if subprocess.check_output(['git','status','--porcelain'],cwd=root,text=True).strip():raise RuntimeError('Dirty candidate checkout')
    output.mkdir(parents=True,exist_ok=False)
    here=Path(__file__).parent;contract=json.loads((here/'contract.json').read_text(encoding='utf8'))
    expected=[(s,c) for s in ('A','conflicts','actual') for c in ('fop','legal')]+[(s,c) for s in ('A','conflicts','actual') for c in ('fop-legal','legal-fop')]+[(s,'global') for s in ('A','conflicts','actual')]
    if contract['cycles_per_case']!=5 or [(r['scenario'],r['configuration']) for r in contract['matrix']]!=expected:raise RuntimeError('Matrix contract mismatch')
    if contract['criteria']['memory_max']!=LIMIT:raise RuntimeError('Resource contract mismatch')
    selected=selected_cases(expected,stage)
    (output/'selection.json').write_text(json.dumps({'stage':stage,'cases':selected,'cycles_per_case':5,'full_contract_unchanged':True,'stop_on_resource_no_go':stage=='first20'},indent=2),encoding='utf8')
    image='pqm-scope-'+uuid.uuid4().hex[:12]
    with (output/'build.log').open('w') as log:
        # BuildKit may not register its cached FROM image in Engine's image store.
        command(['docker','pull','python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016'],stdout=log,stderr=subprocess.STDOUT)
        command(['docker','build','--pull=false','--label','pqm.scope.candidate='+sha,'--label','pqm.scope.tree='+tree,'-f',str(here/'Dockerfile'),'-t',image,'.'],cwd=root,stdout=log,stderr=subprocess.STDOUT)
    image_info=json.loads(subprocess.check_output(['docker','image','inspect',image]))[0]
    image=image_info['Id'] # never re-resolve a mutable tag between cases
    (output/'image.json').write_text(json.dumps(image_info,indent=2),encoding='utf8')
    base_info=json.loads(subprocess.check_output(['docker','image','inspect','python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016']))[0]
    (output/'base-image.json').write_text(json.dumps(base_info,indent=2),encoding='utf8')
    if image_info['RootFS']['Layers'][:len(base_info['RootFS']['Layers'])]!=base_info['RootFS']['Layers']:raise RuntimeError('Base image layer mismatch')
    control=output/'preflight';control.mkdir()
    def preflight(arguments,name):
        with (control/(name+'.log')).open('w') as log:
            command(['docker','run','--rm','--network','none','--memory',str(LIMIT),'--memory-swap',str(LIMIT),
                '--mount',f'type=bind,src={control},dst=/evidence','--env','PQM_SCOPE_OUTPUT=/evidence/'+name,
                image,'python','-B',*arguments],stdout=log,stderr=subprocess.STDOUT)
    preflight(['-m','unittest','discover','-s','validation/v31_4/sheet_scope','-p','test_scope.py'],'business-tests')
    preflight(['validation/v31_4/sheet_scope/test_preparation.py'],'preparation-tests')
    preflight(['validation/v31_4/sheet_scope/parity_check.py'],'transport-parity')
    with (output/'pip-freeze.txt').open('w') as log:command(['docker','run','--rm','--network','none',image,'python','-m','pip','freeze'],stdout=log)
    (output/'host.json').write_text(json.dumps({'platform':platform.platform(),'host_python':sys.version,'cpu_count':os.cpu_count(),'candidate_sha':sha,'candidate_tree':tree,'controller_pid':os.getpid(),'clock':'CLOCK_MONOTONIC','wall_anchor_ns':time.time_ns(),'monotonic_anchor_ns':time.monotonic_ns(),'base_image_digest':'sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016'},indent=2),encoding='utf8')
    results=[]
    # Standalone operations are priorities; mixed orders simulate manual actions only.
    for scenario,config in selected:
        label='full-'+scenario+'-'+config;out=output/label;out.mkdir();work=out/'work';work.mkdir();container=None;sampler=None
        stop=threading.Event();sample_error=[];samples=[];safety=[];status='INCOMPLETE';group=None
        try:
            container=subprocess.check_output(['docker','run','-d','--memory',str(LIMIT),'--memory-swap',str(LIMIT),
                '--publish','127.0.0.1::8080','--mount',f'type=bind,src={out},dst=/evidence',
                '--mount',f'type=bind,src={work},dst=/work',
                '--env','PQM_SCOPE_OUTPUT=/evidence','--env','PQM_SCOPE_WORK=/work',image,
                'python','-u','-B','validation/v31_4/sheet_scope/service.py','--configuration',config,'--scenario',scenario],text=True).strip()
            info=inspect(container)
            if info['Image']!=image_info['Id']:raise RuntimeError('Image changed between cases')
            (out/'docker-before.json').write_text(json.dumps(info,indent=2),encoding='utf8')
            group=Cgroup(info['State']['Pid'])
            if container not in str(group.path):raise RuntimeError('External cgroup is not bound to this container')
            if os.stat(f"/proc/{info['State']['Pid']}/ns/time").st_ino!=os.stat('/proc/self/ns/time').st_ino:raise RuntimeError('Host/server clocks are not in the same time namespace')
            def sample():
                value=group.sample();disk=dict(work_bytes=0,sqlite_bytes=0,fixture_input_bytes=0)
                for path in work.rglob('*'):
                    try:
                        if not path.is_file():continue
                        size=path.stat().st_size;disk['work_bytes']+=size
                        if '.sqlite' in path.name or path.suffix=='.db':disk['sqlite_bytes']+=size
                        if path.parent.name=='fixture':disk['fixture_input_bytes']+=size
                    except FileNotFoundError:continue # ordinary WAL removal between stat calls
                value['disk']=disk;return value
            def watch():
                started=time.monotonic()
                try:
                    with (out/'external-samples.jsonl').open('w') as log:
                        while not stop.is_set():
                            record=sample();samples.append(record);log.write(json.dumps(record)+'\n');log.flush()
                            if record['peak']>=SAFETY or record['swap'] or record['events']['oom'] or record['events']['oom_kill'] or time.monotonic()-started>1200:
                                safety.append(record);subprocess.run(['docker','stop','--time','30',container],check=False);return
                            stop.wait(.25)
                except Exception as error:
                    sample_error.append(repr(error));subprocess.run(['docker','stop','--time','30',container],check=False)
            sampler=threading.Thread(target=watch,daemon=True);sampler.start()
            ports=info['NetworkSettings']['Ports']['8080/tcp']
            if len(ports)!=1 or ports[0]['HostIp']!='127.0.0.1':raise RuntimeError('Unexpected Docker port mapping')
            client=Client('http://127.0.0.1:'+ports[0]['HostPort'],out)
            deadline=time.monotonic()+240
            while True:
                try:client.request('/api/__scope/ready');break
                except (ConnectionError,OSError):
                    if time.monotonic()>=deadline or sample_error or safety:raise RuntimeError('Readiness failed')
                    stop.wait(.5)
            run_case(client,config,scenario,sample)
            stop.set();sampler.join(5)
            if sampler.is_alive() or sample_error or safety:raise RuntimeError('Sampler/safety failure')
            final=sample();(out/'external-final.json').write_text(json.dumps(final,indent=2),encoding='utf8')
            report=json.loads((out/'result.json').read_text(encoding='utf8'));verdict=assess(report,samples,final,inspect(container))
            (out/'resource-verdict.json').write_text(json.dumps(verdict,indent=2),encoding='utf8');status=verdict['verdict']
        except BaseException as error:
            (out/'incomplete.json').write_text(json.dumps({'error':repr(error),'sampler_errors':sample_error,'safety':safety},indent=2),encoding='utf8')
            raise
        finally:
            stop.set()
            if sampler:sampler.join(5)
            if container:
                if not (out/'external-final.json').exists():
                    try:(out/'external-final.json').write_text(json.dumps(group.sample(),indent=2),encoding='utf8')
                    except Exception as error:(out/'external-final-unavailable.json').write_text(json.dumps({'error':repr(error)}),encoding='utf8')
                subprocess.run(['docker','stop','--time','30',container],check=False,stdout=subprocess.DEVNULL)
                after=inspect(container);(out/'docker-after.json').write_text(json.dumps(after,indent=2),encoding='utf8')
                with (out/'container.log').open('wb') as log:subprocess.run(['docker','logs',container],stdout=log,stderr=subprocess.STDOUT,check=False)
                # No broad Docker cleanup; remove only this explicitly created ID.
                subprocess.run(['docker','rm',container],check=True,stdout=subprocess.DEVNULL)
                if after['State']['OOMKilled'] or after['State']['ExitCode']!=0:status='INCOMPLETE'
                if work.resolve()!=out.resolve()/'work' or work.is_symlink():raise RuntimeError('Unsafe synthetic scratch cleanup path')
                remaining=sum(p.stat().st_size for p in work.rglob('*') if p.is_file())
                shutil.rmtree(work)
                (out/'synthetic-scratch-cleanup.json').write_text(json.dumps({'owned_case':label,'removed_bytes':remaining,'business_proofs_preserved':True}),encoding='utf8')
            results.append({'case':label,'status':status})
            (output/'cases.json').write_text(json.dumps(results,indent=2),encoding='utf8')
        require_continue(status,stage)
    return results

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--sha',required=True);p.add_argument('--tree',required=True);p.add_argument('--stage',choices=('full','first20'),default='full');a=p.parse_args()
    execute(a.root.resolve(),a.output.resolve(),a.sha,a.tree,a.stage)
