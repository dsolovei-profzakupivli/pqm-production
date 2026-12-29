"""Exact small current raw-officer consumers, stock HTTP and actual DB snapshots."""
import base64,hashlib,json,os
from pathlib import Path
IDS=['manual','empty','inherited','switch-reopen','clear-override','no-fallback','stale','viewer','anonymous','unknown-conflict']
def verify(d,mode):
 assert d['version']=='V333_RAW_OFFICER_CONSUMERS_V1'and d['mode']==mode and [r['id']for r in d['outcomes']]==IDS and all(r['outcome']=='PASS'for r in d['outcomes'])
 by={r['id']:r['details']for r in d['outcomes']}
 for key in ('manual','empty','inherited'):
  x=by[key];assert x['api']['protocol_officer_stored']==x['row']['protocolOfficerStored']==x['selected']and x['before']==x['after']and x['patches']==0
 assert by['manual']['selected']=='ТЕСТОВА УО 2'and by['empty']['selected']==by['inherited']['selected']==''and by['inherited']['api']['protocol_officer_source']=='framework'and by['inherited']['api']['effective_protocol_officer'] not in('','Не визначено')
 for key,value in [('switch-reopen','Тестова УО'),('clear-override','')]:
  x=by[key];assert x['api']['protocol_officer_stored']==x['row']['protocolOfficerStored']==x['selected']==x['after']['fields'][0]['protocol_officer']==value and x['patches']==1 and len(x['after']['audit'])==len(x['before']['audit'])+1
  a=x['after']['audit'][-1];assert a['changed_by']=='v330.officer'and a['field_name']=='protocol_officer'and a['new_value']==value
 assert [r['raw']for r in by['no-fallback']]==['','','','RAW']and all(r['has']and r['display']=='DISPLAY'and r['effective']=='EFFECTIVE'for r in by['no-fallback'])
 for key,status in [('stale',409),('viewer',403),('anonymous',401)]:assert by[key]['HTTP']==status and by[key]['before']==by[key]['after']
 x=by['unknown-conflict'];assert x['patches']==2 and x['afterReadonly']==x['afterConcurrent']==x['afterCancel']and x['unknown']['status']=='unknown'and x['final']['draft']['status']=='conflict'and x['final']['draft']['value']==x['desired']and x['final']['draft']['observed']==x['final']['stored']==''and x['retryDisabled']is True and len(x['afterConcurrent']['audit'])==len(x['before']['audit'])+2
 return {'type':d['version'],'status':'PASS_EXACT_CHANGED_CONSUMERS','mode':mode,'actual':len(IDS)}
