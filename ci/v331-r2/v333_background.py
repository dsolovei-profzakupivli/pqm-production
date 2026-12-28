"""Current-run background prerequisite. Never imports the old B0 source exception."""
from pathlib import Path
import hashlib,json
def load(p):return json.loads(Path(p).read_bytes())
def read(root,fetch=False):
 from v333_verify import verify_background
 root=Path(root);owner=load(root/'OWNER.json');folder=root/'evidence/containers/v333-background';gate=folder/'gate'
 phase=load(root/'evidence/PHASE-v333-background.json');external=load(folder/'EXTERNAL-RESULT.json')
 assert phase['status']=='PASS'and phase['owner']==owner and phase['external']==external and external['status']==external['executionStatus']==external['collectionStatus']=='PASS'
 assert type(external['containerExitCode'])is int and external['containerExitCode']==0 and external['OOMKilled']is False
 proof=verify_background(gate,owner);files=[{'path':p.relative_to(gate).as_posix(),'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}for p in sorted(gate.rglob('*'))if p.is_file()]
 result={'status':'PASS','kind':'V333_FRESH_ACTUAL_BACKGROUND','owner':owner,'proof':proof,'files':files,'oldB0Imported':False}
 path=root/'evidence/BACKGROUND-POSITIVE.json'
 if fetch:
  assert not path.exists();path.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
 else:assert load(path)==result,'CURRENT_BACKGROUND_EVIDENCE_DRIFT'
 return result
