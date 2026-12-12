"""Install verified additive sources in the unchanged historical child runner."""
from pathlib import Path
import runpy,sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
if __name__=='__main__':
    from validation.v329_historical_closure_v1 import install
    install(ROOT)
    runpy.run_path(str(ROOT/'validation/document_release_history_v2.py'),run_name='__main__')