"""Explicit platform launch plus primary-error-preserving inherited browser flow."""
from pathlib import Path
import argparse,os,sys
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'validation')]
def main():
    from playwright.sync_api import BrowserType
    p=argparse.ArgumentParser();p.add_argument('kind',choices=['reader','successor']);p.add_argument('output');a=p.parse_args()
    exe=os.environ.get('PQM_V330_CHROMIUM')
    if sys.platform.startswith('linux')or exe:
        assert exe and Path(exe).is_file(),'Explicit installed Chromium required'
        native=BrowserType.launch
        def launch(self,*args,**kwargs):
            kwargs.pop('channel',None);kwargs['executable_path']=exe;return native(self,*args,**kwargs)
        BrowserType.launch=launch
    os.environ.setdefault('PQM_V330_TEST_PYTHON',sys.executable)
    from validation.v330_browser_evidence_v4 import execute
    path=ROOT/('validation/v330_browser.py'if a.kind=='reader'else 'validation/v330_successor_browser.py')
    sys.argv=[str(path),a.output]
    return execute(path,a.kind,a.output)
if __name__=='__main__':raise SystemExit(main())
