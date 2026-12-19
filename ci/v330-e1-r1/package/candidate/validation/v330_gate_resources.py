"""Retain resource probe assertions/timeouts; use real Linux phase RSS sampling."""
from pathlib import Path
import ast,sys
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'validation'))
old=ROOT/'validation/v330_successor_resources.py';source=old.read_text(encoding='utf-8');tree=ast.parse(source)
node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='memory')
lines=source.splitlines(True);lines[node.lineno-1:node.end_lineno]=['from validation.v330_gate_memory import process_memory as memory\n']
updated=''.join(lines)
# Only the observer changes; every seeded product call/assertion stays identical.
def bodies(raw):return [ast.dump(n,include_attributes=False) for n in ast.parse(raw).body if not (isinstance(n,ast.FunctionDef) and n.name=='memory') and not (isinstance(n,ast.ImportFrom) and n.module=='validation.v330_gate_memory')]
assert bodies(source)==bodies(updated)
# Add the approved real HTTP write/readback observer only after Apply is finished.
markers={
 "result={};start=time.perf_counter()":"http_probe=None\nresult={};start=time.perf_counter()",
 "    phase[0]='nazk';start=time.perf_counter();req('/api/nazk-registry/refresh',{'confirmed':True})":"    from validation.v330_gate_http_probe import OfficerProbe\n    http_probe=OfficerProbe(S,url,'71000000');http_probe.start()\n    phase[0]='nazk';start=time.perf_counter();req('/api/nazk-registry/refresh',{'confirmed':True})",
 "    nt=time.perf_counter()-start":"    nt=time.perf_counter()-start\n    http_probe.stop()\n    assert http_probe.report()['status']=='PASS',http_probe.report()",
 "        'googleCalls':f.GOOGLE_CALLS,":"        'actualOfficerHTTPWrites':http_probe.report(),\n        'googleCalls':f.GOOGLE_CALLS,",
 "    stop.set()":"    if http_probe is not None and http_probe.thread.is_alive():http_probe.stop()\n    if http_probe is not None:result['actualOfficerHTTPWrites']=http_probe.report()\n    stop.set()"
}
for before,after in markers.items():
    assert updated.count(before)==1,('Resource observer insertion changed',before)
    updated=updated.replace(before,after)
sys.argv=[str(old),*sys.argv[1:]]
exec(compile(updated,str(old),'exec'),{'__name__':'__main__','__file__':str(old)})
