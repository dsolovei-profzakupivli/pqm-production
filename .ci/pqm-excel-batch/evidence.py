"""Validate saved evidence before acceptance; no application/runtime operations."""
from pathlib import Path
import types,posixpath,hashlib,io,json,os,re,struct,zipfile,zlib,math
from xml.etree import ElementTree as ET
HERE=Path(__file__).resolve().parent
GROUPS=('accessor49','excel57','independent7','parallel2')
IMAGE_COMMANDS=set(GROUPS)|{'runtime','native','sql','amcu','contrast','oauth','daily','delivered'}
def need(ok,message):
 if not ok:raise ValueError(message)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def nonempty(value):return isinstance(value,str)and bool(value.strip())
def load(path):
 raw=path.read_bytes();need(bool(raw),'empty evidence: '+str(path));return json.loads(raw)
def policies(environment):
 pins=load(HERE/'pins.json')
 for name,key in [('catalog.json','catalogSHA256'),('mandatory-evidence.json','mandatoryEvidenceSHA256'),('execution-contract.json','executionContractSHA256')]:need(sha((HERE/name).read_bytes())==pins[key],'policy SHA256 mismatch: '+name)
 return pins,load(HERE/'catalog.json')['environments'][environment],load(HERE/'mandatory-evidence.json')[environment]
def provenance(environment,product,kind,root,command=None):
 p={'commandName':command,'environment':environment,'testedCandidateSHA':os.environ.get('PQM_TESTED_SHA'),'productTree':product['tree'],'CIOnlyHead':os.environ.get('GITHUB_SHA'),'imageID':os.environ.get('PQM_IMAGE_ID')if kind=='container'else None,'executionID':os.environ.get('PQM_EXECUTION_ID'),'kind':kind,'manifestSHA256':product['manifestSHA256'],'catalogSHA256':load(HERE/'pins.json')['catalogSHA256'],'sourceRoot':str(root)}
 check_provenance(p,environment);return p
def check_provenance(p,environment,anchor=None,execution=None,kind=None):
 pins,_,_=policies(environment);expected=pins['environments'][environment]
 need(isinstance(p,dict),'missing execution provenance')
 need(p.get('environment')==environment and p.get('productTree')==expected['tree'],'wrong environment/product tree provenance')
 for key in ['testedCandidateSHA','CIOnlyHead']:need(isinstance(p.get(key),str)and re.fullmatch('[0-9a-f]{40}',p[key]),'invalid provenance '+key)
 need(nonempty(p.get('commandName')),'missing command provenance name')
 need(nonempty(p.get('executionID'))and p.get('kind')in ['container','host'],'missing execution ID/kind')
 need(p.get('manifestSHA256')==expected['manifestSHA256']and p.get('catalogSHA256')==pins['catalogSHA256'],'wrong provenance input identity')
 need(nonempty(p.get('sourceRoot')),'missing source root')
 if p['kind']=='container':need(isinstance(p.get('imageID'),str)and re.fullmatch('sha256:[0-9a-f]{64}',p['imageID'])and p['sourceRoot']=='/app','wrong container image/root provenance')
 else:need(p.get('imageID')is None,'host evidence claims container execution')
 if kind:need(p['kind']==kind,'wrong execution runtime kind')
 if anchor:
  need(all(p[k]==anchor[k]for k in ['environment','testedCandidateSHA','productTree','CIOnlyHead']),'provenance does not belong to actual checkout')
  if p['kind']=='container':need(p['imageID']==anchor['imageID'],'provenance belongs to another image')
  else:need(p['sourceRoot']==anchor['checkout'],'host provenance belongs to another checkout')
 if execution:need(p==execution['provenance'],'result/command execution provenance conflict')
 return p
