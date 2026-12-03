"""Trusted expected SHA/tree must come from independent operator approval."""
import hashlib,json,os,re,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
BASE='d9ca23f494ad2d911ff0bba429f827a8998f77ff'
TREE='2b3e330de1ae6f2136111ad619a6101217fef889'
BRANCH='refs/heads/codex/sandbox-v31-4-resource-20261203'

def validate(expected_sha,expected_tree,actual_sha,actual_tree,ref):
 if not all(isinstance(v,str) and re.fullmatch('[0-9a-f]{40}',v) for v in [expected_sha,expected_tree]):raise ValueError('Missing independently approved SHA/tree')
 if (expected_sha,expected_tree)!=(actual_sha,actual_tree) or ref!=BRANCH:raise ValueError('Candidate approval/branch mismatch')

def main():
 def git(*args):return subprocess.check_output(['git',*args],cwd=ROOT,text=True).strip()
 sha=os.environ['EXPECTED_SHA'];tree=os.environ['EXPECTED_TREE']
 validate(sha,tree,git('rev-parse','HEAD'),git('rev-parse','HEAD^{tree}'),os.environ['GITHUB_REF'])
 if sha!=os.environ['GITHUB_SHA']:raise ValueError('Event checkout mismatch')
 if os.environ['GITHUB_EVENT_NAME'] not in ['push','workflow_dispatch']:raise ValueError('Unapproved event')
 if git('rev-parse',BASE+'^{tree}')!=TREE:raise ValueError('Baseline tree mismatch')
 subprocess.run(['git','merge-base','--is-ancestor',BASE,sha],cwd=ROOT,check=True)
 if git('status','--porcelain'):raise ValueError('Dirty candidate')
 from validation.v31_4.release_gate import verify
 proof=verify();contract=json.loads((ROOT/'validation/v31_4/contract.json').read_text())
 allowed=set(contract['owned_files'])|{'validation/v31_4/contract.json'}
 if set(git('diff','--name-only',BASE,sha).splitlines())!=allowed:raise ValueError('Candidate diff outside versioned V31.4 contract')
 with open(os.environ['GITHUB_OUTPUT'],'a') as f:f.write('sha='+sha+'\ntree='+tree+'\n')
 folder=Path(os.environ['RUNNER_TEMP'])/'v314-evidence';folder.mkdir(exist_ok=True)
 (folder/'candidate-identity.json').write_text(json.dumps({'sha':sha,'tree':tree,'baseline':BASE,'baseline_tree':TREE,'identity':proof,'approval_source':'external expected SHA/tree; never HEAD fallback'},indent=2))
if __name__=='__main__':main()
