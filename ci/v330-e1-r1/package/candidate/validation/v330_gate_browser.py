"""Platform-only browser launcher; original real-browser assertions unchanged."""
from pathlib import Path
import argparse,os,sys,runpy
from playwright.sync_api import BrowserType
ROOT=Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser();p.add_argument('kind',choices=['reader','successor']);p.add_argument('output');a=p.parse_args()
exe=os.environ.get('PQM_V330_CHROMIUM')
if sys.platform.startswith('linux') or exe:
    if not exe or not Path(exe).is_file():raise RuntimeError('Explicit installed Chromium executable required')
    launch=BrowserType.launch
    def platform_launch(self,*args,**kwargs):
        kwargs.pop('channel',None);kwargs['executable_path']=exe
        return launch(self,*args,**kwargs)
    BrowserType.launch=platform_launch
os.environ.setdefault('PQM_V330_TEST_PYTHON',sys.executable)
script=ROOT/('validation/v330_browser.py' if a.kind=='reader' else 'validation/v330_successor_browser.py')
sys.argv=[str(script),a.output];runpy.run_path(str(script),run_name='__main__')
