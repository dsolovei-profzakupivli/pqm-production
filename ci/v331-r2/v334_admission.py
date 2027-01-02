"""V33.4 CURRENT source admission. Original historical provenance stays original."""
from pathlib import Path
import ast,hashlib,json
H=Path(__file__).resolve().parent
def load(p):return json.loads(Path(p).read_bytes())
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def require(source):
 import r2_runtime as R
 source=Path(source);assert source.is_absolute() and source==source.resolve(strict=True) and not source.is_symlink(),'V334_SOURCE_ALIAS'
 cfg=load(H/'contract.json');identity=load(H/'source-identity.json')
 proof=R.source(source,posix=False)
 assert proof==cfg['frozenSource']|{'files':1519,'identitySHA256':cfg['sourceIdentitySHA256']},'V334_EXACT_SOURCE'
 assert len(identity['productEntries'])==1477 and len(identity['validationEntries'])==42,'V334_COMPONENT_COUNTS'
 stages=load(H/'v334-source-stages.json');assert len(stages['stages'])==stages['requiredStages']==6
 assert sha(H/'source-reg0814.patch')==stages['stages'][2]['sha256'],'V334_THIRD_STAGE'
 assert stages['stages'][2]['after']==stages['stages'][3]['before'],'V334_STAGE_CHAIN'
 assert sha(H/'source-empty-sqlite.patch')==stages['stages'][3]['sha256'],'V334_FOURTH_STAGE'
 assert stages['stages'][3]['after']==stages['stages'][4]['before'],'V334_FIFTH_CHAIN'
 assert stages['stages'][4]['after']==stages['stages'][5]['before'] and sha(H/'source-alias-amcu.patch')==stages['stages'][4]['sha256'],'V334_FIFTH_STAGE'
 assert (stages['stages'][3]['productFiles'],stages['stages'][3]['validationFiles'],stages['stages'][3]['sourceFiles'])==(1475,42,1517),'V334_FOURTH_STAGE_COUNTS'
 assert stages['stages'][5]['after']==cfg['frozenSource']and sha(H/'source-edr-performance.patch')==stages['stages'][5]['sha256'],'V334_SIXTH_STAGE'
 # No unchanged-symbol claim for the extended Handler. Fresh current Gate and
 # REG08 HTTP/browser are mandatory. The original review is NOT rewritten.
 pins=load(H/'v334-current-symbols.json')
 cache={}
 for row in pins['symbols']:
  file=source/row['path'];assert sha(file)==row['fileSHA256'],'V334_CURRENT_SYMBOL_FILE'
  key=str(file)
  if key not in cache:cache[key]=list(ast.walk(ast.parse(file.read_bytes())))
  matches=[n for n in cache[key] if getattr(n,'lineno',None)==row['line'] and getattr(n,'end_lineno',None)==row['endLine'] and hashlib.sha256(ast.dump(n,include_attributes=False).encode()).hexdigest()==row['ASTSHA256']]
  assert len(matches)==1,'V334_CURRENT_SYMBOL_AST'
 assert pins['methodInstances']==222 and pins['allRecordedMethodClosuresUnchangedAST'] is (not pins['changedASTSymbols'])
 from final_preconditions import require as preconditions
 root=source.parent;preconditions(root,load(root/'OWNER.json'),sha(H/'execution-manifest.json'))
 return proof
