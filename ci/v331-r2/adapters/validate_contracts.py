"""Fail-closed addressed inventory and inherited actual-outcome controls."""
from pathlib import Path
import copy,hashlib,json,sys,os
sys.dont_write_bytecode=True
R=Path(os.environ['PQM_V330_R2_RUN_HOME']);C=Path('/candidate');sys.path.insert(0,str(C))
from validation.v330_gate_accounting_v3 import actual
COUNTS={'current':28,'identity':18,'successor':35,'notice':12,'reader':28,'gaps':7,'category':7,'integration':8,'classification':1,'regression':5}
spec=json.loads((C/'validation/v331r2_ids.json').read_bytes())
assert set(spec)==set(COUNTS)
assert all(len(spec[k])==n and len(set(spec[k]))==n for k,n in COUNTS.items())
good={'status':'PASS','testsRun':1,'expectedCount':1,'complete':True,'expectedIds':['mandatory'],'collectedIds':['mandatory'],'outcomes':[{'id':'mandatory','status':'PASS'}]}
assert actual(good,['mandatory'])['actualCases']==1
controls=[]
for name,changes,exit_code in [
 ('zero-tests',{'testsRun':0},0),('missing-outcomes',{'outcomes':[]},0),
 ('wrong-id',{'outcomes':[{'id':'wrong','status':'PASS'}]},0),
 ('duplicate-id',{'outcomes':good['outcomes']*2},0),
 ('missing-collected',{'collectedIds':[]},0),('duplicate-collected',{'collectedIds':['mandatory']*2},0),
 ('skip-mandatory',{'outcomes':[{'id':'mandatory','status':'SKIP'}]},0),
 ('status-contradiction',{'status':'FAIL'},0),('exit-contradiction',{},7),('incomplete',{'complete':False},0)]:
 try:actual({**copy.deepcopy(good),**changes},['mandatory'],exit_code)
 except AssertionError as error:controls.append({'id':name,'status':'PASS','rejected':True,'reason':str(error)})
 else:raise AssertionError('FALSE_PASS: '+name)
report={'status':'PASS','groupCounts':COUNTS,'actualResultControls':controls,'mandatoryInstances':sum(n*(1 if k=='classification'else 2)for k,n in COUNTS.items())+4,'oldAccountingSHA256':hashlib.sha256((C/'validation/v330_gate_accounting_v3.py').read_bytes()).hexdigest()}
(R/'evidence/CONTRACT-ACCOUNTING.json').write_text(json.dumps(report,indent=2),encoding='utf8');print(json.dumps({'status':'PASS','negativeControls':len(controls),'expectedMethodInstances':report['mandatoryInstances']}))
