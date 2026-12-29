"""Closed REG08 evidence contract shared by existing producer/semantic readback."""
from pathlib import Path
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
def channel_frame(nonce,seq,op,pid,mode,group,source,execution):
 return {'version':'REG08_BOUNDED_STDIO_V1','nonce':nonce,'sequence':seq,'op':op,'pid':pid,'mode':mode,'group':group,'source':source,'executionSHA256':execution}
def channel(packet,nonce,seq,op,pid,mode,group,source,execution):
 frame=packet['_channel'];assert isinstance(nonce,str)and re.fullmatch('[0-9a-f]{32}',nonce),'REG08_CHANNEL_NONCE'
 assert frame==channel_frame(nonce,seq,op,pid,mode,group,source,execution),'REG08_ACTUAL_CHANNEL_BINDING'
 assert type(frame['sequence'])is int and type(frame['pid'])is int and frame['pid']>0,'REG08_CHANNEL_TYPES'
 return True
def transcript(folder,mode,group,pid,source,execution):
 folder=Path(folder);packets=[json.loads(line[6:])for line in(folder/'stdout.log').read_text(encoding='utf8').splitlines()if line.startswith('REG08 ')]
 ops=['ready']+(['http']if group.startswith('http')else['documents','events']if group=='document-consumer-synthetic'else['switch-compat','events']if group=='compatibility11'else['events'])+['close']
 assert len(packets)==len(ops),'REG08_CLOSED_CHANNEL_TRANSCRIPT'
 nonce=packets[0]['_channel']['nonce'];receipts=[]
 for seq,(p,op)in enumerate(zip(packets,ops)):
  channel(p,nonce,seq,op,pid,mode,group,source,execution)
  receipts.append({'channel':p['_channel'],'payloadSHA256':hashlib.sha256(json.dumps(p,ensure_ascii=False,sort_keys=True).encode()).hexdigest()})
 assert load(folder/'CHANNEL-RECEIPTS.json')==receipts,'REG08_OBSERVER_FIXTURE_CHANNEL_EQUALITY'
 assert load(folder/'READY.json')==packets[0],'REG08_ACTUAL_READY_PACKET'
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
