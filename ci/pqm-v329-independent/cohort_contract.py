"""CI-owned business cohort contract. Real HTTP only; no product clock hooks."""
import base64,hashlib,json,math,time,urllib.parse,urllib.request
from datetime import datetime,date,timedelta,timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ZONE=ZoneInfo('Europe/Kyiv')
PROFILE_PATH=Path(__file__).with_name('profile-c-matrix-v1.json')
PROFILE_SHA256='264921592bfc935a9deac9a576a4d55a902b14d2121cbb7e72def2bba5ab5822'
if hashlib.sha256(PROFILE_PATH.read_bytes()).hexdigest()!=PROFILE_SHA256:raise RuntimeError('Approved C matrix pin mismatch')
SPEC=json.loads(PROFILE_PATH.read_bytes())
def approved_matrix(count):return SPEC['profiles'][str(count)]
class CohortError(RuntimeError):pass
def require(value,message):
 if not value:raise CohortError(message)
def canonical(value):return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()
def digest(ids):
 require(len(ids)==len(set(ids)),'Duplicate IDs');return hashlib.sha256(canonical(sorted(ids))).hexdigest()
def now_utc():return datetime.now(timezone.utc)
def protocol_period(day):
 end=day-timedelta(days=1);start=end
 while start.weekday()>=5:start-=timedelta(days=1)
 return start.isoformat(),end.isoformat()
def make_context(now=None,minimum_remaining_seconds=10800):
 now=now or now_utc();require(now.tzinfo is not None,'Naive clock');local=now.astimezone(ZONE);day=local.date()
 remaining=(datetime.combine(day+timedelta(days=1),datetime.min.time(),ZONE).astimezone(timezone.utc)-now.astimezone(timezone.utc)).total_seconds()
 require(remaining>=minimum_remaining_seconds,'BLOCKED: insufficient time before Kyiv midnight for unchanged 180-minute job')
 start,end=protocol_period(day)
 c=dict(schema=2,timezone='Europe/Kyiv',businessDay=day.isoformat(),protocolFrom=start,protocolTo=end,currentFrom=day.isoformat(),statisticsFrom=start,statisticsTo=day.isoformat(),capturedUTC=now.astimezone(timezone.utc).isoformat(),protocolStamp=datetime.combine(date.fromisoformat(start),datetime.min.time(),ZONE).isoformat(),currentStamp=datetime.combine(day,datetime.min.time(),ZONE).isoformat(),profile='approved-diverse-resource-c-v1',matrixSHA256=PROFILE_SHA256,approvalMatrixSHA256=SPEC['approvalMatrixSHA256'],moduleScope=dict(frameworks=2,workQueueTasks=2,nazk=4,amcu=4,officers=2,categories=2,operationalTasks=4,scalability='MINIMAL_FUNCTIONAL_GROUPS_NOT_5000_ROW_MODULE_SCALABILITY'))
 c['contextSHA256']=hashlib.sha256(canonical(c)).hexdigest();return c
def validate_context(c):
 require(hashlib.sha256(PROFILE_PATH.read_bytes()).hexdigest()==PROFILE_SHA256,'Approved matrix changed');require(isinstance(c,dict),'Missing context');data={k:v for k,v in c.items()if k!='contextSHA256'}
 require(hashlib.sha256(canonical(data)).hexdigest()==c.get('contextSHA256'),'Context digest mismatch')
 captured=datetime.fromisoformat(c['capturedUTC']);expected=make_context(captured,0)
 require(c==expected,'Unsupported or inconsistent context');return c
