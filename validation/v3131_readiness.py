"""Small external-client HTTP readiness proof on the isolated Docker network."""
import argparse
import json
from pathlib import Path
import time
import urllib.request


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--origin',required=True)
    parser.add_argument('--output',required=True,type=Path)
    parser.add_argument('--smoke',action='store_true')
    args=parser.parse_args()
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline=time.monotonic()+180
    last_error=None
    while time.monotonic()<deadline:
        try:
            ready=json.loads((args.output/'server-ready.json').read_text())
            assert ready['smoke_only']==args.smoke
            if not args.smoke:
                assert ready['warm_suppliers']>=15603 and ready['preview_suppliers']>=15227
            with opener.open(args.origin+'/__fixture/state',timeout=3) as response:
                assert response.status==200
                raw=response.read();state=json.loads(raw)
            assert not state['busy'] and state['control']['heavy_active']==0
            result={'origin':args.origin,'response_bytes':len(raw),'server_epoch':state['epoch'],
                    'warm_suppliers':ready['warm_suppliers'],'preview_suppliers':ready['preview_suppliers'],
                    'memory':state['memory'],'smoke_only':args.smoke,'status':'PASS'}
            (args.output/'readiness.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
            print('Readiness HTTP PASS',flush=True)
            return 0
        except (OSError,ValueError,KeyError,AssertionError) as error:
            last_error=repr(error);time.sleep(1)
    (args.output/'readiness-failure.json').write_text(json.dumps({'status':'FAIL','last_error':last_error}),encoding='utf-8')
    raise RuntimeError('Isolated HTTP readiness failed: '+str(last_error))


if __name__=='__main__':raise SystemExit(main())
