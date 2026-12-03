"""Independent host sampler bound to verified CI context; never a PQM runtime import."""
import argparse
import json
import os
from pathlib import Path
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from validation import v3132_evidence as evidence


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--pid',type=int,required=True)
    parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    output=args.output;result={'success':False,'samples':0,'scope':'host process outside server cgroup'}
    try:
        context=json.loads(os.environ['PQM_RESOURCE_EXPECTED_CONTEXT'])
        evidence.require(context['mode']=='linux' and context['host_pid']==args.pid and context['id']==evidence.identity_id(context),'sampler context mismatch')
        result['identity_id']=context['id']
        with (output/'external-cgroup-samples.jsonl').open('w') as log:
            while True:
                final=(output/'sampler.stop').exists()
                measurement=evidence.sample(context,'external',folder=output)
                sample={**measurement,'pid':args.pid,'final':final,
                    **{'memory.'+key:measurement[key] for key in ('current','peak','max','stat','events')},
                    'memory.swap.max':measurement['swap_max'],'memory.swap.current':measurement['swap_current']}
                evidence.require(sample['memory.max']<=2000000000 and sample['memory.swap.max']==0,'cgroup limit mismatch')
                log.write(json.dumps(sample)+'\n');log.flush();result['samples']+=1
                if final:result['final_sample']=sample;break
                time.sleep(.05)
        result['success']=result['samples']>0
    except Exception as exc:result['error']=repr(exc)
    finally:(output/'external-sampler-result.json').write_text(json.dumps(result,indent=2))
    return 0 if result['success'] else 1
if __name__=='__main__':raise SystemExit(main())