def exact_records(rows,expected,id_key,status_key):
 need(isinstance(rows,list)and bool(rows),'empty or malformed result set')
 need(all(isinstance(r,dict)and isinstance(r.get(id_key),str)for r in rows),'malformed result record')
 ids=[r[id_key]for r in rows];need(len(ids)==len(set(ids)),'duplicate result ID')
 need(set(ids)==set(expected),'unknown/missing canonical IDs: '+str(sorted(set(ids)^set(expected))))
 need(all(r.get(status_key)=='PASS'for r in rows),'non-PASS individual result')
 return ids
def coverage(groups,environment='sandbox',anchor=None,executions=None):
 _,catalog,_=policies(environment);sets={};total=0
 need(set(groups)==set(GROUPS),'addressed group inventory mismatch')
 for name in GROUPS:
  value=groups[name];expected=catalog['groups'][name];pairs={(r['id'],r['canonicalID'])for r in expected}
  ids=exact_records(value.get('tests'),[r['canonicalID']for r in expected],'canonicalID','status')
  need({(r.get('id'),r['canonicalID'])for r in value['tests']}==pairs,'actual test ID/canonical ID substitution')
  need(value.get('expectedExecutions')==len(expected)and value.get('error')is None and value.get('assertionsEdited')is False and value.get('onlySyntheticData')is True,'addressed result summary conflicts: '+name)
  need(value.get('provenance',{}).get('commandName')==name,'addressed command provenance conflicts')
  need(value.get('status')=='PASS'and type(value.get('exitCode'))is int and value['exitCode']==0,'failed/incomplete '+name)
  need(value.get('environment')==environment and value.get('productTree')==policies(environment)[0]['environments'][environment]['tree']and value.get('group')==name,'result belongs to another environment/tree/group')
  check_provenance(value.get('provenance'),environment,anchor,(executions or{}).get(name),'container')
  if anchor:need(value.get('python')==anchor['python']and value.get('sqlite')==anchor['sqlite']and value.get('platform')=='linux','result/runtime versions conflict')
  sets[name]=set(ids);total+=len(value['tests'])
 overlap=sets['accessor49']&sets['excel57'];unique=set().union(*sets.values())
 need(len(overlap)==36 and len(unique)==79 and total==115,'verified coverage overlap changed')
 return {'executions':total,'sharedAccessorIDs':sorted(overlap),'uniqueAddressedScenarios':len(unique),'groupIDs':{k:sorted(v)for k,v in sets.items()}}
def png(raw):
 need(raw.startswith(b'\x89PNG\r\n\x1a\n'),'invalid PNG screenshot');pos=8;first=True;end=False;pixels=[]
 while pos<len(raw):
  need(pos+12<=len(raw),'truncated PNG');n=struct.unpack('>I',raw[pos:pos+4])[0];kind=raw[pos+4:pos+8];data=raw[pos+8:pos+8+n];need(pos+12+n<=len(raw),'truncated PNG chunk');crc=struct.unpack('>I',raw[pos+8+n:pos+12+n])[0];need(zlib.crc32(kind+data)&0xffffffff==crc,'PNG CRC mismatch')
  if first:need(kind==b'IHDR'and len(data)==13 and all(struct.unpack('>II',data[:8])),'invalid PNG dimensions');first=False
  if kind==b'IDAT':pixels.append(data)
  pos+=12+n
  if kind==b'IEND':need(not data and pos==len(raw),'invalid PNG end');end=True;break
 need(end and pixels and bool(zlib.decompress(b''.join(pixels))),'missing PNG end/image data')
def xml_parts(raw):
 with zipfile.ZipFile(io.BytesIO(raw))as z:
  need(z.testzip()is None,'invalid ZIP CRC');names=z.namelist();need(len(names)==len(set(names)),'duplicate ZIP member')
  parts={n:z.read(n)for n in names if n.endswith(('.xml','.rels'))};need(bool(parts),'empty XML parts')
  for data in parts.values():ET.fromstring(data)
  return parts
