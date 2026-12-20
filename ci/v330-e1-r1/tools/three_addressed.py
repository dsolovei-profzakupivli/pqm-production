"""Accepted external controller with explicit addressed command delivery bindings."""
def addressed(root,phase):
    image=current_image(root)['image']
    if phase in ('preflight','restart','r1'):current(root)
    predecessors={'layout':['verify-reuse'],'image-source':['layout'],'preflight':['layout','image-source','selfcheck'],'restart':['preflight'],'r1':['preflight','restart']}.get(phase,[])
    for p in predecessors:check(json.loads((root/('evidence/host/PHASE-'+p+'.json')).read_bytes())['status']=='PASS','MANDATORY_PREDECESSOR:'+p)
    folder=root/'evidence/addressed'/phase;folder.mkdir(parents=True,exist_ok=False);os.chown(folder,10001,10001)
    name='pqm-v330-addressed-'+uuid.uuid4().hex[:16];state={'status':'FAIL','phase':phase,'image':image,'container':name};commands=[]
    def docker(args,timeout=60):
        p=subprocess.run(['docker',*args],capture_output=True,text=True,timeout=timeout)
        commands.append({'args':['docker',*args],'exitCode':p.returncode,'stdout':p.stdout,'stderr':p.stderr});save(folder/'host-commands.json',commands)
        check(p.returncode==0,'ADDRESSED_DOCKER_COMMAND');return p.stdout.strip()
    try:
        if phase in ('preflight','browser'):
            launcher=HERE/(CONFIG['brw2Reuse']['runtimeLauncher'] if phase=='preflight'else 'tools/three_browser_home.py')
            check(digest(launcher)==(CONFIG['brw2Reuse']['runtimeLauncherSHA256']if phase=='preflight'else CONFIG['threeFixes']['browserHomeSHA256'])and not launcher.is_symlink(),'HOME_EXACT_SERVICE_LAUNCHER')
            target=folder/('brw2_home_runtime.py'if phase=='preflight'else'three_browser_home.py');shutil.copyfile(launcher,target);os.chown(target,0,0);target.chmod(0o444)
            if phase=='browser':
                bridge=HERE/'tools/browser_entry.py';check(digest(bridge)==CONFIG['threeFixes']['browserEntrySHA256']and not bridge.is_symlink(),'EXACT_BROWSER_BRIDGE')
                target=folder/'browser_entry.py';shutil.copyfile(bridge,target);os.chown(target,0,0);target.chmod(0o444)
            from ci_current import run_identity
            save(folder/'HOME-CONTEXT.json',{'run':run_identity(),'ciTree':os.environ['EXPECTED_CI_TREE'],'phase':phase,'image':image,'container':name})
        args=['create','--name',name,'--network','none','--read-only','--user','10001:10001','--memory','12g','--cpus','3','--shm-size','1g',
              '--tmpfs','/tmp:rw,nosuid,nodev,size=8g','--mount','type=bind,src='+str(folder)+',dst=/evidence',
              '--mount','type=bind,src='+str((HERE/'package/closure').resolve())+',dst=/gate-inputs/closure,readonly',
              '-e','PQM_V330_CLOSURE=/gate-inputs/closure','-e','PQM_V330_JOB_HOME=/evidence/restart-state','--entrypoint','python',image,*phase_command(phase)]
        state['containerId']=docker(args);save(folder/'EXTERNAL-ADDRESSED.json',state);docker(['start',state['containerId']])
        try:state['waitExitCode']=int(docker(['wait',state['containerId']],{'preflight':1200,'r1':480,'clarity':600,'taxonomy':300,'browser':1200}.get(phase,240)))
        except subprocess.TimeoutExpired:
            save(folder/'TIMEOUT.json',{'phase':phase,'containerId':state['containerId'],'retry':False});stop_owned(root,folder,image);raise
        state.update(addressed_collect(root,phase,state))
    finally:
        primary=sys.exc_info()[1]
        if primary is not None:state['primaryError']=type(primary).__name__+': '+str(primary)
        try:
            try:stop_owned(root,folder,image)
            except BaseException as cleanup:
                save(folder/'QUIESCE-FAIL.json',{'error':type(cleanup).__name__+': '+str(cleanup),'primaryPreserved':primary is not None})
                if primary is None:raise
        finally:save(folder/'EXTERNAL-ADDRESSED.json',state)
    check(state['status']=='PASS','ADDRESSED_PHASE_FAILED:'+phase)
