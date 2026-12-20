"""Exact BRW1-v1 derivation proofs. No subprocesses, network or runtime overrides."""
from pathlib import Path,PurePosixPath
import base64,copy,gzip,hashlib,io,json,re,tarfile,urllib.parse,zipfile
from ci_integrity import check,digest

def sh(raw):return 'sha256:'+hashlib.sha256(raw).hexdigest()

def contract(here,config):
    p=config['brw1'];raw=(here/p['contract']).read_bytes()
    check(hashlib.sha256(raw).hexdigest()==p['contractSHA256'],'BRW1_CONTRACT_SHA')
    c=json.loads(raw);recipe=(here/p['recipe']).read_bytes()
    check(c['schema']=='pqm-brw1-source-delta-packaging-provenance-v1'and c['version']=='BRW1-v1','BRW1_KIND')
    check(hashlib.sha256(recipe).hexdigest()==c['recipe']['sha256']==p['recipeSHA256']=='07cf3ef08591737d732025b679c8f91bd8b73bd3b6ce2aa3d4a32135100872e5','BRW1_EXACT_ACCEPTED_RECIPE')
    check(c['base']['image']==config['derivedReuse']['image']and len(c['base']['requiredLayerPrefix'])==len(c['base']['requiredDiffIDPrefix'])==38,'BRW1_EXACT_BASE38')
    s=c['source'];active=config['composite']
    check(s['productAS']=='2a81abdde120149860c1809b115428922a703fe9'and s['productTree']==config['productTree']and s['validationTree']==active['validationTree']and s['effectiveTree']==active['effectiveTree']and s['manifestSHA256']==active['manifestSHA256'],'BRW1_SOURCE_BINDING')
    check(s['modifiedFromBase']==['validation/v330_lnx_preflight_v4.py']and s['productFiles']==1452 and s['validationFiles']==19 and s['effectiveFiles']==1471,'BRW1_ONLY_ONE_SOURCE_DELTA')
    check(set(c['context'])=={'Dockerfile','adapter.py','VALIDATION-MANIFEST.json'}and c['context']['Dockerfile']==p['recipeSHA256'],'BRW1_THREE_INPUTS')
    check(c['recipe']['ARG']is False and c['recipe']['RUN']is False and c['recipe']['dependencyBuild']is False,'BRW1_NO_ARG_RUN')
    check([r['path']for r in c['filesystem']['regularChanges']]==['app/validation/v330_lnx_preflight_v4.py','gate-provenance/VALIDATION-MANIFEST.json'],'BRW1_ONLY_TWO_REPLACEMENTS')
    accepted=(here/p['acceptanceContract']).read_bytes();check(hashlib.sha256(accepted).hexdigest()==p['acceptanceContractSHA256'],'BRW1_ACCEPTANCE_CONTRACT_SHA')
    a=json.loads(accepted);check(a['validationManifestSHA256']==s['manifestSHA256']and a['effectiveTree']==s['effectiveTree']and a['validationTree']==s['validationTree']and a['sameRunRequired']is True and a['copyingPriorPASSReceiptsAsNewOutcomes']is False,'BRW1_ACCEPTED_VALIDATION_IDENTITY')
    return c

def request_args(request):
    check(isinstance(request,dict),'BRW1_REQUEST_REQUIRED')
    check(request.get('frontend')=='dockerfile.v0'and request.get('locals')==[{'name':'context'},{'name':'dockerfile'}],'BRW1_FRONTEND_LOCALS')
    check(set(request)<= {'compatibilityVersion','frontend','locals','args','secrets','ssh'},'BRW1_UNAPPROVED_REQUEST_FIELDS')
    for k in ('secrets','ssh'):
        if k in request:check(request[k]==[],'BRW1_NO_SECRET_SSH')
    args=request['args']if'args'in request else{}
    check(isinstance(args,dict)and all(isinstance(k,str)and isinstance(v,str)for k,v in args.items())and not args,'BRW1_OPTIONAL_ARGS_EXACT_EMPTY')
    return args

