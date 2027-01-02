"""Closed REG08 evidence contract shared by existing producer/semantic readback."""
from pathlib import Path,PurePosixPath
from collections import Counter
import hashlib,importlib.util,json,os,re,urllib.parse
H=Path(__file__).resolve().parent
def load(p):return json.loads(Path(p).read_bytes())
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def module(name,path):
 path=Path(path);assert not path.is_symlink() and path.is_file()
 manifest=load(H/'execution-manifest.json');n=path.relative_to(H).as_posix() if path.is_relative_to(H) else None
 if n:assert any(r['path']==n and r['sha256']==sha(path) for r in manifest['files']),'REG08_CONTROL_PIN'
 else:
  assert path.is_relative_to('/candidate');identity=load(H/'source-identity.json');n=path.relative_to('/candidate').as_posix()
  assert any(r['path']==n and r['sha256']==sha(path) for r in identity['productEntries']+identity['validationEntries']),'REG08_PRODUCT_MODULE_PIN'
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
def normalized(ids):
 entities={}
 def sub(m):
  key=m[0]
  if key not in entities:entities[key]=key.split(':')[0]+':<'+str(len(entities))+'>'
  return entities[key]
 return [re.sub(r'(?:rule|name):[0-9a-f]{32}',sub,x) for x in ids]
def verify_cases(group,mode,cases,events):
 inv=next(r for r in load(H/'reg0814/inventory.json')if r['group']==group and r['mode']==mode)
 assert isinstance(cases,list) and len(cases)==inv['count'],'REG08_EXACT_COUNT'
 ids=[]
 for row in cases:
  assert isinstance(row,dict) and isinstance(row.get('id'),str),'REG08_TYPED_ACTUAL_ID'
  assert row.get('status','PASS')=='PASS' and row.get('PASS',True) is True and row.get('outcome','PASS')=='PASS','REG08_ACTUAL_OUTCOME'
  ids.append(row['id'])
 assert normalized(ids)==normalized(inv['referenceOrderedIDs']),'REG08_ORDERED_ACTUAL_INVENTORY'
 assert isinstance(events,list)and events and all(isinstance(e,dict)and type(e.get('status'))is int and e.get('method')in('GET','POST','PATCH','DELETE')and isinstance(e.get('path'),str)for e in events),'REG08_NONEMPTY_TYPED_HTTP_TRACE'
 labelled=Counter()
 for id in ids:
  m=re.fullmatch(r'HTTP (GET|POST|PATCH|DELETE) (.+) ([0-9]{3})',id)
  if m:labelled[(m[1],urllib.parse.unquote('/api/declensions/'+m[2]),int(m[3]))]+=1
 observed=Counter((e['method'],urllib.parse.unquote(e['path']),e['status'])for e in events)
 assert all(observed[key]>=count for key,count in labelled.items()),'REG08_ACTUAL_HTTP_CASE_METHOD_PATH_STATUS'
 tokens=set(re.findall(r'(?:rule|name):[0-9a-f]{32}','\n'.join(ids)))
 # Every dynamic ID must occur in a real successful HTTP response; never borrow
 # UUIDs from a prior accepted run or infer fresh outcomes from an old UUID list.
 successful='\n'.join(json.dumps(e.get('response',{}),ensure_ascii=False) for e in events if type(e.get('status'))is int and 200<=e['status']<300)
 assert all(x in successful for x in tokens),'REG08_DYNAMIC_HTTP_ID_CORRELATION'
 return {'group':group,'mode':mode,'actualCount':len(ids),'actualOrderedIDs':ids,'dynamicIDs':sorted(tokens),'HTTPLabelledCases':sum(labelled.values()),'canonicalOrderedDigest':hashlib.sha256(json.dumps(normalized(ids),ensure_ascii=False).encode()).hexdigest()}
def kernel(pid):
 p=Path('/proc')/str(pid);d=dict(line.split(':',1)for line in(p/'status').read_text().splitlines()if ':'in line)
 return {'pid':pid,'ppid':int(d['PPid']),'uid':d['Uid'].split(),'gid':d['Gid'].split(),'exe':os.readlink(p/'exe'),'cmdline':[x.decode()for x in(p/'cmdline').read_bytes().split(b'\0')if x],'source':load(H/'contract.json')['frozenSource']}
