"""Additional actual root/effectivity guards for FOP and legal historical persons."""
from pathlib import Path
import importlib.util,json,sys,traceback
from v333_current_fixture import boot
mode=sys.argv[1];label=sys.argv[2]if len(sys.argv)>2 else'identity-effectivity-'+mode;scope=sys.argv[3]if len(sys.argv)>3 else'all';f,g,R=boot(mode,label)
import test_v331r2_current as current
T=current.Current(methodName='runTest');T.setUpClass();S=current.S
spec=importlib.util.spec_from_file_location('test_reg12_person_v333',g['source_path']('validation/test_reg12_person_v333.py'));m=importlib.util.module_from_spec(spec);sys.modules[spec.name]=m;spec.loader.exec_module(m);m.configure(S,T,f,current.base);p=m.PersonWide(methodName='runTest');out=[];trace=[];http=T.http
def save(n,x):(R/n).write_text(json.dumps(x,ensure_ascii=False,indent=2,default=str)+'\n',encoding='utf8')
def call(path,payload=None,method=None):
 code,data=http(path,payload,method);trace.append({'path':path,'method':method or('POST'if payload is not None else'GET'),'payload':payload,'HTTP':code,'response':data});save('HTTP-TRACE.json',trace);return code,data
T.http=call
def ok(name,detail):out.append({'id':name,'outcome':'PASS','detail':detail});save('OUTCOMES.json',out)
try:
 for kind in('fop','legal'):
  p.setUp();source,target=p.seed(kind+'-legal');p.add(source);done=p.complete(source);root=done['responses'][0]['canonical_root_key']
  if kind=='legal':
   with S.db()as con:con.execute("UPDATE supplier_nazk_checks SET person_tax_id=''WHERE id=?",(source['nazk_check_id'],))
  done=T.card(source['id']);doc=done['responses'][0];bound=doc['canonical_edit_context']['historical_identity'];assert bound['confirmed']is True and bound['value']==m.TAX
  with S.db()as con:proof=dict(con.execute('SELECT *FROM nazk_v33_proofs WHERE id=?',(bound['proof_ids'][0],)).fetchone());original=con.execute('SELECT COUNT(*)FROM nazk_v33_proofs').fetchone()[0]
  fields=[('tax_id','9988776655'),('check_id',target['nazk_check_id'])]
  if scope=='remaining'and kind=='fop':fields=fields[1:]
  if kind=='legal':fields+=[('manager_id',-7766),('person_name','Інша фізична особа'),('actor',''),('document_url','file://untrusted')]
  for field,value in fields:
   with S.db()as con:con.execute('UPDATE nazk_v33_proofs SET '+field+'=?WHERE id=?',(value,proof['id']))
   try:
    if field=='check_id':
     code,bad=T.http('/api/operational-tasks/'+source['id']);assert code==500 and bad['code']=='internal_error',(kind,field,code,bad)
    else:
     bad=T.card(source['id'])['responses'][0]['canonical_edit_context']['historical_identity'];assert bad['confirmed']is False,(kind,field,bad)
   finally:
    with S.db()as con:con.execute('UPDATE nazk_v33_proofs SET '+field+'=?WHERE id=?',(proof[field],proof['id']))
   assert T.card(source['id'])['responses'][0]['canonical_edit_context']['historical_identity']['confirmed']is True
   ok('OWN.'+kind+'.INVALID_PROOF.'+field,{'rejected':True,'restoredConfirmed':True,'deliberateCorruptDBBinding':field=='check_id','HTTP':500 if field=='check_id'else 200,'guard':'canonical_graph foreign-proof guard; original HTTP500 retained'if field=='check_id'else'no confirmed historical identity'})
  with S.db()as con:
   check=dict(con.execute('SELECT *FROM supplier_nazk_checks WHERE id=?',(source['nazk_check_id'],)).fetchone());graph=S.nazk_evidence.canonical_graph(con,check['id']);bad=S.nazk_v33.document_bound_historical_identity(con,check,'e:foreign-root',graph);assert not bad['confirmed'];assert con.execute('SELECT COUNT(*)FROM nazk_v33_proofs').fetchone()[0]==original
  ok('OWN.'+kind+'.FOREIGN_CANONICAL_ROOT',bad)
  done=T.card(source['id']);doc=done['responses'][0];c=doc['canonical_edit_context'];payload=p.data(done,'neutral');payload.update(canonical_root_key=root,canonical_version=doc['canonical_version'],expected_manager_id=c['manager_id'],expected_tax_id=c['person_tax_id'],expected_manager_tax_id=c['manager_tax_id'])
  endpoint='/api/operational-tasks/'+source['id']+'/responses/'+root.replace(':','');code,preview=T.http(endpoint+'/preview',payload);assert code==200,preview;payload.update(impact_confirmed=True,impact_token=preview['impact_token'],protected_reason='Власний контроль вилучення ефективності доказу поточної версії');code,saved=T.http(endpoint,payload,'PATCH');assert code==200,saved
  newdoc=next(d for d in saved['responses']if d['canonical_root_key']==root);assert not newdoc['proofs']and newdoc['canonical_edit_context']['historical_identity']['confirmed']is False
  with S.db()as con:
   assert dict(con.execute('SELECT *FROM nazk_v33_proofs WHERE id=?',(proof['id'],)).fetchone())==proof
   active=S.nazk_evidence.effective_proof_ids(con,source['nazk_check_id']);assert not set(bound['proof_ids'])&set(active)
  ok('OWN.'+kind+'.SUPERSEDED_PROOF_NOT_REUSED',{'HTTP':code,'originalProofRowPreserved':True,'oldProofIDs':bound['proof_ids'],'currentEffectiveProofIDs':sorted(active),'newCanonicalVersion':newdoc['canonical_version'],'historicalIdentityNotAutomaticallyInferred':True})
 save('SUMMARY.json',{'status':'PASS_OWN_IDENTITY_EFFECTIVITY','mode':mode,'actualOutcomes':len(out),'actualLinux':True})
except BaseException:save('ERROR.json',{'traceback':traceback.format_exc()});raise
finally:T.tearDownClass();save('FIXTURE-CLEANUP.json',{'HTTPClosed':not T.thread.is_alive(),'fixtureRemoved':not f.TEMP.exists()})