def load_context(path):return validate_context(json.loads(Path(path).read_bytes()))
def save_context(c,path):Path(path).write_bytes(canonical(validate_context(c)))
def seed_rows(c,count):
 validate_context(c);require(count in (40,5000),'Unsupported load point');rows=[]
 for n in range(count):
  f=SPEC['frameworks'][(n//4)%2];o=SPEC['officers'][(n//8)%2];g=SPEC['groups'][n%4];review=SPEC['officers'][1-(n//8)%2]['full_name']if g['reviewed']else''
  rows.append(dict(n=n,id=f'startup-{n:03d}'if n<40 else f'startup-{n:05d}',supplier_code=str(70000000+n),status=g['official'],local_decision=g['decision'],protocol_officer=o['full_name'],review_officer=review,framework_id=f['id'],category=f['category'],group=g['key'],period='protocol'if n<count//2 else'current',stamp=c['protocolStamp']if n<count//2 else c['currentStamp']))
 return rows
def expected(c,count):
 rows=seed_rows(c,count);result=dict(registry=[r['id']for r in rows],protocol=[r['id']for r in rows[:count//2]],current=[r['id']for r in rows[count//2:]if r['status']=='pending'],statuses={s:sum(r['status']==s for r in rows)for s in ['active','pending','unsuccessful']})
 for key in ['registry','protocol','current']:
  fixed=approved_matrix(count)['cohorts'][key];require(len(result[key])==fixed['count']and digest(result[key])==fixed['IDsSHA256'],'Approved expected IDs mismatch')
 return result

class ClockGuard:
 def __init__(self,c,now=None,tick=None):
  self.context=validate_context(c);self.wall=now or now_utc();self.tick=time.monotonic()if tick is None else tick;self.check(self.wall,self.tick)
 def check(self,now=None,tick=None):
  wall=now or now_utc();mono=time.monotonic()if tick is None else tick
  require(wall.tzinfo is not None,'Naive clock');require(wall.astimezone(ZONE).date().isoformat()==self.context['businessDay'],'BLOCKED: Kyiv day changed')
  require(mono>=self.tick and abs((wall-self.wall).total_seconds()-(mono-self.tick))<=2,'BLOCKED: native wall/monotonic clock jump')
  return wall.isoformat()
class API:
 def __init__(self,origin,authorization):
  parsed=urllib.parse.urlsplit(origin);require(parsed.scheme=='http'and parsed.hostname in ('127.0.0.1','localhost','::1'),'Loopback HTTP required');self.origin=origin;self.authorization=authorization;self.requests=[]
 def get(self,path):
  require(path.startswith('/api/')and not path.startswith('//'),'API path required')
  with urllib.request.urlopen(urllib.request.Request(self.origin+path,headers={'Authorization':self.authorization}),timeout=30)as r:
   raw=r.read();require(r.status==200,'API HTTP status');payload=json.loads(raw);self.requests.append(dict(path=path,status=r.status,bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest()));return payload
 def ids(self,path):
  ids=[];page=1
  while True:
   data=self.get(path+('&'if'?'in path else'?')+urllib.parse.urlencode(dict(size=100,page=page)))
   ids.extend(x['id']for x in data['items']);require(data['page']==page,'Unexpected API page')
   if page>=data['pages']:break
   page+=1;require(page<=501,'Unbounded pagination')
  require(len(ids)==data['total'],'Incomplete API cohort');return dict(total=len(ids),idsSHA256=digest(ids),firstIDs=sorted(ids)[:5])
def collect_api_cohorts(api,c,count):
 """Full scans only on disposable preflight, or AFTER all measured snapshots."""
 ClockGuard(c);e=expected(c,count);proof=dict(contextSHA256=c['contextSHA256'],records=count)
 queries=dict(registry='/api/applications',history='/api/application-history',protocol='/api/applications?'+urllib.parse.urlencode(dict(date_from=c['protocolFrom'],date_to=c['protocolTo'])),current='/api/applications?'+urllib.parse.urlencode(dict(date_from=c['currentFrom'],status='pending')))
 for key,path in queries.items():
  got=api.ids(path);want=e['registry']if key=='history'else e[key]
  require(got['total']==len(want)and got['idsSHA256']==digest(want),'Noncomparable '+key+' membership');proof[key]=got
 q=api.get('/api/uo-work-queue');summary=q['qualification_summary'];require(summary['from']==c['currentFrom']and summary['protocol']['from']==c['protocolFrom']and summary['protocol']['to']==c['protocolTo'],'Queue period mismatch')
 require(summary['total']==len(e['current'])and summary['protocol']['total']==len(e['protocol']),'Queue summary mismatch');require(q['total']==c['moduleScope']['workQueueTasks'],'Sparse task count changed')
 # Actual current marker predicate is a final-only API; baseline date/status drilldown above remains canonical.
 if summary.get('as_of'):
  asof=datetime.fromisoformat(summary['as_of']);require(asof.tzinfo is not None and asof.astimezone(ZONE).date().isoformat()==c['businessDay'],'Backend as_of day mismatch')
  exact=api.ids('/api/applications?'+urllib.parse.urlencode(dict(queue_current='1',queue_as_of=summary['as_of'],date_from=c['currentFrom'],status='pending')))
  require(exact['idsSHA256']==proof['current']['idsSHA256'],'Current card/drilldown mismatch')
 stats=api.get('/api/uo-work-queue?'+urllib.parse.urlencode(dict(summary='application-statistics',date_from=c['statisticsFrom'],date_to=c['statisticsTo'])))
 require(stats['totals']==dict(total=count,**e['statuses']),'Statistics cohort/status mismatch')
 progress=api.get('/api/uo-work-queue?'+urllib.parse.urlencode(dict(summary='review-progress',date_from=c['protocolFrom'],date_to=c['protocolTo'],group_by='protocol_officer')))
 require(sum(x['total']for x in progress['items'])==count//2,'Protocol review cohort empty/incomplete')
 require(sum(x['reviewed']for x in progress['items'])==3*count//8 and sum(x['pending']for x in progress['items'])==count//8,'Local reviewed/unreviewed API counters mismatch')
 frameworks=api.get('/api/framework-registry?page=1&size=10');refs=api.get('/api/reference-status');nazk=api.get('/api/nazk-registry?page=1&size=50');amcu=api.get('/api/amcu-registry?page=1&size=50')
 require(frameworks['total']==2 and nazk['total']==amcu['total']==refs['nazk']['row_count']==refs['amcu']['row_count']==4,'Sparse module contract changed')
 proof['richProfile']=collect_rich_cohorts(api,c,count,q,frameworks,nazk,amcu)
 proof.update(queue=dict(current=summary['total'],protocol=summary['protocol']['total'],currentFrom=summary['from'],asOf=summary.get('as_of'),taskTotal=q['total']),statistics=stats['totals'],progressTotal=sum(x['total']for x in progress['items']),sparseModuleScope=c['moduleScope'],requests=api.requests)
 return proof
def compare_cohorts(a,b):
 require(a['contextSHA256']==b['contextSHA256']and a['records']==b['records'],'Pair context/load mismatch')
 for key in ['registry','history','protocol','current']:
  require(a[key]['total']==b[key]['total']and a[key]['idsSHA256']==b[key]['idsSHA256'],'Pair '+key+' mismatch')
 require(a.get('richProfile')==b.get('richProfile'),'Pair rich profile mismatch')
 require(a['statistics']==b['statistics']and a['progressTotal']==b['progressTotal']and a['sparseModuleScope']==b['sparseModuleScope'],'Pair business/status mismatch');return True
def observe_response(response,origin,observed):
 if response.url.startswith(origin+'/api/')and response.status==200:
  try:
   relative=response.url.removeprefix(origin);path=relative.split('?',1)[0];payload=response.json()
   summary=urllib.parse.parse_qs(urllib.parse.urlsplit(relative).query).get('summary',[''])[0]
   key=path+(':'+summary if summary else'');observed[key]=payload
   observed[key+':query']=urllib.parse.parse_qs(urllib.parse.urlsplit(relative).query)
  except Exception:pass
def ready_module(page,module,c,count,observed):
 """Passive DOM/real-response checks; never route/fulfill or manufacture API rows."""
 e=expected(c,count)
 def received(path,predicate):
  deadline=time.monotonic()+30
  while time.monotonic()<deadline:
   payload=observed.get(path)
   if payload is not None and predicate(payload):return payload
   page.wait_for_timeout(25)
  raise CohortError('Incomplete actual response readiness: '+path)
 if module=='applications':
  page.wait_for_function("typeof rows!=='undefined'&&rows.length===Math.min(50,"+str(count)+")")
  received('/api/applications',lambda p:p.get('total')==count)
 elif module=='workQueue':
  page.wait_for_function('typeof renderedWorkQueue!=="undefined"&&renderedWorkQueue!==null&&!workQueueUnavailable')
  q=received('/api/uo-work-queue',lambda p:p.get('qualification_summary',{}).get('total')==len(e['current']))
  require(q['qualification_summary']['protocol']['total']==count//2,'Empty protocol UI')
  page.wait_for_function("document.getElementById('queueStatisticsFrom').value==='"+c['statisticsFrom']+"'&&document.getElementById('queueStatisticsTo').value==='"+c['statisticsTo']+"'")
  received('/api/uo-work-queue:application-statistics',lambda p:p.get('totals',{}).get('total')==count and observed.get('/api/uo-work-queue:application-statistics:query',{}).get('date_from')==[c['statisticsFrom']] and observed.get('/api/uo-work-queue:application-statistics:query',{}).get('date_to')==[c['statisticsTo']])
 elif module=='frameworks':
  page.wait_for_function("document.getElementById('frameworkAnalyticsView').textContent.includes('Synthetic framework')")
  received('/api/framework-registry',lambda p:p.get('total')==2)
 elif module=='references':
  page.wait_for_function("typeof referenceLoaded!=='undefined'&&referenceLoaded&&document.getElementById('refNazkStatus').textContent.trim().startsWith('4 ')&&document.getElementById('refNazkBody').querySelectorAll('tr').length===4")
  received('/api/nazk-registry',lambda p:p.get('total')==4)
 elif module=='history':
  page.wait_for_function("document.getElementById('historyTotal').textContent==='"+str(count)+"'")
  received('/api/application-history',lambda p:p.get('total')==count)
 require(page.evaluate('activeModule')==module,'Wrong active module')
 return dict(module=module,records=count,scope=c['contextSHA256'])
def apply_statistics_period(page,c):
 # Existing UI filters, no response substitution. Restore the same approved range
 # after F5 to avoid Jan1 excluding a previous-year protocol cohort.
 page.evaluate("c=>{document.getElementById('queueStatisticsFrom').value=c.statisticsFrom;document.getElementById('queueStatisticsTo').value=c.statisticsTo}",c)
 page.evaluate("document.getElementById('queueStatisticsFilters').requestSubmit()")
 page.wait_for_load_state('networkidle')

def collect_rich_cohorts(api,c,count,q,frameworks,nazk,amcu):
 """Compare real API business cohorts to the separately approved fixed matrix."""
 fixed=approved_matrix(count);cross=[]
 for cell in fixed['matrix']:
  params=dict(date_from=c['protocolFrom']if cell['period']=='protocol'else c['currentFrom'],date_to=c['protocolTo']if cell['period']=='protocol'else c['businessDay'],queue_card_category=cell['category'],protocol_card_officer_key='id:'+str(cell['protocolOfficerID']),status=cell['official'],protocol_decision=cell['localDecision']or'__empty__',review_officer=next(o['full_name']for o in SPEC['officers']if o['key']==cell['reviewOfficer'])if cell['reviewOfficer']else'Ще не розглянуто')
  # Legacy baseline does not expose the new unreviewed-label filter. The
  # shared native empty-decision predicate selects exactly G2 in both versions;
  # actual blank review ownership is also checked by the FK/row seed oracle.
  if cell['reviewOfficer']is None:params.pop('review_officer')
  got=api.ids('/api/applications?'+urllib.parse.urlencode(params));require(got['total']==cell['count']and got['idsSHA256']==cell['IDsSHA256'],'Actual approved cross-cell mismatch: '+str(params))
  cross.append(dict(key='/'.join(cell[k]for k in ['period','framework','protocolOfficer','group']),total=got['total'],idsSHA256=got['idsSHA256']))
 summary=q['qualification_summary'];cards={x['protocol_card_officer_key']:x['applications']for x in summary['officers']};cats={x['category']:x['applications']for x in summary['categories']}
 require(cards=={'id:'+str(o['id']):fixed['currentCards']['protocolOfficer'][o['key']]for o in SPEC['officers']},'Canonical current officer cards mismatch')
 require(cats==fixed['currentCards']['category'],'Framework/category current cards mismatch')
 require(summary['publication_control']==dict(admitted=count//8,rejected=count//8,awaiting_sync=count//4),'Official publication-control distinction lost')
 require(digest([x['framework_id']for x in frameworks['items']])==digest([f['id']for f in SPEC['frameworks']]),'Framework IDs mismatch')
 # These public directory APIs expose natural business keys rather than PKs.
 # The seed attestation independently proves their 1:1 mapping to durable/current IDs.
 require(digest([x['court_case_number']for x in nazk['items']])==digest([x['id']for x in SPEC['references']['nazk']]),'NAZK API natural-key projection mismatch')
 require(digest([x['decision_no']for x in amcu['items']])==digest([x['id']for x in SPEC['references']['amcu']]),'AMCU API natural-key projection mismatch')
 wq_expected={x['task_id']:x for x in SPEC['workQueueSources']};require(set(wq_expected)=={x['task_id']for x in q['items']},'Actionable Work Queue IDs mismatch')
 for item in q['items']:
  w=wq_expected[item['task_id']];officer=next(o for o in SPEC['officers']if o['key']==w['officer'])
  require(item['task_type']==w['type']and item['status']==w['status']and item['responsible_user']==officer['full_name'],'Work Queue source/owner mismatch')
 require(q['kpi']==dict(total=2,qualification=0,nazk=1,violation_report=1,other=0,waiting_response=0,overdue=0),'Work Queue vs operational counters conflated')
 op={};taskdata={}
 for group,number in [('active',3),('needs_action',2),('awaiting_response',1),('completed',1),('historical',1)]:
  payload=api.get('/api/operational-tasks?'+urllib.parse.urlencode(dict(status_group=group)));require(payload['total']==number,'Operational group mismatch '+group)
  wanted=[t['id']for t in SPEC['operationalTasks']if (t['status']!='completed'if group=='active'else t['status']in ('new','in_progress')if group=='needs_action'else t['status']=='awaiting_response'if group=='awaiting_response'else t['status']=='completed')]
  require(digest([x['id']for x in payload['items']])==digest(wanted),'Operational group ID mismatch');op[group]=dict(total=number,idsSHA256=digest(wanted))
 for t in SPEC['operationalTasks']:
  detail=api.get('/api/operational-tasks/'+t['id']);item=detail.get('item',detail);require(item['id']==t['id']and item['task_type']==t['type']and item['status']==t['status'],'Canonical task detail mismatch')
  require(str(item.get('assigned_officer_id'))==str(next(o['id']for o in SPEC['officers']if o['key']==t['officer'])),'Task officer FK projection mismatch')
  source=item.get('source_context',{});source=json.loads(source)if isinstance(source,str)else source
  require(source.get('source_type')==t['sourceType'],'Missing canonical source type')
  if t['type']=='nazk_check':require(source.get('nazk_check_id')==t['check'],'Missing canonical check ID')
  taskdata[t['id']]=dict(type=item['task_type'],status=item['status'],officer=item['assigned_officer_id'],source=source)
 credentials=base64.b64decode(api.authorization.split(' ',1)[1]).decode().split(':',1)
 roles=[]
 for o in SPEC['officers']:
  auth='Basic '+base64.b64encode((o['username']+':'+credentials[1]).encode()).decode();staff=API(api.origin,auth);me=staff.get('/api/auth/me')
  require(me['username']==o['username']and me['role']=='officer'and me['officer_id']==o['id'],'Actual officer identity/role mismatch')
  for permission in ['applications.read','work.read','frameworks.read','references.read','tasks.read','appeals.read']:require(me['permissions'].get(permission)is True,'Missing standard officer read permission')
  staff.get('/api/uo-work-queue');staff.get('/api/operational-tasks?status_group=active')
  roles.append(dict(username=me['username'],role=me['role'],officer_id=me['officer_id']))
 return dict(crossCells=cross,officerCards=cards,categoryCards=cats,publicationControl=summary['publication_control'],frameworkIDs=sorted(x['framework_id']for x in frameworks['items']),nazkAPIKeys=sorted(x['court_case_number']for x in nazk['items']),amcuAPIKeys=sorted(x['decision_no']for x in amcu['items']),workQueueIDs=sorted(wq_expected),operationalGroups=op,taskDetails=taskdata,roles=roles)

def preflight_extra_ui(page,c,count,observed):
 """Additional views outside resource windows; measured module cycle is unchanged."""
 def received(path,total,group=None):
  deadline=time.monotonic()+30
  while time.monotonic()<deadline:
   p=observed.get(path,{})
   if p.get('total')==total and (group is None or p.get('status_group')==group):return
   page.wait_for_timeout(25)
  raise CohortError('Incomplete extra UI response '+path+' '+str(observed.get(path)))
 page.locator('#referencesNav').click();page.wait_for_load_state('networkidle');ready_module(page,'references',c,count,observed)
 page.evaluate("setReferenceTab('amcu')");page.wait_for_function("document.getElementById('refAmcuBody').querySelectorAll('tr').length===4");page.wait_for_load_state('networkidle')
 received('/api/amcu-registry',4)
 page.locator('#operationalTasksNav').click();page.wait_for_function("document.getElementById('operationalTasksBody').querySelectorAll('tr').length===3");page.wait_for_load_state('networkidle')
 received('/api/operational-tasks',3,'active')
 page.locator('#operationalTaskStatus').select_option('completed');page.wait_for_load_state('networkidle')
 deadline=time.monotonic()+30
 while observed.get('/api/operational-tasks',{}).get('status_group')!='completed'and time.monotonic()<deadline:page.wait_for_timeout(25)
 require(observed.get('/api/operational-tasks',{}).get('total')==1 and observed['/api/operational-tasks']['status_group']=='completed','Operational completed UI missing')
 page.wait_for_function("document.getElementById('operationalTasksBody').querySelectorAll('tr').length===1")
 page.locator('#operationalTaskStatus').select_option('active');page.wait_for_load_state('networkidle');page.wait_for_function("document.getElementById('operationalTasksBody').querySelectorAll('tr').length===3")
 page.evaluate("setReferenceTab('nazk')");return dict(amcuRows=4,nazkRows=4,operationalActive=3,operationalCompleted=1)