def verify_roles(observer,fixture,parent):
 for r in (observer,fixture):
  assert type(r['pid'])is int and r['pid']>0 and r['uid']==r['gid']==['10001']*4 and r['exe']=='/usr/local/bin/python3.12','REG08_KERNEL_ROLE'
 assert observer['pid']!=fixture['pid'] and fixture['ppid']==observer['pid']==parent,'REG08_KERNEL_SEPARATE_OBSERVER_FIXTURE'
 assert '/execution/v334_reg08_fixture.py'in fixture['cmdline'] and '/execution/v334_reg0814.py'in observer['cmdline'],'REG08_KERNEL_ENTRYPOINT'
 assert observer['source']==fixture['source']==load(H/'contract.json')['frozenSource']
 return True
def resource_flow_context(folder):
 # Existing native context files, not environment guesses or copied credentials.
 return {'owner':load('/work/OWNER.json'),'parent':load('/evidence/CONTEXT.json'),'job':load('/evidence/gate/job/resource-flow/CONTEXT.json'),'child':load(Path(folder)/'job/CHILD-ENTRY.json'),'executionSHA256':sha(H/'execution-manifest.json')}
def verify_resource_flow_roles(observer,fixture,parent,context,owner,execution,mode,group,folder):
 assert mode in('production','sandbox')and group in('edr-perf-old','edr-perf-new'),'EDR_EXACT_RESOURCE_FAMILY'
 expected='/evidence/gate/edr-performance/'+mode+'-'+group.rsplit('-',1)[1]
 assert str(folder)==expected and str(PurePosixPath(str(folder)))==expected,'EDR_EXACT_RESOURCE_FOLDER'
 for r in(observer,fixture):
  assert type(r['pid'])is int and r['pid']>0 and type(r['ppid'])is int and r['ppid']>=0 and r['uid']==r['gid']==['10001']*4 and r['exe']=='/usr/local/bin/python3.12','EDR_RESOURCE_KERNEL_ROLE'
 assert observer['cmdline']==['python','-B','/execution/r2_scenarios.py','resource-flow','/evidence/gate'],'EDR_RESOURCE_OBSERVER_ARGV'
 assert fixture['cmdline']==['/usr/local/bin/python','-B','/execution/v334_reg08_fixture.py',mode,group],'EDR_RESOURCE_FIXTURE_ARGV'
 assert observer['pid']!=fixture['pid']and fixture['ppid']==observer['pid']==parent,'EDR_RESOURCE_PARENT_CHILD'
 assert observer['source']==fixture['source']==owner['source']==load(H/'contract.json')['frozenSource'],'EDR_RESOURCE_SOURCE'
 assert owner['lane']=='release-current'and context['owner']==owner and context['executionSHA256']==execution,'EDR_RESOURCE_OWNER_EXECUTION'
 assert context['parent']=={'owner':owner,'role':'backend','case':{'id':'resource-flow'},'phase':'resource-flow'},'EDR_RESOURCE_PARENT_CONTEXT'
 job='/evidence/gate/job/resource-flow';tmp='/evidence/gate/tmp/resource-flow'
 assert context['job']=={'owner':owner,'phase':'resource-flow','role':'resource-flow','base':'/evidence/gate','jobHome':job,'tmp':tmp,'ownerEvidence':job+'/owner-evidence','pid':observer['pid'],'syntheticOnly':True},'EDR_RESOURCE_JOB_CONTEXT'
 env={'HOME':expected+'/home','PQM_V330_JOB_HOME':expected+'/job','TMP':expected+'/tmp','TEMP':expected+'/tmp','TMPDIR':expected+'/tmp'}
 assert context['child']=={'owner':owner,'phase':'resource-flow','pid':fixture['pid'],'environment':env,'syntheticOnly':True},'EDR_RESOURCE_CHILD_CONTEXT'
 return True
def channel_schedule(group):
 if group in('edr-units','edr-data02','edr-wal','edr-cache','edr-legacy'):return ['ready','edr-controls','events','close']
 if group in('edr-perf-old','edr-perf-new'):
  from v334_edr_performance import cells
  ops=['ready']
  for n in(1000,8000,16000):ops+=['seed-'+str(n)]+[json.dumps(c)for c in cells(n)]
  return ops+['close']
 if group=='edr-ui':
  block=['edr-arm-hold','edr-started','edr-count','edr-release','edr-payload','edr-count','edr-arm-503','edr-arm-disconnect','edr-started','edr-count','edr-arm-pass','edr-count','edr-release']
  return ['ready']+block*4+['events','close']
 if group in('http485','http-negative18'):return ['ready','http','close']
 if group=='document-consumer-synthetic':return ['ready','documents','events','close']
 if group=='compatibility11':return ['ready','switch-compat','events','close']
 assert group in('browser59','rule-ui11','REG14-12'),'REG08_UNKNOWN_CHANNEL_FAMILY'
 return ['ready','events','close']
