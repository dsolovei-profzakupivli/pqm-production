"""Close the test measurement window from a separate client cgroup."""
import argparse
import base64
import json
import os
from pathlib import Path
import sys
import time
import urllib.request
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from validation.v3132_evidence import require,process

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--origin',required=True);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();context=json.loads(os.environ['PQM_RESOURCE_EXPECTED_CONTEXT'])
    clock=process(os.getpid(),self_process=True)
    require(clock['time_ns']==context['time_ns'] and clock['boot_id']==context['boot_id'],'seal clock mismatch')
    start=time.monotonic_ns()
    with urllib.request.urlopen(args.origin+'/__fixture/seal',timeout=20) as response:
        body=json.loads(response.read());proof=json.loads(base64.urlsafe_b64decode(response.headers['X-PQM-Test-Evidence']))
        require(response.status==200 and body['identity_id']==context['id'] and proof['identity_id']==context['id'],'seal identity mismatch')
    result={'client_clock':clock,'identity_id':context['id'],'started_ns':start,'finished_ns':time.monotonic_ns(),'http_status':200,'provenance':proof}
    (args.output/'seal-receipt.json').write_text(json.dumps(result));return 0
if __name__=='__main__':raise SystemExit(main())