def validate_browser(value,catalog):
 ids=exact_records(value.get('checks'),catalog['browserIDs'],'check','result');passed=sum(r['result']=='PASS'for r in value['checks']);failed=sum(r['result']=='FAIL'for r in value['checks'])
 need(type(value.get('PASS'))is int and type(value.get('FAIL'))is int and value['PASS']==passed and value['FAIL']==failed,'browser counters contradict records')
 need(value.get('pageErrors')==[]and value.get('positiveResponsesSynthesized')is False and value.get('externalRequests')==0,'browser execution error/response contract')
 return len(ids)
def validate_sql(out,value,catalog,environment,anchor,execution):
 need(value.get('status')=='PASS'and value.get('onlySyntheticData')is True and not value.get('error'),'SQL status/scope/error conflict');check_provenance(value.get('provenance'),environment,anchor,execution,'container')
 need(value.get('python')==anchor['python']and value.get('sqlite')==anchor['sqlite'],'SQL runtime versions conflict')
 exact_records(value.get('criteria'),catalog['SQLCriteriaIDs'],'id','status')
 criteria={r['id']:r for r in value['criteria']};need(criteria['deadline-120-interval-10000'].get('seconds')==120 and criteria['deadline-120-interval-10000'].get('interval')==10000,'SQL deadline proof missing')
 need(criteria['service-write-required-single-validation'].get('observedGlobalPrimary')==1,'required service validation proof missing')
 codes=criteria['literal-identifiers-leading-zeroes'].get('codes');need(isinstance(codes,list)and {'00135390','0012345678','DE-0009'}<=set(codes),'literal identifiers proof missing')
 diagnostics=load(out/'sql/diagnostics.json');check_provenance(diagnostics.get('provenance'),environment,anchor,execution,'container')
 need(diagnostics.get('schema')==1 and diagnostics.get('observationOnly')is True and isinstance(diagnostics.get('events'),list),'SQL diagnostics absent/malformed')
 from sql_observer import card_criterion
 cold=[e for e in diagnostics['events']if e.get('phase')=='cold-card'];analysis=card_criterion(cold)
 need(bool(cold)and analysis['allowed']and criteria['cold-card-no-global-classification-ranking'].get('analysis')==analysis,'cold card actual scope/counters conflict')
 need(value.get('sqliteSourceID')==anchor['sqliteSourceID']and isinstance(value.get('indexes'),dict),'SQLite/index evidence missing/conflicting')
 for table,index in [('submissions','ix_submissions_supplier'),('qualifications','sqlite_autoindex_qualifications_1')]:need(any(isinstance(r,list)and len(r)>1 and r[1]==index for r in value['indexes'].get(table,[])),'required index evidence missing: '+index)
 events=load(out/'sql/admission-evidence.json');need(isinstance(events.get('oracle'),list)and events['oracle']and isinstance(events.get('candidate'),list),'admission evidence empty')
 canonical=lambda rows:sorted(json.dumps(r,sort_keys=True,ensure_ascii=False)for r in rows)
 need(canonical(events['oracle'])==canonical(events['candidate']),'admission provenance differs')
 need(all(isinstance(r.get('supplier_code'),str)and r.get('event_type')=='admission'and nonempty(r.get('source_submission_id'))for r in events['candidate']),'malformed admission provenance')
 rows=load(out/'sql/exports-and-sql.json');need(isinstance(rows,list)and len(rows)==len(catalog['SQLModes'])and{r.get('mode')for r in rows}==set(catalog['SQLModes']),'missing/duplicate SQL export mode')
 for r in rows:
  mode=r['mode'];need(isinstance(r.get('rows'),list)and bool(r['rows'])and r['rows']==r.get('oracleRows'),'ordered rows missing/different: '+mode)
  need(r.get('globalPrimary')==0,'warm global validation: '+mode)
  actual=[v for v in diagnostics['events']if v.get('phase')==mode+'-candidate'];observed=sum(v.get('kind')=='function-call'and v.get('function')=='_primary_records'and v.get('scope')is None for v in actual)
  need(bool(actual)and observed==r['globalPrimary'],'SQL warm actual counters conflict: '+mode)
  policy=execution_contract();options=exporter_options(environment,mode)
  need(r.get('serialization')==options and r.get('parameters')==policy['SQLModes'][mode],'SQL mode/serialization context conflict: '+mode)
  need(r.get('executionID')==execution['provenance']['executionID'],'SQL mode execution conflict: '+mode)
  texts=r.get('SQL');need(isinstance(texts,list)and bool(texts)and all(nonempty(q)for q in texts),'missing actual SQL texts: '+mode)
  query=policy['supplierSQL'];pattern=re.escape(query['prefix'])+r"'(?:[^']|'')*'(?:,'(?:[^']|'')*')*"+re.escape(query['suffix'])
  positions=[i for i,q in enumerate(texts)if re.fullmatch(pattern,q)]
  need(bool(positions),'missing canonical supplier-first SQL text: '+mode)
  bindings=r.get('planBindings');need(isinstance(bindings,list)and len(bindings)==len(positions),'missing mode-specific SQL bindings: '+mode)
  need([b.get('traceIndex')for b in bindings]==positions,'SQL trace/plan indices conflict: '+mode)
  plans=r.get('plans');need(isinstance(plans,list)and plans==[b.get('plan')for b in bindings],'SQL plans/bindings conflict: '+mode)
  criterion=criteria['supplier-first-qualification-pk-'+mode]
  need(criterion.get('plans')==plans and criterion.get('bindings')==bindings,'SQL criterion/plan binding conflict: '+mode)
  for b in bindings:
   q=texts[b['traceIndex']];need(b.get('mode')==mode and b.get('parameters')==r['parameters']and b.get('executionID')==r['executionID']and b.get('sql')==q and b.get('sqlSHA256')==sha(q.encode())and b.get('explainSQL')=='EXPLAIN QUERY PLAN '+q,'SQL text/plan/mode identity conflict: '+mode)
  for plan in plans:need(isinstance(plan,list)and bool(plan)and'SEARCH s USING INDEX ix_submissions_supplier'in plan[0][3]and any('SEARCH q USING INDEX sqlite_autoindex_qualifications_1 (id=?)'in v[3]for v in plan[1:]),'wrong SQL plan: '+mode)
  parts={}
  for variant in ['oracle','candidate']:
   parts[variant]=xml_parts((out/'sql'/f'{mode}-{variant}.xlsx').read_bytes());need(set(parts[variant])==set(catalog['SQLXMLParts']),'incomplete XML/.rels set: '+mode)
  need(parts['oracle']==parts['candidate'],'actual workbook XML differs: '+mode)
  hashes={n:sha(v)for n,v in parts['candidate'].items()};need(hashes==r.get('XMLParts')==r.get('oracleXMLParts'),'workbook/hash record conflict: '+mode)
  need(all(isinstance(v,dict)and isinstance(v.get('values'),list)and len(v['values'])==len(options['headers'])and isinstance(v['values'][0],str)and bool(v['values'][0])for v in r['rows']),'malformed serialized export record: '+mode)
  # Reuse exact accepted exporter with preserve_order=True. Never sort records
  # to fit the workbook: compare every physical cell and structure in order.
  reference=exporter_reference();expected=xml_parts(reference.workbook(r['rows'],**dict(options,preserve_order=True)))
  need(parts['candidate']['xl/worksheets/sheet1.xml']==expected['xl/worksheets/sheet1.xml'],'ordered records / physical workbook cells conflict: '+mode)
  need(parts['candidate']==expected,'exporter serialization/styles/relationships conflict: '+mode)
  # Separate check of the existing public exporter order. This never repairs
  # or reorders the records used in the physical-order comparison above.
  need(parts['candidate']==xml_parts(reference.workbook(r['rows'],**options)),'public exporter order conflict: '+mode)
 return len(rows)
