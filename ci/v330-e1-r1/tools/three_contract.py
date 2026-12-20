"""Exact source-only four-adapter derivation; inherited strict OCI/LLB/layer guards."""
from pathlib import Path,PurePosixPath
import base64,copy,gzip,hashlib,io,json,re,tarfile,urllib.parse
from ci_integrity import check,digest
def sh(raw):return 'sha256:'+hashlib.sha256(raw).hexdigest()
def contract(here,config):
    p=config['threeFixes'];raw=(here/p['contract']).read_bytes();check(hashlib.sha256(raw).hexdigest()==p['contractSHA256'],'EXACT_CONTRACT_PIN');c=json.loads(raw)
    recipe=(here/p['recipe']).read_bytes();check(hashlib.sha256(recipe).hexdigest()==p['recipeSHA256']==c['recipe']['sha256'],'EXACT_RECIPE_PIN')
    check(c['schema']=='pqm-three-fixes-validation-packaging-v1'and c['version']=='THREE-FIXES-v1','CONTRACT_KIND')
    check(c['base']['image']=='ghcr.io/dsolovei-profzakupivli/pqm-v330-gate-ci@sha256:d87d916c5c4db21cf61177505601bb3692e0e7d9c8cd2d25bb82da6c6d13abe6'and c['base']['layerCount']==40 and len(c['base']['requiredLayerPrefix'])==len(c['base']['requiredDiffIDPrefix'])==40,'EXACT_IMMUTABLE_BASE40')
    accepted=config['brw2Reuse']
    for k in ('image','runtimeManifestDigest','configDigest','attestationManifestDigest'):check(c['base'][k]==accepted[k],'EXACT_ACCEPTED_BASE_PIN:'+k)
    for name,key in (('base-runtime.json','runtimeManifestDigest'),('base-config.json','configDigest')):check(sh((here/'three-fixes'/name).read_bytes())==c['base'][key],'EXACT_BASE_RAW_METADATA:'+name)
    paths=['validation/v330_private_staging_v4.py','validation/run_local_release_v330_v4.py','validation/v330_gate_suite_v4.py','validation/v330_browser_evidence_v4.py']
    source=c['source'];check(source['modifiedFromBase']==paths and source['productFiles']==1452 and source['validationFiles']==19 and source['effectiveFiles']==1471,'FOUR_FILE_SOURCE_DELTA_ONLY')
    check(source==p['source'],'EXACT_NEW_SOURCE_PINS')
    check(c['copyPairs']==[[Path(n).name,'/app/'+n]for n in paths]+[['VALIDATION-MANIFEST.json','/gate-provenance/VALIDATION-MANIFEST.json']],'EXACT_FIVE_COPY_BINDINGS')
    check(c['recipe']['ARG']is False and c['recipe']['RUN']is False and c['recipe']['dependencyBuild']is False,'NO_ARG_RUN_DEPENDENCIES')
    check(set(c['context'])=={'Dockerfile',*[a for a,b in c['copyPairs']]}and c['context']['Dockerfile']==p['recipeSHA256'],'EXACT_CONTEXT_INPUTS')
    for name,pin in c['context'].items():check(digest(here/'three-fixes'/name)==pin,'CONTEXT_HASH:'+name)
    check([r['path']for r in c['filesystem']['regularChanges']]==['app/'+n for n in paths]+['gate-provenance/VALIDATION-MANIFEST.json'],'FIVE_REPLACEMENTS_ONLY')
    return c