def graph_proof(slsa,c,recipe,origin):
    d=slsa['buildDefinition'];check(d['buildType']=='https://github.com/moby/buildkit/blob/master/docs/attestations/slsa-definitions.md','BRW1_SLSA_V1_BUILD_TYPE')
    e=d['externalParameters'];check(e['configSource']['path']=='Dockerfile','BRW1_CONTEXT_DOCKERFILE')
    request_args(e['request'])
    meta=slsa['runDetails']['metadata'];check(meta['buildkit_completeness']['request']is True,'BRW1_COMPLETE_REQUEST')
    infos=meta['buildkit_metadata']['source']['infos'];check(len(infos)==1 and infos[0]['filename']=='Dockerfile'and base64.b64decode(infos[0]['data'],validate=True)==recipe,'BRW1_EMBEDDED_EXACT_RECIPE')
    bc=d['internalParameters']['buildConfig'];g=bc['llbDefinition'];mapping=bc['digestMapping']
    check(isinstance(g,list)and bool(g)and isinstance(mapping,dict)and bool(mapping),'BRW1_MAX_GRAPH_MAPPING_REQUIRED')
    deps=d['resolvedDependencies'];check(isinstance(deps,list)and len(deps)==1,'BRW1_RESOLVED_BASE_REQUIRED')
    dep=deps[0];uri=urllib.parse.unquote(dep['uri']);name=uri.partition('?')[0].removeprefix('pkg:docker/').split('@')[0]
    allowed={c['base']['image'].split('@')[1],c['base']['runtimeManifestDigest']}
    check(uri.startswith('pkg:docker/')and name==c['base']['image'].split('@')[0]and 'sha256:'+dep['digest']['sha256']in allowed,'BRW1_RESOLVED_IMMUTABLE_BASE')
    query=urllib.parse.parse_qs(dep['uri'].partition('?')[2]);check(query.get('platform')==['linux/amd64'],'BRW1_BASE_PLATFORM')
    if'digest'in query:check(query['digest']==['sha256:'+dep['digest']['sha256']],'BRW1_DEPENDENCY_DIGEST_QUERY')
    seen=set();base=None;context=None;previous=None;copies=[]
    wanted=[('/adapter.py','/app/validation/v330_lnx_preflight_v4.py'),('/VALIDATION-MANIFEST.json','/gate-provenance/VALIDATION-MANIFEST.json')]
    for row in g:
        key=row['id'];check(key not in seen and isinstance(key,str),'BRW1_UNIQUE_GRAPH_IDS');seen.add(key)
        check(set(row)<= {'id','inputs','op'},'BRW1_GRAPH_NODE_FIELDS')
        op=row['op'];check(set(op)<= {'Op','constraints','platform'},'BRW1_OP_FIELDS')
        if'platform'in op:check(op['platform']=={'Architecture':'amd64','OS':'linux'},'BRW1_GRAPH_PLATFORM')
        check(not op.get('constraints'),'BRW1_NO_PRIVILEGED_CONSTRAINTS')
        body=op['Op'];check(isinstance(body,dict)and len(body)<=1,'BRW1_SINGLE_OPERATION')
        if'source'in body:
            check(not row.get('inputs'),'BRW1_SOURCE_HAS_NO_INPUTS');s=body['source'];ident=s['identifier']
            if ident.startswith('docker-image://'):
                check(base is None and ident.removeprefix('docker-image://')in {c['base']['image'],c['base']['image'].split('@')[0]+'@'+c['base']['runtimeManifestDigest']},'BRW1_LLB_BASE')
                check(set(s)=={'identifier'},'BRW1_IMAGE_SOURCE_OPTIONS');base=previous=key
            else:
                check(ident=='local://context'and context is None,'BRW1_SINGLE_CONTEXT_SOURCE');context=key
                check(set(s)<= {'identifier','attrs'},'BRW1_CONTEXT_SOURCE_OPTIONS');attrs=s.get('attrs',{})
                check(set(attrs)<= {'local.followpaths','local.sharedkeyhint','local.excludepatterns'},'BRW1_CONTEXT_ATTRS')
                if'local.followpaths'in attrs:check(set(json.loads(attrs['local.followpaths']))=={'adapter.py','VALIDATION-MANIFEST.json'},'BRW1_CONTEXT_SELECTION')
                if'local.sharedkeyhint'in attrs:check(attrs['local.sharedkeyhint']=='context','BRW1_CONTEXT_HINT')
                if'local.excludepatterns'in attrs:check(json.loads(attrs['local.excludepatterns'])==[],'BRW1_NO_CONTEXT_EXCLUSIONS')
        elif'file'in body:
            check(base is not None and context is not None and len(copies)<2,'BRW1_ONLY_TWO_FILE_OPS')
            check(row.get('inputs')==[previous+':0',context+':0'],'BRW1_COPY_INPUT_EDGE')
            check(set(body['file'])=={'actions'}and len(body['file']['actions'])==1,'BRW1_SINGLE_COPY_ACTION')
            a=body['file']['actions'][0];check(set(a)=={'Action','input','output','secondaryInput'}and a['input']==0 and a['output']==0 and a['secondaryInput']==1,'BRW1_COPY_ACTION_INPUTS')
            check(set(a['Action'])=={'copy'},'BRW1_COPY_ONLY_NO_MKDIR_RUN');cp=a['Action']['copy']
            check(set(cp)<= {'src','dest','owner','mode','timestamp','allowWildcard','allowEmptyWildcard','createDestPath','dirCopyContents','followSymlink'},'BRW1_COPY_OPTIONS')
            check((cp['src'],cp['dest'])==wanted[len(copies)]and cp['mode']==0o444 and cp['timestamp']==-1,'BRW1_EXACT_COPY_MODE_PATH')
            owner=cp['owner'];check(set(owner)=={'user','group'},'BRW1_OWNER_PAIR')
            for value in owner.values():check(set(value)=={'User'}and value['User']in ({},{'byId':0}),'BRW1_ROOT_OWNER')
            for k in ('allowWildcard','allowEmptyWildcard','createDestPath','dirCopyContents','followSymlink'):check(cp.get(k)is True,'BRW1_STANDARD_COPY_SEMANTICS:'+k)
            copies.append(key);previous=key
        else:
            check(body=={} and row is g[-1]and row.get('inputs')==[previous+':0'],'BRW1_TERMINAL_ONLY')
    check(base and context and len(copies)==2,'BRW1_COMPLETE_TWO_COPY_GRAPH')
    check(all(re.fullmatch('sha256:[0-9a-f]{64}',k)and v in seen for k,v in mapping.items())and set(copies)<=set(mapping.values()),'BRW1_GRAPH_DIGEST_BINDINGS')
    layers=meta['buildkit_metadata']['layers'];check(isinstance(layers,dict)and all(k+':0'in layers for k in copies),'BRW1_COPY_LAYER_MAPPING')
    expected_run={'github_run_id':origin['runId'],'github_run_attempt':origin['attempt'],'github_workflow_sha':origin['ciSHA']}
    for k,v in expected_run.items():check(d['internalParameters'].get(k)==v,'BRW1_CURRENT_BUILD_ORIGIN:'+k)
    return {'contract':'BRW1-v1','modeMaxBuildGraph':True,'copies':copies,'base':base,'layers':layers,'buildRun':origin}