def validate_bundle(out,environment,gate_parser):
 pins,catalog,inventory=policies(environment);missing=[n for n in inventory['mandatoryFiles']if not(out/n).is_file()or(out/n).stat().st_size==0];need(not missing,'missing/empty mandatory evidence: '+', '.join(missing))
 before=load(out/'identity-before/checkout.json');after=load(out/'identity-after/checkout.json');expected=pins['environments'][environment]
 need(before==after,'before/after checkout identity conflict');need(before.get('environment')==environment and before.get('testedProductTree')==expected['tree']and before.get('files')==expected['files']and before.get('trackedBytesModesVerified')is True,'actual checkout evidence wrong')
 for key in ['testedCandidateSHA','CIOnlyHead']:need(isinstance(before.get(key),str)and re.fullmatch('[0-9a-f]{40}',before[key]),'missing checkout '+key)
 need(nonempty(before.get('checkout'))and isinstance(before.get('parents'),list)and all(re.fullmatch('[0-9a-f]{40}',v)for v in before['parents']),'checkout path/ancestry missing')
 need(before['testedCandidateSHA']==os.environ.get('PQM_TESTED_SHA')and before['CIOnlyHead']==os.environ.get('GITHUB_SHA'),'evidence differs from current CI bindings')
 image=(out/'image-id.txt').read_text().strip();need(re.fullmatch('sha256:[0-9a-f]{64}',image),'invalid image ID');inspect=load(out/'image-inspect.json');need(isinstance(inspect,list)and len(inspect)==1 and inspect[0].get('Id')==image and'pqm-ci:tested'in inspect[0].get('RepoTags',[]),'image inspect/ID conflict')
 runtime=load(out/'image-runtime.json');need(runtime.get('productTree')==expected['tree']and runtime.get('CIOnlyMaterialInImage')is False,'wrong image source proof')
 for field in ['python','sqlite','sqliteSourceID','node']:need(nonempty(runtime.get(field)),'runtime field absent: '+field)
 need(runtime.get('platform')=='linux'and isinstance(runtime.get('pip'),list)and bool(runtime['pip']),'runtime evidence incomplete')
 manifest=load(HERE/'manifests'/f'{environment}.json');need(runtime.get('EDSLockSHA256')==manifest['files']['tools/prozorro_eds_adapter/pnpm-lock.yaml']['sha256'],'runtime EDS lock conflict')
 anchor={'environment':environment,'testedCandidateSHA':before['testedCandidateSHA'],'productTree':expected['tree'],'CIOnlyHead':before['CIOnlyHead'],'checkout':before['checkout'],'imageID':image,'python':runtime['python'],'sqlite':runtime['sqlite'],'sqliteSourceID':runtime['sqliteSourceID']};executions={}
 for command in inventory['commands']:
  state=load(out/'exits'/f'{command}.json');need(type(state.get('exitCode'))is int and state['exitCode']==0 and state.get('error')is None,'actual command failed: '+command)
  need(isinstance(state.get('command'),list)and state['command']and all(nonempty(v)for v in state['command'])and isinstance(state.get('seconds'),(int,float))and math.isfinite(state['seconds'])and state['seconds']>=0,'corrupt exit record: '+command)
  validate_command(state,command,environment,anchor,out)
  kind='container'if command in IMAGE_COMMANDS else'host';check_provenance(state.get('provenance'),environment,anchor,kind=kind)
  if kind=='container':need(state.get('observedImageID')==image==state.get('imageIDAfter'),'actual command image conflict: '+command)
  else:need(state.get('observedImageID')is None and state.get('imageIDAfter')is None,'host command claims container image: '+command)
  attestation=load(out/'attestations'/f'{command}.json');need(attestation.get('provenance')==state['provenance']and isinstance(attestation.get('files'),dict)and command+'.log'in attestation['files'],'command attestation missing: '+command)
  for name,x in attestation['files'].items():
   path=out/name;need(path.resolve().is_relative_to(out.resolve())and path.is_file(),'attested path missing/outside evidence');raw=path.read_bytes();need(len(raw)==x['bytes']and sha(raw)==x['sha256'],'attested file changed: '+name)
  required_outputs=[command+'.log']
  if command in GROUPS or command in ['sql','browser41']:required_outputs.append(command+'/results.json')
  if command=='runtime':required_outputs.append('image-runtime.json')
  if command=='native'and environment=='sandbox':required_outputs.append('historical-delivery.json')
  if command=='build':required_outputs+=['image-id.txt','image-inspect.json']
  if command=='browser-setup':required_outputs+=['browser-node-runtime.json','browser-python-runtime.json','browser-python-packages.txt','chromium-version.txt']
  if command=='sql':required_outputs+=['sql/admission-evidence.json','sql/exports-and-sql.json','sql/diagnostics.json']+['sql/'+mode+'-'+v+'.xlsx'for mode in catalog['SQLModes']for v in ['oracle','candidate']]
  if command=='documents':required_outputs +=[n for n in inventory['mandatoryFiles']if n.startswith('native-artifacts/pqm-production-v329-browser/')]
  need(set(required_outputs)<=set(attestation['files']),'producer outputs not linked to command: '+command)
  executions[command]=state
 need(len({v['provenance']['executionID']for v in executions.values()})==len(executions),'conflicting/reused command execution identities')
 check_provenance(runtime.get('provenance'),environment,anchor,executions['runtime'],'container')
 validate_runtime_log(out,runtime)
 if environment=='sandbox':
  delivery=load(out/'historical-delivery.json');check_provenance(delivery.get('provenance'),environment,anchor,executions['native'],'container')
  from historical_store import OID,SHA,INPUTS
  need(delivery.get('status')=='PASS'and delivery.get('blob')==OID and delivery.get('sha256')==SHA and delivery.get('objects')==len(INPUTS) and delivery.get('blobs')==INPUTS and delivery.get('alternates')is False and delivery.get('GitFallbackIsolated')is True,'historical store delivery conflict')
  need(isinstance(delivery.get('lookups'),list)and delivery.get('lookupsVerified')==len(delivery['lookups'])and any(v.get('oid')==OID and v.get('sha256')==SHA for v in delivery['lookups']),'historical resolver lookups absent')
  need(log_json(out/'native.log','HISTORICAL_DELIVERY=')==delivery,'historical delivery log conflict')
 native=gate_parser(environment,(out/'native.log').read_text(errors='strict'),executions['native']['exitCode']);proof=load(out/'native-gate-proof.json');need({k:v for k,v in proof.items()if k!='provenance'}==native,'native Gate proof/log conflict');need(proof.get('provenance')==executions['native']['provenance'],'native Gate provenance conflict')
 browser=load(out/'browser41/results.json');browser_count=validate_browser(browser,catalog)
 for name in inventory['browserScreenshots']:png((out/name).read_bytes());need(name in load(out/'attestations/browser41.json')['files'],'screenshot execution attestation missing')
 node=load(out/'browser-node-runtime.json');py=load(out/'browser-python-runtime.json');need(node.get('playwright')=='1.62.1'and nonempty(node.get('node'))and re.match(r'^v20(?:\.|-)',node['node'])and nonempty(node.get('chromium'))and py.get('playwright')=='1.61.0'and nonempty(py.get('python'))and nonempty(py.get('sqlite')),'pinned browser runtime evidence wrong')
 need('Chromium'in(out/'chromium-version.txt').read_text()and'playwright==1.61.0'in(out/'browser-python-packages.txt').read_text(),'browser version/package evidence missing')
 groups={g:load(out/g/'results.json')for g in GROUPS};covered=coverage(groups,environment,anchor,executions)
 validate_result_logs(out,environment,groups,browser)
 sql_value=load(out/'sql/results.json');sql_count=validate_sql(out,sql_value,catalog,environment,anchor,executions['sql'])
 need(log_json(out/'sql.log','SQL_PREFLIGHT_RESULT=')==sql_value,'SQL log/results content conflict')
 if environment=='production':
  log=(out/'classification.log').read_text();required=['PASS protocol card key and Registry exact IDs light','PASS protocol card key and Registry exact IDs dark','PASS Registry type, persist on reload, shared cohort after manual decision, history, cancel','PASS Bulk preview, apply, confirmed cancellation and browser page errors']
  need(all(v in log.splitlines()for v in required),'native classification markers missing')
  need('AMCU polling smoke: PASS'in(out/'amcu.log').read_text()and'Sandbox contrast PASS'in(out/'contrast.log').read_text(),'native smoke markers missing')
  for name in ['oauth','delivered']:
   text=(out/(name+'.log')).read_text();need(re.search(r'^OK\s*$',text,re.M)and not re.search(r'^FAILED(?:\s|$)',text,re.M),'native unittest footer missing/conflicting: '+name)
  for name in ['documents','daily']:
   text=(out/(name+'.log')).read_text();failures=re.findall(r'^# fail (\d+)\s*$',text,re.M);need(failures and all(v=='0'for v in failures)and not re.search(r'^not ok \d+\b',text,re.M),'native TAP footer missing/conflicting: '+name)
  prefix=out/'native-artifacts/pqm-production-v329-browser';checks=load(prefix/'checks.json');need(isinstance(checks,list)and len(checks)>=41 and all(v.get('status')=='PASS'and nonempty(v.get('check'))and not v.get('errors')for v in checks)and len({v['check']for v in checks})==len(checks),'native documents individual results missing/failed');summary=load(prefix/'summary.json');need(summary.get('PASS')==len(checks)and summary.get('FAIL')==0 and summary.get('workingDBsUsed')is False and summary.get('GoogleOperations')==0 and summary.get('SandboxRestrictionsEnabled')is False,'native documents counters/scope conflict')
  for path in prefix.glob('*.png'):png(path.read_bytes())
  for path in prefix.glob('*.xlsx'):xml_parts(path.read_bytes())
 return {'status':'PASS','mandatoryFilesVerified':len(inventory['mandatoryFiles']),'coverage':covered,'browserRecordsVerified':browser_count,'SQLModesVerified':sql_count,'anchor':anchor}