def request_args(request):
    check(isinstance(request,dict),'THREE_FIXES_REQUEST_REQUIRED')
    check(request.get('frontend')=='dockerfile.v0'and request.get('locals')==[{'name':'context'},{'name':'dockerfile'}],'THREE_FIXES_FRONTEND_LOCALS')
    check(set(request)<= {'compatibilityVersion','frontend','locals','args','secrets','ssh'},'THREE_FIXES_UNAPPROVED_REQUEST_FIELDS')
    for k in ('secrets','ssh'):
        if k in request:check(request[k]==[],'THREE_FIXES_NO_SECRET_SSH')
    args=request['args']if'args'in request else{}
    check(isinstance(args,dict)and all(isinstance(k,str)and isinstance(v,str)for k,v in args.items())and not args,'THREE_FIXES_OPTIONAL_ARGS_EXACT_EMPTY')
    return args

def graph_proof(slsa,c,recipe,origin):
    d=slsa['buildDefinition'];check(d['buildType']=='https://github.com/moby/buildkit/blob/master/docs/attestations/slsa-definitions.md','THREE_FIXES_SLSA_V1_BUILD_TYPE')
    e=d['externalParameters'];check(e['configSource']['path']=='Dockerfile','THREE_FIXES_CONTEXT_DOCKERFILE')
    request_args(e['request'])
    meta=slsa['runDetails']['metadata'];check(meta['buildkit_completeness']['request']is True,'THREE_FIXES_COMPLETE_REQUEST')
    infos=meta['buildkit_metadata']['source']['infos'];check(len(infos)==1 and infos[0]['filename']=='Dockerfile'and base64.b64decode(infos[0]['data'],validate=True)==recipe,'THREE_FIXES_EMBEDDED_EXACT_RECIPE')
    bc=d['internalParameters']['buildConfig'];g=bc['llbDefinition'];mapping=bc['digestMapping']
    check(isinstance(g,list)and bool(g)and isinstance(mapping,dict)and bool(mapping),'THREE_FIXES_MAX_GRAPH_MAPPING_REQUIRED')
    deps=d['resolvedDependencies'];check(isinstance(deps,list)and len(deps)==1,'THREE_FIXES_RESOLVED_BASE_REQUIRED')
    dep=deps[0];uri=urllib.parse.unquote(dep['uri']);name=uri.partition('?')[0].removeprefix('pkg:docker/').split('@')[0]
    allowed={c['base']['image'].split('@')[1],c['base']['runtimeManifestDigest']}
    check(uri.startswith('pkg:docker/')and name==c['base']['image'].split('@')[0]and 'sha256:'+dep['digest']['sha256']in allowed,'THREE_FIXES_RESOLVED_IMMUTABLE_BASE')
    query=urllib.parse.parse_qs(dep['uri'].partition('?')[2]);check(query.get('platform')==['linux/amd64'],'THREE_FIXES_BASE_PLATFORM')
    if'digest'in query:check(query['digest']==['sha256:'+dep['digest']['sha256']],'THREE_FIXES_DEPENDENCY_DIGEST_QUERY')
    seen=set();base=None;context=None;previous=None;copies=[]
    wanted=[('/'+a,b)for a,b in c['copyPairs']]
    for row in g:
        key=row['id'];check(key not in seen and isinstance(key,str),'THREE_FIXES_UNIQUE_GRAPH_IDS');seen.add(key)
        check(set(row)<= {'id','inputs','op'},'THREE_FIXES_GRAPH_NODE_FIELDS')
        op=row['op'];check(set(op)<= {'Op','constraints','platform'},'THREE_FIXES_OP_FIELDS')
        if'platform'in op:check(op['platform']=={'Architecture':'amd64','OS':'linux'},'THREE_FIXES_GRAPH_PLATFORM')
        check(not op.get('constraints'),'THREE_FIXES_NO_PRIVILEGED_CONSTRAINTS')
        body=op['Op'];check(isinstance(body,dict)and len(body)<=1,'THREE_FIXES_SINGLE_OPERATION')
        if'source'in body:
            check(not row.get('inputs'),'THREE_FIXES_SOURCE_HAS_NO_INPUTS');s=body['source'];ident=s['identifier']
            if ident.startswith('docker-image://'):
                check(base is None and ident.removeprefix('docker-image://')in {c['base']['image'],c['base']['image'].split('@')[0]+'@'+c['base']['runtimeManifestDigest']},'THREE_FIXES_LLB_BASE')
                check(set(s)=={'identifier'},'THREE_FIXES_IMAGE_SOURCE_OPTIONS');base=previous=key
            else:
                check(ident=='local://context'and context is None,'THREE_FIXES_SINGLE_CONTEXT_SOURCE');context=key
                check(set(s)<= {'identifier','attrs'},'THREE_FIXES_CONTEXT_SOURCE_OPTIONS');attrs=s.get('attrs',{})
                check(set(attrs)<= {'local.followpaths','local.sharedkeyhint','local.excludepatterns'},'THREE_FIXES_CONTEXT_ATTRS')
                if'local.followpaths'in attrs:check(set(json.loads(attrs['local.followpaths']))=={a for a,b in c['copyPairs']},'THREE_FIXES_CONTEXT_SELECTION')
                if'local.sharedkeyhint'in attrs:check(attrs['local.sharedkeyhint']=='context','THREE_FIXES_CONTEXT_HINT')
                if'local.excludepatterns'in attrs:check(json.loads(attrs['local.excludepatterns'])==[],'THREE_FIXES_NO_CONTEXT_EXCLUSIONS')
        elif'file'in body:
            check(base is not None and context is not None and len(copies)<len(wanted),'THREE_FIXES_ONLY_FIVE_FILE_OPS')
            check(row.get('inputs')==[previous+':0',context+':0'],'THREE_FIXES_COPY_INPUT_EDGE')
            check(set(body['file'])=={'actions'}and len(body['file']['actions'])==1,'THREE_FIXES_SINGLE_COPY_ACTION')
            a=body['file']['actions'][0];check(set(a)=={'Action','input','output','secondaryInput'}and a['input']==0 and a['output']==0 and a['secondaryInput']==1,'THREE_FIXES_COPY_ACTION_INPUTS')
            check(set(a['Action'])=={'copy'},'THREE_FIXES_COPY_ONLY_NO_MKDIR_RUN');cp=a['Action']['copy']
            check(set(cp)<= {'src','dest','owner','mode','timestamp','allowWildcard','allowEmptyWildcard','createDestPath','dirCopyContents','followSymlink'},'THREE_FIXES_COPY_OPTIONS')
            check((cp['src'],cp['dest'])==wanted[len(copies)]and cp['mode']==0o444 and cp['timestamp']==-1,'THREE_FIXES_EXACT_COPY_MODE_PATH')
            owner=cp['owner'];check(set(owner)=={'user','group'},'THREE_FIXES_OWNER_PAIR')
            for value in owner.values():check(set(value)=={'User'}and value['User']in ({},{'byId':0}),'THREE_FIXES_ROOT_OWNER')
            for k in ('allowWildcard','allowEmptyWildcard','createDestPath','dirCopyContents','followSymlink'):check(cp.get(k)is True,'THREE_FIXES_STANDARD_COPY_SEMANTICS:'+k)
            copies.append(key);previous=key
        else:
            check(body=={} and row is g[-1]and row.get('inputs')==[previous+':0'],'THREE_FIXES_TERMINAL_ONLY')
    check(base and context and len(copies)==5,'THREE_FIXES_COMPLETE_FIVE_COPY_GRAPH')
    check(all(re.fullmatch('sha256:[0-9a-f]{64}',k)and v in seen for k,v in mapping.items())and set(copies)<=set(mapping.values()),'THREE_FIXES_GRAPH_DIGEST_BINDINGS')
    layers=meta['buildkit_metadata']['layers'];check(isinstance(layers,dict)and all(k+':0'in layers for k in copies),'THREE_FIXES_COPY_LAYER_MAPPING')
    expected_run={'github_run_id':origin['runId'],'github_run_attempt':origin['attempt'],'github_workflow_sha':origin['ciSHA']}
    for k,v in expected_run.items():check(d['internalParameters'].get(k)==v,'THREE_FIXES_CURRENT_BUILD_ORIGIN:'+k)
    return {'contract':'THREE-FIXES-v1','modeMaxBuildGraph':True,'copies':copies,'base':base,'layers':layers,'buildRun':origin}

