"""Current V32.9 routing over the unchanged pinned historical child runner."""
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
HISTORY=ROOT/'validation/document_release_history_v2.py'

def current_source():
    source=HISTORY.read_text(encoding='utf-8')
    token='    route_integrity_suite(suite, root)\n'
    if source.count(token)!=1:
        raise RuntimeError('Historical explicit suite entry changed; review V32.9 routing')
    return source.replace(token,token+
        '    from validation.v329_current_contracts import route_suite\n'
        '    suite=route_suite(suite)\n')

if __name__=='__main__':
    from validation.v329_historical_closure_v1 import install
    install(ROOT)
    scope={'__name__':'__main__','__file__':str(HISTORY)}
    exec(compile(current_source(),str(HISTORY),'exec'),scope)
