"""Mandatory same-run practical T1 receipt; no geometry or owner substitution."""
from pathlib import Path
import hashlib,json
def verify(gate,owner,source_hashes,source_proof):
 from t1_receipt import linux
 gate=Path(gate);raw=json.loads((gate/'t1-current/RESULT.json').read_bytes());proof=linux(raw,owner,source_hashes,source_proof)
 proof['rawSHA256']=hashlib.sha256((gate/'t1-current/RESULT.json').read_bytes()).hexdigest()
 report=json.loads((gate/'native/r1_browser-sandbox/results.json').read_bytes());assert report['currentPracticalF21']==proof,'T1_REPORT_HANDOFF'
 rows=[r for r in report['transitions']if r['module']=='history'and r['kind']=='resize'];assert len(rows)==1
 row=rows[0];assert row['currentRequirement']=={'type':'F21_CURRENT_PRACTICAL_ACCESS_V1','proof':proof,'retiredPixelAssertionExecuted':False}and row['PASS']is True and row['viewport']==[1280,720]
 assert sum('currentRequirement'in r for r in report['transitions'])==1,'EXACT_ONE_T1_SLOT'
 launch=json.loads((gate/'t1-launch/PROCESS.json').read_bytes());assert type(launch['exitCode'])is int and launch['exitCode']==0
 from reg02_current import verify_browser_reports
 verify_browser_reports(gate,owner,source_hashes)
 from reg10_current import verify_browser_reports as verify_reg10
 verify_reg10(gate,owner,source_hashes)
 return proof
