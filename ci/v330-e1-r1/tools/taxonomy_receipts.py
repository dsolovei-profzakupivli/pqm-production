"""Exact routed child naming/accounting; retain separately named diagnostics."""
import hashlib,re
from ci_integrity import check
from ci_current import load

def routed_receipt(folder,parent,target,actual,exit_code):
    expected=folder/('slot-'+hashlib.sha256(parent.encode()).hexdigest()[:16]+'.json')
    receipts=[];diagnostics=[]
    for path in sorted(folder.glob('slot-*.json')):
        if re.fullmatch(r'slot-[0-9a-f]{16}\.json',path.name):receipts.append(path)
        elif path.name==expected.name+'.temp-sites.json':
            check(isinstance(load(path),list),'TAXONOMY_DIAGNOSTIC_SIDECAR_TYPE');diagnostics.append(path)
        else:raise ValueError('UNRECOGNIZED_ROUTED_SLOT_JSON:'+path.name)
    check(receipts==[expected],'EXACT_ONE_ROUTED_CHILD_RECEIPT')
    data=load(expected);proof=actual(data,[target],exit_code)
    check(data['status']=='PASS'and data['testsRun']==1 and [x['status']for x in data['outcomes']]==['PASS'],'ACTUAL_ROUTED_CHILD_PASS')
    return {'child':proof,'childReceipt':expected.name,'diagnosticSidecars':[p.name for p in diagnostics]}