def execution_contract():
 raw=(HERE/'execution-contract.json').read_bytes();need(sha(raw)==load(HERE/'pins.json')['executionContractSHA256'],'execution contract SHA256 mismatch');return json.loads(raw)
def exporter_options(environment,mode):
 return execution_contract()['exporter']['options'][environment][mode]
def exporter_reference():
 expected=execution_contract()['exporter'];raw=(HERE/expected['source']).read_bytes();need(sha(raw)==expected['sourceSHA256'],'canonical exporter reference SHA256 mismatch')
 for env in ['sandbox','production']:need(load(HERE/'manifests'/f'{env}.json')['files']['supplier_xlsx.py']['sha256']==sha(raw),'exporter/product manifest conflict')
 module=types.ModuleType('pinned_canonical_xlsx_reference');exec(compile(raw,'<exact canonical supplier_xlsx>','exec'),module.__dict__);return module
def command_environment_keys():return ['PQM_TARGET','PQM_TESTED_SHA','PQM_TESTED_TREE','GITHUB_SHA','PQM_PRODUCT_ROOT','PQM_SERVICE_ROOT','PQM_GATE_EVIDENCE','PQM_PYTHON','PQM_TEST_SERVER_PYTHON','NODE_PATH','RUNNER_TEMP','GITHUB_WORKSPACE','PQM_CLASSIFICATION_TEST_ENVIRONMENT','PQM_EXECUTION_ID','PQM_IMAGE_ID']
def command_values(out,environment,anchor):
 root=anchor['checkout'];join=posixpath.join if root.startswith('/')else lambda *x:str(Path(x[0]).joinpath(*x[1:]));parent=posixpath.dirname(root)if root.startswith('/')else str(Path(root).parent);evidence=str(out.resolve());temp=str(out.resolve().parent)
 return {'CHECKOUT':root,'SERVICE':join(parent,'service','.ci','pqm-excel-batch'),'EVIDENCE':evidence,'ENV':environment,'IMAGE':anchor['imageID'],'PYTHON':str(Path(temp)/'pqm-classification-python/bin/python'),'TEMP':temp,'WORKSPACE':parent}