def channel_frame(nonce,seq,op,pid,mode,group,source,execution):
 return {'version':'REG08_BOUNDED_STDIO_V1','nonce':nonce,'sequence':seq,'op':op,'pid':pid,'mode':mode,'group':group,'source':source,'executionSHA256':execution}
def channel(packet,nonce,seq,op,pid,mode,group,source,execution):
 frame=packet['_channel'];assert isinstance(nonce,str)and re.fullmatch('[0-9a-f]{32}',nonce),'REG08_CHANNEL_NONCE'
 assert frame==channel_frame(nonce,seq,op,pid,mode,group,source,execution),'REG08_ACTUAL_CHANNEL_BINDING'
 assert type(frame['sequence'])is int and type(frame['pid'])is int and frame['pid']>0,'REG08_CHANNEL_TYPES'
 return True
def transcript(folder,mode,group,pid,source,execution):
 folder=Path(folder);packets=[json.loads(line[6:])for line in(folder/'stdout.log').read_text(encoding='utf8').splitlines()if line.startswith('REG08 ')]
 ops=channel_schedule(group)
 assert len(packets)==len(ops),'REG08_CLOSED_CHANNEL_TRANSCRIPT'
 nonce=packets[0]['_channel']['nonce'];receipts=[]
 for seq,(p,op)in enumerate(zip(packets,ops)):
  channel(p,nonce,seq,op,pid,mode,group,source,execution)
  receipts.append({'channel':p['_channel'],'payloadSHA256':hashlib.sha256(json.dumps(p,ensure_ascii=False,sort_keys=True).encode()).hexdigest()})
 assert load(folder/'CHANNEL-RECEIPTS.json')==receipts,'REG08_OBSERVER_FIXTURE_CHANNEL_EQUALITY'
 assert load(folder/'READY.json')==packets[0],'REG08_ACTUAL_READY_PACKET'
 if group.startswith('edr-'):
  assert packets[-1].get('closing')is True,'EDR_COMPLETE_CLOSE'
 if group=='edr-ui':
  for index,columns in enumerate((8,10,8,10)):
   block=packets[1+index*13:1+(index+1)*13]
   for at,kind in((0,'hold'),(6,'503'),(7,'disconnect'),(10,'pass')):assert block[at].get('armed')==kind,'EDR_UI_ARM_RESPONSE'
   for at in(1,8):assert block[at].get('started')is True,'EDR_UI_ACTUAL_STARTED'
   for at,count in((2,1),(5,1),(9,1),(11,0)):assert type(block[at].get('count'))is int and block[at]['count']==count,'EDR_UI_ACTUAL_COUNT'
   for at in(3,12):assert block[at].get('released')is True,'EDR_UI_RELEASE_RESPONSE'
   payload=block[4].get('payload');assert type(payload)is dict,'EDR_UI_PAYLOAD_OBJECT'
   assert payload.get('columns','8')==str(columns),'EDR_UI_ORDERED_COLUMNS'
 return {'nonce':nonce,'ops':ops,'PID':pid,'packets':packets}
def compatibility_inputs():
 spec=load(H/'reg0814/compatibility/IDENTITY.json');identity=load(H/'source-identity.json')
 assert {r['path']for r in spec['assets']}=={'declension_ui.js','pqm-public-assets.json'}and len(spec['assets'])==2,'REG08_COMPAT_EXACT_TWO_ASSETS'
 by={r['path']:dict(r)for r in identity['productEntries']+identity['validationEntries']}
 for r in spec['assets']:
  raw=(H/'reg0814/compatibility'/r['path']).read_bytes();oid=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
  assert len(raw)==r['bytes']and hashlib.sha256(raw).hexdigest()==r['sha256']and oid==r['oid']and r['mode']==by[r['path']]['mode']
  by[r['path']].update(r)
 def tree(rows):
  root={}
  for r in rows:
   node=root;parts=r['path'].split('/')
   for name in parts[:-1]:node=node.setdefault(name,{})
   node[parts[-1]]=r
  def visit(node):
   b=b''
   for name,r in sorted(node.items(),key=lambda x:(x[0]+(''if'oid'in x[1]else'/')).encode()):b+=(r['mode']if'oid'in r else'40000').encode()+b' '+name.encode()+b'\0'+bytes.fromhex(r['oid']if'oid'in r else visit(r))
   return hashlib.sha1(b'tree '+str(len(b)).encode()+b'\0'+b).hexdigest()
  return visit(root)
 assert tree([by[r['path']]for r in identity['productEntries']])==spec['trees']['productTree'] and tree(list(by.values()))==spec['trees']['compositeTree']and spec['trees']['validationTree']==identity['validationTree'],'REG08_COMPAT_EXACT_DERIVED_TREES'
 return spec
