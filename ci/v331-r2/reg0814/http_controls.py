def run(server,admin,officer,viewer):
 import copy,uuid
 out=[]
 def check(name,v):
  assert v,name
  out.append({'id':name,'PASS':True})
 source={'descriptor':{'entity_type':'other','full_original':'OWN HTTP CONFIRMATION','short_original':'OWN HTTP'}}
 status,ctx=admin('/api/declensions/context','POST',source);check('real context',status==200)
 status,created=admin('/api/declensions/name-versions','POST',{**source,'descriptor_digest':ctx['descriptor_digest'],'reuse_digest':ctx['reuse_digest'],'expected_identity_revision':ctx['identity_revision'],'request_id':str(uuid.uuid4())});check('real version',status==200);r=created['record'];vid=r['name_version_id']
 fields={'full.genitive':'OWN HTTP MANUAL G','short.accusative':'OWN HTTP MANUAL Z'}
 status,review=admin('/api/declensions/review','POST',{'name_version_id':vid,'fields':fields});check('real review',status==200)
 import declension_store as ds
 def snapshot():
  with server.db() as c:return {n:[tuple(x) for x in c.execute('SELECT * FROM '+n+' ORDER BY 1')] for n in ['declension_form_revisions','declension_form_heads','declension_change_sets','declension_name_versions']}
 good={'expected_revision':r['edit_revision'],'fields':fields,'field_receipts':review['field_receipts'],'statement_version':review['statement_version'],'request_id':str(uuid.uuid4())}
 changes=[('missing-receipts',lambda p:p.pop('field_receipts')),('false-confirmation-only',lambda p:p.update(field_receipts={},confirmed=True)),('wrong-statement',lambda p:p.update(statement_version='not-approved')),('different-reviewed-value',lambda p:p['fields'].update({'full.genitive':'UNREVIEWED'})),('missing-one-receipt',lambda p:p['field_receipts'].pop('short.accusative')),('missing-CAS',lambda p:p.pop('expected_revision'))]
 for name,mutation in changes:
  p=copy.deepcopy(good);p['request_id']=str(uuid.uuid4());mutation(p);before=snapshot();status,_=admin('/api/declensions/records/'+vid,'PATCH',p);check(name+' rejects atomic',status in [409,422,428] and snapshot()==before)
 status,saved=admin('/api/declensions/records/'+vid,'PATCH',good);check('valid real reviewed save',status==200)
 before=snapshot();stale=copy.deepcopy(good);stale['request_id']=str(uuid.uuid4());status,_=admin('/api/declensions/records/'+vid,'PATCH',stale);check('stale request cannot overwrite',status==409 and snapshot()==before)
 status,_=admin('/api/declensions/records/'+vid,'PATCH',good);check('replay no duplicate history',status==200 and snapshot()==before)
 for user,name in [(officer,'officer'),(viewer,'viewer')]:
  before=snapshot();status,_=user('/api/declensions/rules','POST',{'match_text':'OWN FORGED RULE'});check(name+' cannot create rule',status==403 and snapshot()==before)
 status,_=admin('/api/declensions/context','POST',{'descriptor':{'entity_type':'person','full_original':'OWN PERSON','identifier_text':'00001234','identity_namespace':'UA-person'}});check('client cannot manufacture verified code binding',status==422)
 with server.db() as c:
  c.execute("INSERT INTO auth_roles VALUES('own-language','OWN LANGUAGE','officer',1,0,'2026-12-29','owned-fixture')")
  c.execute("INSERT INTO auth_role_permissions VALUES('own-language','declension.rules.manage',1,'2026-12-29','owned-fixture')")
  c.execute("INSERT INTO auth_user_roles VALUES('v330.officer','own-language','2026-12-29','owned-fixture')")
 status,registry=officer('/api/declensions/rules','GET',None);check('specific permission allows ordinary officer registry',status==200)
 status,_=officer('/api/declensions/rules','POST',{'match_text':'OWN PERMISSION PREFIX','forms':{k:'OWN PERMISSION '+k for k in ds.CASES},'entity_types':['other'],'name_kinds':['full'],'active':True,'expected_revision':0,'request_id':str(uuid.uuid4()),'registry_heads_digest':registry['registry_heads_digest']});check('specific permission allows ordinary officer create',status==200)
 with server.db() as c:c.execute("UPDATE auth_role_permissions SET allowed=0 WHERE role_code='own-language' AND permission_key='declension.rules.manage'")
 status,_=officer('/api/declensions/rules','GET',None);check('revoked permission blocks next request',status==403)
 run.last=out;return out