def expected_command(name,environment,anchor,out):
 template=execution_contract()['commands'][environment][name]['argv'];values=command_values(out,environment,anchor);return [v.format_map(values)for v in template]
def expected_environment(name,environment,anchor,out,provenance):
 v=command_values(out,environment,anchor)
 return {'PQM_TARGET':environment,'PQM_TESTED_SHA':anchor['testedCandidateSHA'],'PQM_TESTED_TREE':anchor['productTree'],'GITHUB_SHA':anchor['CIOnlyHead'],'PQM_PRODUCT_ROOT':v['CHECKOUT'],'PQM_SERVICE_ROOT':v['SERVICE'],'PQM_GATE_EVIDENCE':v['EVIDENCE'],'PQM_PYTHON':v['PYTHON'],'PQM_TEST_SERVER_PYTHON':v['PYTHON'],'NODE_PATH':str(Path(v['TEMP'])/'pqm-documents-playwright/node_modules'),'RUNNER_TEMP':v['TEMP'],'GITHUB_WORKSPACE':v['WORKSPACE'],'PQM_CLASSIFICATION_TEST_ENVIRONMENT':environment,'PQM_EXECUTION_ID':provenance['executionID'],'PQM_IMAGE_ID':provenance.get('imageID')or''}
def validate_command(state,name,environment,anchor,out):
 need(state.get('name')==name and state.get('provenance',{}).get('commandName')==name,'command name/provenance identity conflict: '+name)
 need(state.get('workingDirectory')==anchor['checkout'],'command checkout/cwd conflict: '+name)
 need(state.get('command')==expected_command(name,environment,anchor,out),'command argv contract conflict: '+name)
 need(state.get('environmentBindings')==expected_environment(name,environment,anchor,out,state['provenance']),'command environment/provenance conflict: '+name)
