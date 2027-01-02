"""Four exact applications text slots: full participant + real remarks disclosure."""
from pathlib import Path
import ast,copy,json,os,sys
SOURCE={'productTree': 'b55152645ee79672b06d2393d2c3ff3c5d0eef4e', 'validationTree': '52c28d449c3722c5137957ab58431f1f71b401c5', 'compositeTree': '81be8742724b542abfab2334addd0c65207bccd4'}
LONG_NAME='ДОВГЕ БАГАТОРЯДКОВЕ НАЙМЕНУВАННЯ ПОСТАЧАЛЬНИКА ДЛЯ ПЕРЕВІРКИ КОМПОНУВАННЯ '*5
LONG_REMARKS=('Власне довге зауваження; його згортання має зберегтися. '*14).strip()
REMARKS='tbody [data-column-key="protocolRemarks"] .pqm-expand-toggle:visible'
def observe(page,ctx,url,mode,out,report,theme,root,button,*,local=False):
 if local:assert sys.platform=='win32';owner={'local':True,'PID':os.getpid(),'source':SOURCE};uid=None
 else:
  from r2_job_context import root_owner
  owner,context=root_owner();assert context['phase']=='browser'and context['role']=='browser'and owner['source']==SOURCE;uid=os.getuid();assert uid==os.getgid()==10001
 assert mode in('production','sandbox')and theme in('light','dark')
 row=button.locator('xpath=ancestor::tr[1]');cell=row.locator('[data-column-key="participant"]');code=row.get_attribute('data-id');assert code
 main=cell.locator('.cell-main');main.wait_for(state='visible');text=main.text_content();assert text==LONG_NAME
 assert cell.locator('.pqm-expand-toggle,.pqm-expandable').count()==0
 dimensions=cell.evaluate('''e=>{const t=e.querySelector('.cell-main'),r=document.createRange();r.selectNodeContents(t);const a=r.getBoundingClientRect(),b=e.getBoundingClientRect();return{cellWidth:b.width,cellHeight:b.height,textRight:a.right,cellRight:b.right,scrollHeight:t.scrollHeight,clientHeight:t.clientHeight,clip:getComputedStyle(t).webkitLineClamp}}''')
 assert dimensions['scrollHeight']<=dimensions['clientHeight']+1 and dimensions['textRight']<=dimensions['cellRight']+1
 widths=page.evaluate('getCols().map(c=>[c.key,c.width])');selected_before=page.evaluate('(id)=>selected.has(id)',code);checkbox=row.locator('.row-check');checkbox.set_checked(not selected_before);assert page.evaluate('(id)=>selected.has(id)',code)is(not selected_before);checkbox.set_checked(selected_before)
 ctx.grant_permissions(['clipboard-read','clipboard-write'],origin=url);cell.locator('[data-copy-key="participant"]').click();copied=page.evaluate('navigator.clipboard.readText()');assert copied==text
 wrapper=button.locator('..');remarks=wrapper.locator('.pqm-expandable-text');full=remarks.text_content();assert full==LONG_REMARKS
 assert button.get_attribute('aria-expanded')=='false';before=remarks.bounding_box()['height'];button.click();after=remarks.bounding_box()['height'];assert after>before and remarks.text_content()==full and button.get_attribute('aria-expanded')=='true';button.click();assert button.get_attribute('aria-expanded')=='false'
 assert page.evaluate('getCols().map(c=>[c.key,c.width])')==widths and page.evaluate('(id)=>selected.has(id)',code)is selected_before
 proof={'type':'V333_REG10_CURRENT_TEXT_V1','status':'PASS','mode':mode,'theme':theme,'source':SOURCE,'sourceBinding':report['sourceBinding'],'owner':owner,'UID':uid,'localWindows':local,'controllerPID':os.getpid(),'rowID':code,'fullName':text,'copiedName':copied,'participantDisclosureCount':0,'dimensions':dimensions,'columnWidthsBefore':widths,'columnWidthsAfter':page.evaluate('getCols().map(c=>[c.key,c.width])'),'selectionBefore':selected_before,'selectionAfter':page.evaluate('(id)=>selected.has(id)',code),'selectionToggled':True,'remarksSelector':REMARKS,'remarks':full,'collapsed':before,'expanded':after,'remarksCollapsedAfter':True,'retiredNameDisclosureExecuted':False,'originalRemarksAssertionsRetained':True}
 verify(proof,mode,report['sourceBinding'],owner,strict_linux=not local)
 slots=report.setdefault('currentREG10',{});assert theme not in slots;slots[theme]=proof
 page.screenshot(path=str(Path(out)/('REG10-current-'+theme+'.png')))
 return proof
