"""Accepted stage-aware collector; additional required build phase binding only."""
def collect(root):
    errors=[];rows=[];phases={}
    for name in ('prepare','verify-reuse','build-derived','layout','image-source','selfcheck','gate','supplement','postidentity'):
        path=root/('evidence/host/PHASE-'+name+'.json')
        try:phases[name]=json.loads(path.read_bytes())if path.is_file()else{'status':'NOT_RUN'}
        except Exception as e:errors.append('phase receipt '+name+': '+repr(e));phases[name]={'status':'UNREADABLE'}
    image=None
    if phases['build-derived'].get('status')=='PASS':
        try:
            image=current_image(root)['image']
        except Exception as e:errors.append('verified image receipt: '+repr(e));image=None
    if image:
        for area in ('containers','addressed'):
            for folder in sorted((root/'evidence'/area).glob('*')):
                if not folder.is_dir():continue
                try:
                    ledger=folder/'host-commands.json'
                    if not ledger.is_file():continue
                    made=[x for x in json.loads(ledger.read_bytes())if x.get('args',[])[:2]==['docker','create']and x.get('exitCode')==0]
                    check(len(made)<=1,'ONE_OWNED_CREATE_FOR_COLLECTION')
                    if not made:continue
                    target=made[0]['stdout'].strip();stop_owned(root,folder,image)
                    before=json.loads(call(['docker','inspect',target],root,'collect-'+area+'-'+folder.name+'-before'))[0]
                    check(before['Id']==target and before['Config']['Image']==image and before['State']['Running']is False,'OWNED_STOPPED_CONTAINER_COLLECTION')
                    # Raw retrieval only: no semantic_proof, source verifier or driver assess.
                    proc=subprocess.run(['docker','logs','--timestamps',target],capture_output=True,text=True,timeout=60)
                    raw=proc.stdout+proc.stderr;log=folder/'collection-only.log';log.write_text(raw,encoding='utf-8')
                    check(proc.returncode==0,'COLLECTION_LOGS_FAILED')
                    after=json.loads(call(['docker','inspect',target],root,'collect-'+area+'-'+folder.name+'-after'))[0]
                    check(after['Id']==target and after['Config']['Image']==image and before['Name']==after['Name'] and before['Created']==after['Created'] and before['State']==after['State'],'COLLECTION_RUN_IDENTITY_STABLE')
                    row={'area':area,'folder':folder.name,'containerId':target,'image':image,'status':'PASS','log':log.name,'bytes':log.stat().st_size,'sha256':digest(log),'assertionsExecuted':0};save(folder/'COLLECTION-ONLY.json',row);rows.append(row)
                except BaseException as e:errors.append(area+'/'+folder.name+': '+repr(e))
    save(root/'evidence/host/EXTERNAL-COLLECTION.json',{'status':'FAIL'if errors else'PASS','primaryPhases':phases,'errors':errors,'availableRuntime':rows,'imageReady':image is not None,'runtimeCollection':'performed for owned created containers'if image else'NOT_RUN; image verification not PASS','assertionsExecuted':0,'primaryStatusesNeverRewritten':True,'overallAcceptance':'NOT decided by collector; mandatory phase receipts required'})
    check(not errors,'EXTERNAL_COLLECTION_INCOMPLETE')
