"""Executed Gate57 controller with accepted source/reuse bindings only."""
from pathlib import Path
import argparse,json,time
import three_host as S
import ci_full as F
from ci_integrity import check
from ci_current import context

PHASES=('prepare','verify-reuse','layout','image-source','selfcheck','gate','supplement','postidentity','collect')

def view(root):
    env=vars(S.isolated_view(root)).copy()
    env['current_image']=S.current_image
    return env

def collect(root):
    # Accepted stage-aware raw collector, same full-Gate phase inventory.
    import types
    env=dict(vars(S.H),current_image=S.current_image)
    types.FunctionType(S.H.collect.__code__,env,'collect',S.H.collect.__defaults__)(root)

def main():
    p=argparse.ArgumentParser();p.add_argument('phase',choices=[*PHASES,'export','final']);p.add_argument('--root',required=True);a=p.parse_args();root=Path(a.root).resolve();context(root,a.phase)
    if a.phase=='export':S.H.export(root);return
    if a.phase=='final':print(json.dumps(F.final(root,view(root))));return
    record={'phase':a.phase,'status':'FAIL','startedAt':time.time()}
    try:
        if a.phase=='prepare':S.contract();S.H.prepare(root);S.overlay(root)
        elif a.phase=='verify-reuse':
            S.verify_reuse(root);S.SAVE(root/'evidence/host/IMAGES.json',{'gate':S.current_image(root)['image']})
        elif a.phase in('layout','image-source'):S.isolated_view(root).addressed(root,a.phase)
        elif a.phase=='selfcheck':S.isolated_view(root).probe(root,'selfcheck')
        elif a.phase in('gate','supplement','postidentity'):F.execute(root,a.phase,view(root))
        elif a.phase=='collect':collect(root)
        record['status']='PASS'
    except BaseException as e:record['error']=S.H.redacted(type(e).__name__+': '+str(e));raise
    finally:record['finishedAt']=time.time();S.SAVE(root/('evidence/host/PHASE-'+a.phase+'.json'),record)

if __name__=='__main__':main()
