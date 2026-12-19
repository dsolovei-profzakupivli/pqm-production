"""Container-only evidence survival probe; never a product resource measurement."""
from pathlib import Path
import argparse,base64,hashlib,json,os,time
from validation.v330_gate_artifacts_v3 import atomic_json
p=argparse.ArgumentParser();p.add_argument('--output',required=True);p.add_argument('--scenario',choices=['success','fail','kill','oom'],required=True);a=p.parse_args()
out=Path(a.output).resolve();out.mkdir(parents=True,exist_ok=True)
assert os.getuid()==10001,'PROBE_REQUIRES_UID10001'
assert out.is_relative_to(Path('/evidence'))and not out.is_relative_to(Path('/tmp')),'PERSISTENT_EVIDENCE_REQUIRED'
atomic_json(out/'outcomes.json',{'fixtureOnly':True,'outcomes':[{'id':'artifact.probe','status':'PASS'}]})
atomic_json(out/'resources.json',{'fixtureOnly':True,'uid':os.getuid(),'scenario':a.scenario})
with (out/'probe.log').open('wb')as log:log.write(b'persist before exit or OOM\n');log.flush();os.fsync(log.fileno())
(out/'screenshot.png').write_bytes(base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII='))
rows=[{'path':p.name,'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}for p in sorted(out.iterdir())if p.is_file()]
atomic_json(out/'PROBE-MANIFEST.json',{'fixtureOnly':True,'files':rows,'uid':10001})
atomic_json(out/'READY.json',{'ready':True,'scenario':a.scenario,'fixtureOnly':True})
if a.scenario=='success':raise SystemExit(0)
if a.scenario=='fail':raise SystemExit(7)
if a.scenario=='kill':
    while True:time.sleep(1)
blocks=[]
while True:blocks.append(bytearray(1024*1024))
