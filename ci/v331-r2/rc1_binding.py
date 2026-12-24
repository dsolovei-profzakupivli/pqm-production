"""Exact two-instance current counterpart routing, not invented test executions."""
from pathlib import Path
from collections import Counter
import r2_runtime as R
from rc1_accounting import exact,safe
H=Path(__file__).resolve().parent
def superseded(flow,source=Path('/candidate')):
 flow=Path(flow);source=Path(source);assert source==source.resolve(strict=True)and source.is_dir()and not source.is_symlink(),'SUPERSEDED_SOURCE_ROOT'
 old=R.load(H/'inputs/CONTRACT-UPDATE-INDEPENDENT.json');assert len(old['oldCopies'])==2 and old['oldAssertionsUnchanged']is True and old['notIn253Reuse']is True
 rows=[];index=R.load(flow/'n09-index.json')['index']
 required=old['currentIndependentReplacement'];assert len(required)==7
 for position,mode in enumerate(('sandbox','production')):
  item=old['oldCopies'][position];logical=item['path'].replace('\\','/').split('/candidate/',1)[1];assert R.sha(safe(source,logical))==item['fileSHA256'],'IMMUTABLE_SUPERSEDED_SOURCE_PIN'
  child=next(r for r in index if r['script']=='download_checks.py'and r['mode']==mode);p=safe(flow,child['path']);assert R.sha(p)==child['sha256'];report=R.load(p);actual={r['id']:r for r in report['outcomes']}
  exact(report['outcomes'],R.load(H/'rc1-control-inventory.json')['n09']['download_checks.py'])
  assert all(actual[id]['outcome']=='PASS'for id in required)
  rows.append({'oldTestID':item['oldTestID'],'oldMultiplicity':1,'currentCounterpartID':'V332R5.CurrentBinding.'+('v329_completed'if position==0 else'local_release'),'currentMultiplicity':1,'mode':mode,'actualReceipt':str(p.relative_to(flow)),'receiptSHA256':R.sha(p),'actualExecutedControlIDs':required,'aliasOnlyAdditionalPASSRows':0,'oldSourceSHA256':item['fileSHA256']})
 assert len(rows)==2 and len({r['oldTestID']for r in rows})==2 and len({r['currentCounterpartID']for r in rows})==2
 return rows