def provenance(slsa,here,config,origin):
    c=contract(here,config);return graph_proof(slsa,c,(here/config['brw1']['recipe']).read_bytes(),origin)

def filesystem(base_rt,base_cfg,rt,cfg,blobs,c,slsa):
    prefix=c['base']['requiredLayerPrefix'];diffs=c['base']['requiredDiffIDPrefix']
    check(base_rt['layers']==prefix and base_cfg['rootfs']['diff_ids']==diffs,'BRW1_BASE38_EXACT')
    check(rt['layers'][:38]==prefix and cfg['rootfs']['diff_ids'][:38]==diffs and cfg['rootfs']['type']==base_cfg['rootfs']['type']=='layers','BRW1_PREFIX_UNCHANGED')
    tail=rt['layers'][38:];newdiff=cfg['rootfs']['diff_ids'][38:]
    check(1<=len(tail)<=2 and len(tail)==len(newdiff)==len(blobs),'BRW1_ONLY_COPY_LAYER_SUFFIX')
    expected=copy.deepcopy(base_cfg['config']);source=c['source']
    oldenv=expected['Env'];hits=[i for i,v in enumerate(oldenv)if v.startswith('PQM_V330_VALIDATION_MANIFEST_SHA256=')];check(len(hits)==1,'BRW1_SINGLE_MANIFEST_ENV')
    oldenv[hits[0]]='PQM_V330_VALIDATION_MANIFEST_SHA256='+source['manifestSHA256']
    for key in c['runtimeConfig']['onlyChangedLabels']:expected['Labels'][key]=c['runtimeConfig']['expectedConfig']['Labels'][key]
    check(cfg['config']==expected==c['runtimeConfig']['expectedConfig']and expected['User']=='10001:10001','BRW1_RAW_RUNTIME_CONFIG_EXACT')
    exempt={'created','config','rootfs','history'}
    check({k:v for k,v in cfg.items()if k not in exempt}=={k:v for k,v in base_cfg.items()if k not in exempt},'BRW1_OTHER_RAW_CONFIG_EXACT')
    old=base_cfg['history'];check(cfg['history'][:len(old)]==old,'BRW1_HISTORY_PREFIX')
    extra=cfg['history'][len(old):];check(len(extra)==4,'BRW1_FOUR_RECIPE_INSTRUCTIONS')
    changes=c['filesystem']['regularChanges'];hist=[x.get('created_by','')for x in extra]
    check(hist[0]=='COPY --chown=0:0 --chmod=0444 adapter.py /app/validation/v330_lnx_preflight_v4.py # buildkit'and hist[1]=='COPY --chown=0:0 --chmod=0444 VALIDATION-MANIFEST.json /gate-provenance/VALIDATION-MANIFEST.json # buildkit','BRW1_COPY_HISTORY')
    check(not extra[0].get('empty_layer',False)and not extra[1].get('empty_layer',False)and extra[2].get('empty_layer')is True and extra[3].get('empty_layer')is True,'BRW1_HISTORY_LAYER_KINDS')
    check(hist[2]=='ENV PQM_V330_VALIDATION_MANIFEST_SHA256='+source['manifestSHA256'],'BRW1_ENV_HISTORY')
    check(hist[3].startswith('LABEL ')and hist[3][6:].split()==[(k+'='+expected['Labels'][k])for k in c['runtimeConfig']['onlyChangedLabels']],'BRW1_LABEL_HISTORY')
    allowed={r['path']:r for r in changes};seen={};dirs=[];all_entries=[]
    modes={'app':0o755,'app/validation':0o755,'gate-provenance':0o555}
    for compressed,desc,diff in zip(blobs,tail,newdiff):
        check(desc['mediaType']=='application/vnd.oci.image.layer.v1.tar+gzip'and len(compressed)==desc['size']and sh(compressed)==desc['digest'],'BRW1_COMPRESSED_LAYER_IDENTITY')
        check(len(compressed)<=2*1024**2,'BRW1_SMALL_LAYER_ONLY')
        with gzip.GzipFile(fileobj=io.BytesIO(compressed))as f:raw=f.read(4*1024**2+1)
        check(len(raw)<=4*1024**2 and sh(raw)==diff,'BRW1_DIFF_ID')
        with tarfile.open(fileobj=io.BytesIO(raw),mode='r:')as t:
            check(not t.pax_headers,'BRW1_NO_GLOBAL_PAX')
            layer_names=set()
            for m in t:
                name=m.name.rstrip('/')if m.isdir()else m.name;pp=PurePosixPath(name)
                check(name==pp.as_posix()and not pp.is_absolute()and '..'not in pp.parts and name not in layer_names and not any(p.startswith('.wh.')for p in pp.parts),'BRW1_NO_ALIAS_DUPLICATE_WHITEOUT')
                layer_names.add(name);check(not m.linkname and not m.pax_headers,'BRW1_NO_LINK_OR_PAX_ALIAS')
                if m.isdir():
                    check(name in modes and (m.mode,m.uid,m.gid)==(modes[name],0,0),'BRW1_PRESERVE_DIRECTORY_METADATA');dirs.append({'path':name,'mode':oct(m.mode),'uid':m.uid,'gid':m.gid,'mtime':m.mtime})
                else:
                    check(m.isfile()and name in allowed and name not in seen,'BRW1_ONLY_TWO_REGULAR_REPLACEMENTS')
                    row=allowed[name];body=t.extractfile(m).read();check(len(body)==row['newBytes']and hashlib.sha256(body).hexdigest()==row['newSHA256']and(m.mode,m.uid,m.gid)==(row['mode'],row['uid'],row['gid']),'BRW1_REPLACEMENT_BYTES_OWNER_MODE');seen[name]=row['newSHA256']
                all_entries.append({'path':name,'type':'directory'if m.isdir()else'regular','mode':oct(m.mode),'uid':m.uid,'gid':m.gid,'mtime':m.mtime})
    check(set(seen)==set(allowed),'BRW1_BOTH_REPLACEMENTS_REQUIRED')
    mapping=slsa['runDetails']['metadata']['buildkit_metadata']['layers'];g=slsa['buildDefinition']['internalParameters']['buildConfig']['llbDefinition']
    copies=[x['id']for x in g if 'file'in x['op']['Op']]
    check(len(copies)==2,'BRW1_TWO_MAPPING_NODES')
    previous=prefix
    for key in copies:
        value=mapping[key+':0'];check(isinstance(value,list)and len(value)==1,'BRW1_ONE_OUTPUT_LAYER_CHAIN');seq=value[0]
        check(seq[:len(previous)]==previous and len(seq)==len(previous)+1,'BRW1_COPY_ADDS_ONE_LAYER');previous=seq
    check(previous==rt['layers'],'BRW1_FINAL_GRAPH_RUNTIME_LAYERS')
    return {'status':'PASS','contract':'BRW1-v1','inheritedLayers':38,'newLayers':len(tail),'regularReplacements':seen,'directoryEntries':dirs,'allEntries':all_entries,'otherSourceFilesUnchanged':1470,'rawRuntimeConfig':'EXACT_CONTRACT','Healthcheck':'EXACT_BASE','UID':10001,'newImage':'PENDING_BUILD'if not rt else'new digest separately recorded'}

