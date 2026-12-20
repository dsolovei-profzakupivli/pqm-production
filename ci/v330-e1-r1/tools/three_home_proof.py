from pathlib import Path,PurePosixPath
import datetime,json,os
from ci_integrity import check,digest
from ci_current import load,context
def home_proof(folder,h):
    from three_browser_home import roles,EXPECTED
    root=folder.parents[2];cfg=h['CONFIG'];run=context(root,'current')['run'];s=cfg['brw2Reuse'];d=load(folder/'HOME-RUNTIME.json');primary=load(folder/'EXTERNAL-ADDRESSED.json')
    expected={'run':run,'ciTree':os.environ['EXPECTED_CI_TREE'],'phase':'browser','image':s['image'],'container':primary['container']}
    check(d['context']==load(folder/'HOME-CONTEXT.json')==expected,'HOME_CURRENT_RUN_PHASE_CONTAINER_BINDING')
    check(d['status']=='PASS'and type(d['childExitCode'])is int and d['childExitCode']==0 and d['cleanupErrors']==[]and d['runtimeRemoved']is True,'HOME_CURRENT_RUNTIME_CLEANUP')
    check(d['uid']==d['gid']==10001 and d['cwd']=='/app'and d['command']==EXPECTED and d['changedKeys']==['HOME'],'HOME_ONLY_RUNTIME_CONTRACT')
    check(d['scriptSHA256']==s['runtimeLauncherSHA256']==digest(h['HERE']/s['runtimeLauncher'])==digest(folder/'three_browser_home.py'),'HOME_EXACT_DELIVERED_LAUNCHER')
    st=d['scriptStat'];check(st['uid']==st['gid']==0 and st['mode']=='0o444'and st['writable']is False and not st['symlink'],'HOME_LAUNCHER_READONLY_OWNER')
    r=d['root'];home=d['home'];p=PurePosixPath(r['path']);check(p.parent==PurePosixPath('/tmp')and p.name.startswith('pqm-v330-home-')and home['path']==str(p/'home'),'HOME_FRESH_TMPFS_PATH')
    for v in(r,home):check(v['uid']==v['gid']==10001 and v['mode']=='0o700'and v['directory']and not v['symlink']and v['writable']and not v['readonlyFilesystem'],'HOME_OWNED0700')
    mount=d['tmpMount'];check(mount[4]=='/tmp'and mount[mount.index('-')+1]=='tmpfs'and {'rw','nosuid','nodev'}<=set(mount[5].split(','))and str(home['device'])==str(r['device']),'HOME_EXISTING_TMPFS_MOUNT')
    check(d['environment']['HOME']==d['expanduser']==home['path']and d['defaultHomeBefore']['path']=='/home/pqm-gate'and d['defaultHomeBefore']['readonlyFilesystem']and d['defaultHomeModified']is False,'HOME_EFFECTIVE_AND_DEFAULT_UNCHANGED')
    paths=[str(p),str(p/'home'),str(p/'home/.config'),str(p/'home/.cache'),str(p/'home/.local/share')]
    writes=d['writeProofs']+[d['crashpadWrite']];check([x['before']['path']for x in writes]==paths+[str(p/'home/.config/chromium/Crash Reports')],'HOME_EXACT_WRITE_PATHS')
    for w in writes:
        check(w['status']=='PASS'and w['operations']==['exclusive-create','write','fsync','rename','unlink']and w['before']==w['after'],'HOME_ACTUAL_WRITE_PROOF')
        st=w['before'];check(st['uid']==st['gid']==10001 and st['mode']=='0o700'and st['device']==home['device']and not st['readonlyFilesystem']and not st['symlink'],'HOME_WRITE_UID_MODE_MOUNT')
    info=load(folder/'inspect-always-after-logs.json')[0]
    stamp=lambda v:datetime.datetime.fromisoformat(v.replace('Z','+00:00')).timestamp()
    start,end=stamp(info['State']['StartedAt']),stamp(info['State']['FinishedAt'])
    check(start<=d['startedAt']<=d['finishedAt']<=end,'HOME_CURRENT_CONTAINER_TIME_BINDING')
    observations=[json.loads(l)for l in(folder/'HOME-PROCESSES.jsonl').read_text().splitlines()]
    check(all(type(r.get('observedAt'))in(int,float)and start<=r['observedAt']<=end for r in observations),'HOME_CURRENT_CONTAINER_TIME_BINDING')
    observed=roles([r['process']for r in observations],home['path'],wrapper_pid=d['wrapperPID'],environment=d['environment'])
    check(observed==d['effectiveInheritance']and all(observed.values()),'HOME_ACTUAL_CONTROLLER_DRIVER_CHROMIUM')
    return {'status':'PASS','home':home['path'],'effectiveInheritance':observed,'currentRun':run}
