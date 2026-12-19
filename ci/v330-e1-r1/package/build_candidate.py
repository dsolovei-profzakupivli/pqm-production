"""Build an additions-only logical tree and strict patch proof, no Git writes."""
from pathlib import Path
import ast,difflib,json,os,subprocess,tempfile,shutil
from package_identity import sha,oid,tree
ROOT=Path(__file__).resolve().parent;CAND=ROOT/'candidate';PRIOR=ROOT.parent/'pqm-v330-acceptance-fixes-local-20261218'
prior=json.loads((PRIOR/'CANDIDATE-TREE.json').read_bytes())
assert sha((PRIOR/'MANIFEST.json').read_bytes())=='48c72f25540df430f1708aa90899e326321c943bb9ddc50f4d549f922e40193a'
entries={e['path']:dict(e)for e in prior['entries']}
physical={p.relative_to(CAND).as_posix():p for p in CAND.rglob('*')if p.is_file()}
for name,e in entries.items():
    if e['materialized']:
        raw=physical[name].read_bytes();assert oid('blob',raw)==e['oid'] and sha(raw)==e['sha256'],name
    else:assert name not in physical,name
added=[];chunks=[]
for name,path in sorted(physical.items()):
    if name in entries:continue
    assert name.startswith(('validation/','docs/')),name
    raw=path.read_bytes()
    if path.suffix=='.py':ast.parse(raw.decode('utf-8'))
    entry={'path':name,'mode':'100644','oid':oid('blob',raw),'sha256':sha(raw),'bytes':len(raw),'materialized':True}
    entries[name]=entry;added.append(entry)
    chunks += [f'diff --git a/{name} b/{name}\n','new file mode 100644\n',f'index {"0"*40}..{entry["oid"]}\n']
    for line in difflib.unified_diff([],raw.decode('utf-8').splitlines(True),fromfile='/dev/null',tofile='b/'+name):
        chunks.append(line if line.endswith('\n')else line+'\n\\ No newline at end of file\n')
patch=ROOT/'PQM-V33.0-CI-E1-R1-v4.patch';patch.write_bytes(''.join(chunks).encode())
env={k:v for k,v in os.environ.items()if k not in ('GIT_CONFIG_PARAMETERS','GIT_CONFIG_COUNT')and not k.startswith(('GIT_CONFIG_KEY_','GIT_CONFIG_VALUE_'))}
env['GIT_CEILING_DIRECTORIES']=str(ROOT)
check=Path(tempfile.mkdtemp(prefix='patch-proof-',dir=ROOT));commands=[]
try:
    for flags in (['--check'],[]):
        args=['git','-c','core.autocrlf=false','-c','core.eol=lf','apply','--no-index','--whitespace=error-all',*flags,str(patch)]
        result=subprocess.run(args,cwd=check,env=env,capture_output=True)
        commands.append({'args':args,'exitCode':result.returncode,'stderr':result.stderr.decode(errors='replace')})
        assert result.returncode==0,commands[-1]
    assert all(oid('blob',(check/e['path']).read_bytes())==e['oid']for e in added)
finally:
    assert check.resolve().parent==ROOT.resolve()and check.name.startswith('patch-proof-');shutil.rmtree(check)
result={'schema':'pqm-v330-ci-e1-r1-tree-v4','calculatedTree':tree(list(entries.values())),
 'predecessorTree':prior['calculatedTree'],'baseCommit':prior['baseCommit'],'baseTree':prior['baseTree'],
 'commitCreated':False,'logicalFiles':len(entries),'materializedFiles':len(physical),
 'entries':[entries[k]for k in sorted(entries)],'addedFiles':added,'modifiedOldFiles':[]}
(ROOT/'CANDIDATE-TREE.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8',newline='\n')
(ROOT/'CHANGED-FILES.json').write_text(json.dumps({'status':'PASS','added':added,'modified':[],'deleted':[],
 'predecessorLogicalUnchanged':len(prior['entries']),'predecessorPhysicalUnchanged':prior['materializedFiles'],
 'productCodeChanged':False,'historicalAssertionsHashesPinsChanged':False},ensure_ascii=False,indent=2),encoding='utf-8')
(ROOT/'evidence/patch-roundtrip.json').write_text(json.dumps({'status':'PASS','files':len(added),'commands':commands,'temporaryRemoved':True},indent=2),encoding='utf-8')
print(json.dumps({k:result[k]for k in ('calculatedTree','logicalFiles','materializedFiles','commitCreated')}))