def log_json(path,prefix='',keys=None):
 values=[]
 for line in path.read_text(encoding='utf-8').splitlines():
  if prefix and not line.startswith(prefix):continue
  try:v=json.loads(line[len(prefix):])
  except ValueError:continue
  if isinstance(v,dict)and(keys is None or set(keys)<=set(v)):values.append(v)
 need(len(values)==1,'missing/ambiguous result log JSON: '+str(path));return values[0]
def validate_result_logs(out,environment,groups,browser):
 for name in ['accessor49','excel57','independent7']:
  text=(out/(name+'.log')).read_text(encoding='utf-8');rows=groups[name]['tests'];counts=re.findall(r'^Ran (\d+) tests? in [^\r\n]+$',text,re.M)
  need(counts==[str(len(rows))]and re.search(r'^OK\s*$',text,re.M)and not re.search(r'^FAILED(?:\s|$)',text,re.M),'unittest log/results summary conflict: '+name)
  need(all('('+r['id']+')'in text for r in rows),'unittest log/result test ID conflict: '+name)
 value=load(out/'parallel2'/f'{environment}-parallel-exports.json');need(isinstance(value,list)and len(value)==2,'parallel raw evidence missing')
 need({v.get('externalBEGIN')for v in value}=={False,True}and all(v.get('PASS')is True and v.get('simultaneousExportOwners')==2 and v.get('businessOutput')=='CONTROL_FLOW_ONLY'for v in value),'parallel raw/claimed result conflict')
 need(log_json(out/'parallel2.log',keys=['PASS'])=={'PASS':len(value)},'parallel log/results conflict')
 need(log_json(out/'browser41.log',keys=['PASS','FAIL'])=={'PASS':browser['PASS'],'FAIL':browser['FAIL']},'browser log/results counters conflict')

def validate_runtime_log(out,runtime):
 need(log_json(out/'runtime.log','RUNTIME_FACTS=')==runtime,'runtime stdout/structured facts conflict')
 return runtime
