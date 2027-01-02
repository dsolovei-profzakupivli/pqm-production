"""Exact owner-approved REG02 full-app control; no DOM/API/geometry substitution."""
from pathlib import Path
import json,os,sys
SOURCE={'productTree': 'b55152645ee79672b06d2393d2c3ff3c5d0eef4e', 'validationTree': '52c28d449c3722c5137957ab58431f1f71b401c5', 'compositeTree': '81be8742724b542abfab2334addd0c65207bccd4'}
SELECTOR='#edrMonitoringBody td[data-edr-column="supplier_name"] > div.edr-supplier-classification'
GEO='''e=>{const b=e.querySelector('button.supplier-classification-action'),c=e.querySelector('.manual-classification-chip'),r=b.getBoundingClientRect(),s=getComputedStyle(e);return {button:r.toJSON(),chip:c.getBoundingClientRect().toJSON(),display:s.display,align:s.alignItems,gap:s.columnGap,visible:!!b.getClientRects().length&&getComputedStyle(b).visibility==='visible',hit:[[.15,.15],[.85,.15],[.15,.85],[.85,.85],[.5,.5]].every(([x,y])=>{const n=document.elementFromPoint(r.left+r.width*x,r.top+r.height*y);return n===b||b.contains(n)}),viewport:[innerWidth,innerHeight]}}'''
def geometry(d):
 b=d['button'];c=d['chip'];v=d['viewport']
 def rectangle(r):
  return all(type(r[k])in(int,float)for k in('x','y','width','height','left','right','top','bottom'))and r['x']==r['left']and r['y']==r['top']and r['right']==r['left']+r['width']and r['bottom']==r['top']+r['height']and r['width']>0 and r['height']>0
 if not rectangle(b)or not rectangle(c):return False
 return d['display']=='grid'and d['align']=='center'and d['gap']=='6px'and b['width']==b['height']==26 and abs(c['left']-b['right']-6)<.000001 and b['right']<c['left']and c['top']<b['bottom']and b['top']<c['bottom']and b['left']>=0 and b['top']>=0 and b['right']<=v[0]and b['bottom']<=v[1]and d['visible']and d['hit']
def observe(page,url,mode,out,source_binding,*,local=False):
 assert mode in('production','sandbox')
 if local:assert sys.platform=='win32';owner={'local':True,'controllerPID':os.getpid(),'source':SOURCE};uid=None
 else:
  from r2_job_context import root_owner
  owner,context=root_owner();assert context['phase']=='browser'and context['role']=='browser'and owner['source']==SOURCE
  uid=os.getuid();assert uid==os.getgid()==10001
 line=page.locator(SELECTOR).first;line.wait_for(state='visible');code=line.evaluate("e=>e.closest('tr[data-edr-code]').dataset.edrCode")
 assert code and line.locator('button.supplier-classification-action').count()==1 and line.locator('.manual-classification-chip').count()==1
 geo=line.evaluate(GEO)
 assert geometry(geo),geo
 button=line.locator('button.supplier-classification-action');dialog=page.locator('#supplierClassificationDialog');events=[]
 for action in('mouse','keyboard'):
  assert not dialog.is_visible()
  with page.expect_response(lambda r:r.request.method=='GET'and r.url==url+'/api/supplier-classifications/'+code)as pending:
   if action=='mouse':button.click()
   else:button.focus();assert button.evaluate('e=>e===document.activeElement');button.press('Enter')
  response=pending.value;assert response.status==200;data=response.json();dialog.wait_for(state='visible');page.locator('#supplierClassificationBody .supplier-classification-facts').wait_for(state='visible')
  scope=page.locator('#supplierClassificationScope').inner_text();assert 'Код '+code in scope
  current=dialog.locator('.supplier-classification-effective dd').inner_text();assert current.strip()
  effective=data['effective'];revision=dialog.locator('.supplier-classification-facts div').filter(has=page.locator('dt',has_text='Ревізія')).locator('dd').inner_text();assert int(revision)==effective['revision']
  permissions=page.evaluate("()=>({read:currentMe.permissions['suppliers.read'],edit:currentMe.permissions['suppliers.classification']})")
  assert permissions['read']is True
  assert dialog.locator('#supplierClassificationSave').is_visible()is permissions['edit']
  assert bool(dialog.locator('fieldset.supplier-classification-fields').count())is permissions['edit']
  if action=='mouse':page.screenshot(path=str(Path(out)/('REG02-'+mode+'-'+page.evaluate('document.documentElement.dataset.theme')+'-edit'+str(int(permissions['edit']))+'-dialog.png')))
  events.append({'activation':action,'requestURL':response.url,'HTTP':response.status,'supplierCode':code,'scope':scope,'effective':effective,'permissions':permissions,'dialogVisible':True,'revision':int(revision),'sourceMutated':False})
  page.keyboard.press('Escape');dialog.wait_for(state='hidden');assert button.is_visible()
 after=line.evaluate(GEO);after_code=line.evaluate("e=>e.closest('tr[data-edr-code]').dataset.edrCode")
 assert geometry(after)and after_code==code,('REG02_CONTROL_AFTER_DIALOG_TRANSITION',geo,after,after_code)
 proof={'type':'REG02_CURRENT_FULL_APP_V1','status':'PASS','mode':mode,'theme':page.evaluate('document.documentElement.dataset.theme'),'source':SOURCE,'sourceBinding':source_binding,'selector':SELECTOR,'controllerPID':os.getpid(),'owner':owner,'UID':uid,'localWindows':local,'supplierCode':code,'geometry':geo,'geometryAfterTransition':after,'supplierCodeAfterTransition':after_code,'actions':events,'dialogClosedAfterBoth':True,'retiredOriginalPredicateExecuted':False,'retiredOriginal':'RIGHT_OF_CHIP','originalFailurePreserved':True}
 verify(proof,mode,source_binding,owner,strict_linux=not local)
 return proof