def run(e):
 page=e['page'];ctx=e['ctx'];browser=e['browser'];url=e['url'];rpc=e['rpc'];save=e['save'];mode=e['mode'];out=[]
 def auth(user):return {'Authorization':'Basic '+base64.b64encode((user+':LocalV330FixtureOnly!').encode()).decode()}
 headers=auth('v330.officer');rpc('mode',values={'fault':'normal'})
 def snap(sid):
  d=rpc('snapshot')['DB'];return {'fields':[r for r in d['fields']if r['submission_id']==sid],'audit':[r for r in d['audit']if r['submission_id']==sid]}
 def patches():return sum(r['method']=='PATCH'for r in rpc('snapshot')['events'])
 def record(key,d):out.append({'id':key,'outcome':'PASS','details':d})
 def show(code):
  page.evaluate("async code=>{document.getElementById('searchInput').value=code;page=1;if(!await loadRows())throw Error('RAW_CONSUMER_LIST_NOT_CURRENT');for(const c of profile().columns)if(c.key==='protocolOfficer')c.visible=true;renderInPlace()}",code)
  response=ctx.request.get(url+'/api/applications?search='+code,headers=headers);assert response.status==200;items=response.json()['items'];assert len(items)==1
  row=page.evaluate("id=>JSON.parse(JSON.stringify(rows.find(r=>r.id===id)))",'v330-'+code);return items[0],row
 def editor(sid):
  cell=page.locator('tr[data-id="'+sid+'"] td[data-key="protocolOfficer"]');cell.click()
  try:cell.locator('select').wait_for(state='visible')
  except BaseException:
   save('RAW-EDITOR-ERROR.json',{'id':sid,'cell':cell.inner_html(),'row':page.evaluate('id=>rows.find(r=>r.id===id)',sid),'loading':page.evaluate('loading')});page.screenshot(path=str(Path(e['out'])/'raw-editor-error.png'))if'out'in e else None;raise
  return cell.locator('select')
 def current(sid):return page.evaluate("id=>{const r=rows.find(r=>r.id===id),s=inlineDraft(r,'protocolOfficer');return {stored:r.protocolOfficerStored,draft:s?{status:s.status,value:s.value,observed:s.observed,message:s.message}:null}}",sid)
 def action(kind,sid):
  box=page.locator('#inlineDraftActions')
  if not box.count()or not box.evaluate("e=>e.matches(':popover-open')"):page.locator('#saveState').click()
  tag=json.dumps([sid,'protocolOfficer'],separators=(',',':'));button=next(b for b in page.locator('[data-inline-action="'+kind+'"]').all()if b.get_attribute('data-draft')==tag);button.click()
 page.evaluate("()=>{const s=saveInlineDraft,r=reconcileInlineDraft;window.__rawConsumerObserver={save:null,reconcile:null,originalSave:s,originalReconcile:r};saveInlineDraft=function(...a){const p=s.apply(this,a);__rawConsumerObserver.save=p;return p};reconcileInlineDraft=function(...a){const p=r.apply(this,a);__rawConsumerObserver.reconcile=p;return p}}")
 try:
  for code,key in [('92002169','manual'),('92002170','empty'),('92002171','inherited')]:
   sid='v330-'+code;before=snap(sid);count=patches();api,row=show(code);sel=editor(sid);value=sel.input_value();sel.press('Escape');after=snap(sid);assert before==after and patches()==count;record(key,{'api':api,'row':row,'selected':value,'before':before,'after':after,'patches':0})
  sid='v330-92002171'
  for key,value in [('switch-reopen','Тестова УО'),('clear-override','')]:
   before=snap(sid);count=patches();editor(sid).select_option(value);page.evaluate("async()=>{const p=__rawConsumerObserver.save;if(!p)throw Error('RAW_SAVE_PROMISE_REQUIRED');await p}");api,row=show('92002171');after=snap(sid);sel=editor(sid);selected=sel.input_value();sel.press('Escape');record(key,{'api':api,'row':row,'selected':selected,'before':before,'after':after,'patches':patches()-count})
  values=page.evaluate("()=>[null,undefined,'','RAW'].map(v=>{const x={protocol_officer:'DISPLAY',effective_protocol_officer:'EFFECTIVE'};if(v!==undefined)x.protocol_officer_stored=v;const r=mapRow(x);return {raw:r.protocolOfficerStored,has:Object.hasOwn(r,'protocolOfficerStored'),display:r.protocolOfficer,effective:r.effectiveProtocolOfficer}})");record('no-fallback',values)
  before=snap(sid);response=ctx.request.patch(url+'/api/applications/'+sid,headers=headers,data={'protocol_officer':'Тестова УО','_expected_values':{'protocol_officer':'FOREIGN-STALE-RAW'}});record('stale',{'HTTP':response.status,'before':before,'after':snap(sid)})
  for user,key in [('v330.viewer','viewer'),('','anonymous')]:
   c=browser.new_context()
   try:
    before=snap(sid);response=c.request.patch(url+'/api/applications/'+sid,headers=auth(user)if user else{},data={'protocol_officer':'Тестова УО','role':'admin','user':'v330.admin'});record(key,{'HTTP':response.status,'before':before,'after':snap(sid)})
   finally:c.close()
  sid='v330-92002169';show('92002169');before=snap(sid);count=patches();rpc('mode',values={'fault':'drop-after'});desired='Тестова УО';editor(sid).select_option(desired);page.evaluate('async()=>{await __rawConsumerObserver.save}');unknown=current(sid)['draft'];rpc('mode',values={'fault':'normal'})
  response=ctx.request.patch(url+'/api/applications/'+sid,headers=headers,data={'protocol_officer':'','_expected_values':{'protocol_officer':desired}});assert response.status==200;after=snap(sid);action('check',sid);page.evaluate("async()=>{const p=__rawConsumerObserver.reconcile;if(!p)throw Error('RAW_RECONCILE_PROMISE_REQUIRED');await p}");final=current(sid);readonly=snap(sid);button=page.locator('[data-inline-action="retry"]');assert button.count()==1;disabled=button.is_disabled();action('cancel',sid);record('unknown-conflict',{'before':before,'afterConcurrent':after,'afterReadonly':readonly,'afterCancel':snap(sid),'unknown':unknown,'final':final,'desired':desired,'patches':patches()-count,'retryDisabled':disabled})
  result={'version':'V333_RAW_OFFICER_CONSUMERS_V1','mode':mode,'producerPID':os.getpid(),'moduleSHA256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'outcomes':out};verify(result,mode);save('RAW-OFFICER-CONSUMERS.json',result);return result
 finally:
  restored=page.evaluate("()=>{saveInlineDraft=__rawConsumerObserver.originalSave;reconcileInlineDraft=__rawConsumerObserver.originalReconcile;return saveInlineDraft===__rawConsumerObserver.originalSave&&reconcileInlineDraft===__rawConsumerObserver.originalReconcile}");save('RAW-CONSUMER-RESTORE.json',{'restored':restored})