def sealed(archive,spec):
    check(digest(archive)==spec['archiveSHA256'],'BRW1_B7_ARCHIVE_SHA');files={}
    with zipfile.ZipFile(archive)as z:
        check(len(z.namelist())==2 and set(z.namelist())=={'evidence.tar.gz','evidence.tar.gz.sha256'},'BRW1_B7_ZIP_SET')
        body=z.read('evidence.tar.gz');check(z.read('evidence.tar.gz.sha256').decode().split()==[hashlib.sha256(body).hexdigest(),'evidence.tar.gz'],'BRW1_B7_TAR_SHA')
    with tarfile.open(fileobj=io.BytesIO(body),mode='r:gz')as t:
        for m in t:
            pp=PurePosixPath(m.name);check(pp.as_posix()==m.name and not pp.is_absolute()and '..'not in pp.parts and pp.parts[0]=='evidence','BRW1_B7_SAFE_PATH')
            if m.isdir():continue
            name=pp.relative_to('evidence').as_posix();check(m.isfile()and name not in files,'BRW1_B7_REGULAR_UNIQUE');files[name]=t.extractfile(m).read()
    check(hashlib.sha256(files['MANIFEST.json']).hexdigest()==spec['manifestSEAL']and files['SEAL.sha256'].decode().split()==[spec['manifestSEAL'],'MANIFEST.json'],'BRW1_B7_SEAL')
    mf=json.loads(files['MANIFEST.json']);rows=mf['members'];check(len(rows)==spec['members']==243,'BRW1_B7_243')
    check(str(mf['runId'])==spec['runId']and str(mf['attempt'])==spec['attempt'],'BRW1_B7_RUN')
    expected={r['path']:(r['bytes'],r['sha256'])for r in rows};actual={n:(len(raw),hashlib.sha256(raw).hexdigest())for n,raw in files.items()if n not in('MANIFEST.json','SEAL.sha256')};check(len(expected)==len(rows)and actual==expected,'BRW1_B7_COMPLETE_MEMBERS')
    def item(n):return json.loads(files[n])
    i=item('host/IDENTITY.json');check(i['ciSHA']==spec['ciSHA']and i['ciTree']==spec['ciTree'],'BRW1_B7_IDENTITY')
    v=item('host/IMAGE-VERIFICATION-RECEIPT.json');check(v['status']=='PASS'and v['image'].endswith('@sha256:e415aa382e15ccc348030feaaff6985241b123e9d862c366919b14aaf7286ab0')and v['verificationRun']=={'runId':spec['runId'],'attempt':spec['attempt'],'ciSHA':spec['ciSHA']}and v['builds']==v['registryWrites']==0,'BRW1_B7_ACTUAL_VERIFICATION_PASS')
    p=item('host/PHASE-preflight.json');check(p['status']=='FAIL','BRW1_B7_FAIL_NOT_RECLASSIFIED')
    for n in ('prepare','verify-image','layout','image-source','selfcheck'):check(item('host/PHASE-'+n+'.json')['status']=='PASS','BRW1_B7_SCOPED_PASS:'+n)
    pre=item('addressed/preflight/preflight/PREFLIGHT.json');check(pre['status']=='FAIL'and len(pre['cases'])==6 and all(r['status']=='PASS'for r in pre['cases']),'BRW1_B7_SIX_CASES_ONLY')
    check(hashlib.sha256(files['addressed/preflight/preflight/browser-startup.log']).hexdigest()=='66c705154f37b8caa9fc405742c5af68a8cb710d6a714d204403dd691d212a40','BRW1_B7_BROWSER_PRIMARY')
    check(not any(n in files for n in ('host/PHASE-restart.json','host/PHASE-r1.json','host/SOURCE-POSTIDENTITY.json')),'BRW1_B7_NOT_RUN_RETAINED')
    return {'role':'B7_ACTUAL_VERIFICATION_AND_BROWSER_FAIL','runId':spec['runId'],'attempt':spec['attempt'],'ciSHA':spec['ciSHA'],'sealedMembers':243,'verification':'PASS','preflight':'FAIL','sixCompletedCases':'PASS_IN_B7_SCOPE','restart':'NOT_RUN','R1':'NOT_RUN','postidentity':'NOT_RUN','archiveSHA256':spec['archiveSHA256'],'baseRuntime':json.loads(item('host/derived-registry-runtime.json')['stdout']),'baseConfig':item('host/derived-full-config.json'),'baseLayout':item('addressed/layout/layout-precheck.json')}