def verify(p,mode,source_binding,owner,*,strict_linux=True):
 assert p['type']=='V333_REG10_CURRENT_TEXT_V1'and p['status']=='PASS'and p['mode']==mode and p['theme']in('light','dark')and p['source']==SOURCE and p['sourceBinding']==source_binding and p['owner']==owner,'REG10_SOURCE_OWNER_BINDING'
 assert type(p['controllerPID'])is int and p['controllerPID']>0 and p['rowID']and p['fullName']==p['copiedName']==LONG_NAME and p['participantDisclosureCount']==0,'REG10_FULL_NAME_COPY'
 d=p['dimensions'];assert d['cellWidth']>0 and d['cellHeight']>0 and d['scrollHeight']<=d['clientHeight']+1 and d['textRight']<=d['cellRight']+1,'REG10_NO_TEXT_CLIPPING'
 assert p['columnWidthsBefore']==p['columnWidthsAfter']and p['selectionBefore']is p['selectionAfter']and p['selectionToggled']is True,'REG10_WIDTH_SELECTION'
 assert p['remarksSelector']==REMARKS and p['remarks']==LONG_REMARKS and p['expanded']>p['collapsed']>0 and p['remarksCollapsedAfter']is True and p['retiredNameDisclosureExecuted']is False and p['originalRemarksAssertionsRetained']is True,'REG10_ACTUAL_REMARKS_DISCLOSURE'
 if strict_linux:assert p['UID']==10001 and p['localWindows']is False and owner['source']==SOURCE,'REG10_ACTUAL_LINUX_REQUIRED'
 else:assert p['UID']is None and p['localWindows']is True and owner['local']is True,'REG10_LOCAL_IS_NOT_LINUX'
 return True
def adapt_extension(tree):
 before=[ast.dump(n,include_attributes=False)for n in ast.walk(tree)if isinstance(n,ast.Call)and isinstance(n.func,ast.Name)and n.func.id=='assertion']
 assignments=[n for n in ast.walk(tree)if isinstance(n,ast.Assign)and any(isinstance(t,ast.Name)and t.id=='button'for t in n.targets)and isinstance(n.value,ast.Attribute)and ast.unparse(n.value)=="root.locator('tbody .pqm-expand-toggle:visible').first"]
 assert len(assignments)==1,'REG10_EXACT_OLD_DISCLOSURE_BINDING'
 assignments[0].value=ast.parse("root.locator('"+REMARKS+"').first if module=='applications' else root.locator('tbody .pqm-expand-toggle:visible').first",mode='eval').body
 loops=[n for n in ast.walk(tree)if isinstance(n,ast.For)and isinstance(n.target,ast.Name)and n.target.id=='module'and any(x is assignments[0]for x in ast.walk(n))];assert len(loops)==1
 body=loops[0].body;at=next(i for i,n in enumerate(body)if isinstance(n,ast.Expr)and isinstance(n.value,ast.Call)and ast.unparse(n.value.func)=='button.wait_for')
 body[at+1:at+1]=ast.parse("if module=='applications':\n reg10_current_slot(page,ctx,url,mode,out,report,theme,root,button)").body
 after=[ast.dump(n,include_attributes=False)for n in ast.walk(tree)if isinstance(n,ast.Call)and isinstance(n.func,ast.Name)and n.func.id=='assertion'];assert before==after,'REG10_OTHER_ASSERTIONS_CHANGED'
 return ast.fix_missing_locations(tree)
def verify_browser_reports(gate,owner,source_binding):
 rows=[]
 for mode in('production','sandbox'):
  report=json.loads((Path(gate)/'native'/('r1_browser-'+mode)/'results.json').read_bytes());proofs=report['currentREG10'];assert set(proofs)=={'light','dark'},'REG10_EXACT_TWO_THEMES'
  for theme,p in proofs.items():
   verify(p,mode,source_binding,owner);assert p['theme']==theme
   found=[r for r in report['dependent']if r['id']=='full-text-applications-'+theme];assert len(found)==1 and found[0]['status']=='PASS';detail=found[0]['detail'];assert detail['expanded']>detail['collapsed']and detail['characters']==len(LONG_REMARKS),'REG10_ORIGINAL_REMARKS_ASSERTION_HANDOFF'
   rows.append(mode+':'+theme)
 return rows