def provenance(slsa,here,config,origin):
    c=contract(here,config);return graph_proof(slsa,c,(here/config['threeFixes']['recipe']).read_bytes(),origin)

def filesystem(base_rt,base_cfg,rt,cfg,blobs,c,slsa):
    prefix=c['base']['requiredLayerPrefix'];diffs=c['base']['requiredDiffIDPrefix']
    count=c['base']['layerCount']
    check(base_rt['layers']==prefix and base_cfg['rootfs']['diff_ids']==diffs,'THREE_FIXES_BASE40_EXACT')
    check(rt['layers'][:count]==prefix and cfg['rootfs']['diff_ids'][:count]==diffs and cfg['rootfs']['type']==base_cfg['rootfs']['type']=='layers','THREE_FIXES_PREFIX_UNCHANGED')
    tail=rt['layers'][count:];newdiff=cfg['rootfs']['diff_ids'][count:]
    check(len(tail)==5 and len(tail)==len(newdiff)==len(blobs),'THREE_FIXES_ONLY_COPY_LAYER_SUFFIX')
    expected=copy.deepcopy(base_cfg['config']);source=c['source']
    oldenv=expected['Env'];hits=[i for i,v in enumerate(oldenv)if v.startswith('PQM_V330_VALIDATION_MANIFEST_SHA256=')];check(len(hits)==1,'THREE_FIXES_SINGLE_MANIFEST_ENV')
    oldenv[hits[0]]='PQM_V330_VALIDATION_MANIFEST_SHA256='+source['manifestSHA256']
    for key in c['runtimeConfig']['onlyChangedLabels']:expected['Labels'][key]=c['runtimeConfig']['expectedConfig']['Labels'][key]
    check(cfg['config']==expected==c['runtimeConfig']['expectedConfig']and expected['User']=='10001:10001','THREE_FIXES_RAW_RUNTIME_CONFIG_EXACT')
    exempt={'created','config','rootfs','history'}
    check({k:v for k,v in cfg.items()if k not in exempt}=={k:v for k,v in base_cfg.items()if k not in exempt},'THREE_FIXES_OTHER_RAW_CONFIG_EXACT')
    changes=c['filesystem']['regularChanges']
    old=base_cfg['history'];check(cfg['history'][:len(old)]==old,'THREE_FIXES_HISTORY_PREFIX')
    extra=cfg['history'][len(old):];check(len(extra)==7,'THREE_FIXES_SEVEN_RECIPE_INSTRUCTIONS')
    changes=c['filesystem']['regularChanges'];hist=[x.get('created_by','')for x in extra]
    for i,(src,dst)in enumerate(c['copyPairs']):
        check(hist[i]=='COPY --chown=0:0 --chmod=0444 '+src+' '+dst+' # buildkit','EXACT_COPY_HISTORY')
        check(not extra[i].get('empty_layer',False),'COPY_NOT_EMPTY_LAYER')
    check(extra[5].get('empty_layer')is True and extra[6].get('empty_layer')is True,'METADATA_ONLY_HISTORY')
    check(hist[5]=='ENV PQM_V330_VALIDATION_MANIFEST_SHA256='+source['manifestSHA256'],'EXACT_ENV_HISTORY')
    check(hist[6].startswith('LABEL ')and hist[6][6:].split()==[(k+'='+expected['Labels'][k])for k in c['runtimeConfig']['onlyChangedLabels']],'EXACT_LABEL_HISTORY')
    allowed={r['path']:r for r in changes};seen={};dirs=[];all_entries=[]
    modes={'app':0o755,'app/validation':0o755,'gate-provenance':0o555}
    for compressed,desc,diff in zip(blobs,tail,newdiff):
        check(desc['mediaType']=='application/vnd.oci.image.layer.v1.tar+gzip'and len(compressed)==desc['size']and sh(compressed)==desc['digest'],'THREE_FIXES_COMPRESSED_LAYER_IDENTITY')
        check(len(compressed)<=2*1024**2,'THREE_FIXES_SMALL_LAYER_ONLY')
        with gzip.GzipFile(fileobj=io.BytesIO(compressed))as f:raw=f.read(4*1024**2+1)
        check(len(raw)<=4*1024**2 and sh(raw)==diff,'THREE_FIXES_DIFF_ID')
        with tarfile.open(fileobj=io.BytesIO(raw),mode='r:')as t:
            check(not t.pax_headers,'THREE_FIXES_NO_GLOBAL_PAX')
            layer_names=set()
            for m in t:
                name=m.name.rstrip('/')if m.isdir()else m.name;pp=PurePosixPath(name)
                check(name==pp.as_posix()and not pp.is_absolute()and '..'not in pp.parts and name not in layer_names and not any(p.startswith('.wh.')for p in pp.parts),'THREE_FIXES_NO_ALIAS_DUPLICATE_WHITEOUT')
                layer_names.add(name);check(not m.linkname and not m.pax_headers,'THREE_FIXES_NO_LINK_OR_PAX_ALIAS')
                if m.isdir():
                    check(name in modes and (m.mode,m.uid,m.gid)==(modes[name],0,0),'THREE_FIXES_PRESERVE_DIRECTORY_METADATA');dirs.append({'path':name,'mode':oct(m.mode),'uid':m.uid,'gid':m.gid,'mtime':m.mtime})
                else:
                    check(m.isfile()and name in allowed and name not in seen,'THREE_FIXES_ONLY_FIVE_REGULAR_REPLACEMENTS')
                    row=allowed[name];body=t.extractfile(m).read();check(len(body)==row['newBytes']and hashlib.sha256(body).hexdigest()==row['newSHA256']and(m.mode,m.uid,m.gid)==(row['mode'],row['uid'],row['gid']),'THREE_FIXES_REPLACEMENT_BYTES_OWNER_MODE');seen[name]=row['newSHA256']
                all_entries.append({'path':name,'type':'directory'if m.isdir()else'regular','mode':oct(m.mode),'uid':m.uid,'gid':m.gid,'mtime':m.mtime})
    check(set(seen)==set(allowed),'THREE_FIXES_FIVE_REPLACEMENTS_REQUIRED')
    mapping=slsa['runDetails']['metadata']['buildkit_metadata']['layers'];g=slsa['buildDefinition']['internalParameters']['buildConfig']['llbDefinition']
    copies=[x['id']for x in g if 'file'in x['op']['Op']]
    check(len(copies)==5,'THREE_FIXES_FIVE_MAPPING_NODES')
    previous=prefix
    for key in copies:
        value=mapping[key+':0'];check(isinstance(value,list)and len(value)==1,'THREE_FIXES_ONE_OUTPUT_LAYER_CHAIN');seq=value[0]
        check(seq[:len(previous)]==previous and len(seq)==len(previous)+1,'THREE_FIXES_COPY_ADDS_ONE_LAYER');previous=seq
    check(previous==rt['layers'],'THREE_FIXES_FINAL_GRAPH_RUNTIME_LAYERS')
    return {'status':'PASS','contract':'THREE-FIXES-v1','inheritedLayers':count,'newLayers':len(tail),'regularReplacements':seen,'directoryEntries':dirs,'allEntries':all_entries,'otherSourceFilesUnchanged':1467,'rawRuntimeConfig':'EXACT_CONTRACT','Healthcheck':'EXACT_BASE','UID':10001,'newImage':'PENDING_BUILD'if not rt else'new digest separately recorded'}
