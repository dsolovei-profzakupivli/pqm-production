"""Always-save only explicitly recorded experiment containers, including FAIL."""
import argparse,json,re,subprocess
from pathlib import Path
from linux_metrics import Cgroup
p=argparse.ArgumentParser();p.add_argument('--output',required=True,type=Path);a=p.parse_args();out=a.output
if not out.exists():raise SystemExit(0)
image=json.loads((out/'image.json').read_text())['Id'] if (out/'image.json').exists() else None
records=[]
for before in out.glob('full-*/docker-before.json'):
    row=json.loads(before.read_text());container=row['Id']
    if not re.fullmatch('[0-9a-f]{64}',container) or row['Image']!=image:raise RuntimeError('Refuse unknown Docker target')
    current=subprocess.run(['docker','inspect',container],capture_output=True)
    if current.returncode:records.append({'id':container,'state':'already_removed'});continue
    state=json.loads(current.stdout)[0]
    if state['Image']!=image:raise RuntimeError('Container image identity changed')
    folder=before.parent
    if state['State']['Running']:
        try:
            final=Cgroup(state['State']['Pid']).sample()
            (folder/'abort-external-final.json').write_text(json.dumps(final,indent=2),encoding='utf8')
        except Exception as error:(folder/'abort-final-error.txt').write_text(repr(error),encoding='utf8')
        subprocess.run(['docker','stop','--time','30',container],check=True)
    with (folder/'container-always.log').open('wb') as log:subprocess.run(['docker','logs',container],stdout=log,stderr=subprocess.STDOUT,check=True)
    (folder/'docker-always.json').write_bytes(subprocess.check_output(['docker','inspect',container]))
    subprocess.run(['docker','rm',container],check=True);records.append({'id':container,'state':'collected_stopped_removed'})
(out/'always-collection.json').write_text(json.dumps(records,indent=2),encoding='utf8')