def verify(p,mode,source_binding,owner,*,strict_linux=True):
 assert p['type']=='REG02_CURRENT_FULL_APP_V1'and p['status']=='PASS'and p['mode']==mode and p['source']==SOURCE and p['sourceBinding']==source_binding and p['selector']==SELECTOR,'REG02_EXACT_CURRENT_BINDING'
 assert type(p['controllerPID'])is int and p['controllerPID']>0 and p['owner']==owner and p['dialogClosedAfterBoth']is True and p['retiredOriginalPredicateExecuted']is False and p['retiredOriginal']=='RIGHT_OF_CHIP','REG02_OWNER_TRANSITION_RETIREMENT'
 if strict_linux:assert p['UID']==10001 and p['localWindows']is False and owner['source']==SOURCE,'REG02_ACTUAL_LINUX_REQUIRED'
 else:assert p['UID']is None and p['localWindows']is True and owner['local']is True,'REG02_LOCAL_NOT_LINUX'
 assert geometry(p['geometry'])and geometry(p['geometryAfterTransition'])and p['geometry']['viewport']==p['geometryAfterTransition']['viewport']==[1536,790]and p['supplierCodeAfterTransition']==p['supplierCode'],'REG02_CURRENT_GEOMETRY'
 assert [r['activation']for r in p['actions']]==['mouse','keyboard']
 from urllib.parse import urlsplit,quote
 origins=[]
 for r in p['actions']:
  assert r['HTTP']==200 and r['supplierCode']==p['supplierCode']and 'Код '+p['supplierCode']in r['scope']and r['dialogVisible']is True and r['permissions']['read']is True and r['revision']==r['effective']['revision'],'REG02_CLICK_DIALOG_IDENTITY'
  u=urlsplit(r['requestURL']);assert u.scheme=='http'and u.hostname in('127.0.0.1','localhost','::1')and u.port and not u.username and not u.password and not u.query and u.path=='/api/supplier-classifications/'+quote(p['supplierCode'],safe=''),'REG02_EXACT_REQUEST_IDENTITY'
  origins.append((u.scheme,u.netloc))
 assert len(set(origins))==1,'REG02_FOREIGN_ORIGIN'
 return True

def run_slot(page,ctx,url,mode,out,report,assertion,*,local=False):
 proof=observe(page,url,mode,out,report['sourceBinding'],local=local)
 assertion('edr-type-action-inline',verify(proof,mode,report['sourceBinding'],proof['owner'],strict_linux=not local),{'type':'REG02_CURRENT_REQUIREMENTS_TREATMENT_V1','proof':proof,'retiredOriginalExecuted':False})
 assert 'currentREG02'not in report,'REG02_EXACT_ONE_SLOT_PER_MODE'
 report['currentREG02']=proof

def adapt_extension(tree):
 import ast
 def calls(root):return[n for n in ast.walk(root)if isinstance(n,ast.Call)and isinstance(n.func,ast.Name)and n.func.id=='assertion']
 def target(n):return bool(n.args and isinstance(n.args[0],ast.Constant)and n.args[0].value=='edr-type-action-inline')
 original=calls(tree);assert len([n for n in original if target(n)])==1,'REG02_EXACT_ORIGINAL_SLOT'
 before=[ast.dump(n,include_attributes=False)for n in original if not target(n)]
 candidates=[n for n in ast.walk(tree)if isinstance(n,ast.If)and ast.unparse(n.test)=="module == 'edrMonitoring'"and any(target(c)for c in calls(n))]
 assert len(candidates)==1 and not candidates[0].orelse,'REG02_EXACT_BRANCH'
 candidates[0].body=ast.parse('reg02_current_slot(page,ctx,url,mode,out,report,assertion)').body
 after=[ast.dump(n,include_attributes=False)for n in calls(tree)];assert before==after,'REG02_OTHER_ASSERTIONS_CHANGED'
 return ast.fix_missing_locations(tree)

def verify_browser_reports(gate,owner,source_binding):
 rows=[]
 for mode in('production','sandbox'):
  report=json.loads((Path(gate)/'native'/('r1_browser-'+mode)/'results.json').read_bytes());proof=report['currentREG02']
  verify(proof,mode,source_binding,owner)
  actual=[r for r in report['dependent']if r['id']=='edr-type-action-inline'];assert len(actual)==1 and actual[0]['status']=='PASS'
  assert actual[0]['detail']=={'type':'REG02_CURRENT_REQUIREMENTS_TREATMENT_V1','proof':proof,'retiredOriginalExecuted':False},'REG02_REPORT_TYPED_HANDOFF'
  rows.append({'mode':mode,'status':'PASS_CURRENT_REQUIREMENT','retiredOriginalPASS':False})
 return rows
