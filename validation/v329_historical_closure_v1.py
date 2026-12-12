"""Additive exact-byte sources for all missing historical pairs; old pins untouched."""
import base64,hashlib,json
from pathlib import Path
PIN='32cb59954da8014b424ed73410c4b55516e18c4df264cf879cbdf6675a3b4c15'
_installed=False
def install(root=None):
 global _installed
 if _installed:return
 root=Path(root)if root else Path(__file__).resolve().parents[1]
 raw=(root/'validation/fixtures/v329_historical_closure_v1.json').read_bytes()
 if hashlib.sha256(raw).hexdigest()!=PIN:raise AssertionError('V32.9 historical closure SHA256 mismatch')
 data=json.loads(raw)
 from validation import v32_historical_blobs as old
 checker=old.HistoricalBlobs();allowed={};contents={}
 if data.get('schema')!=1 or data['references']!={k:v['tree']for k,v in checker.references.items()}:raise AssertionError('Historical reference mismatch')
 for oid,entry in data['blobs'].items():
  b=base64.b64decode(entry['base64'],validate=True)
  if old.blob_oid(b)!=oid or hashlib.sha256(b).hexdigest()!=entry['sha256']or len(b)!=entry['size']:raise AssertionError('Historical blob mismatch')
  contents[oid]=b
 for entry in data['entries']:
  pair=(entry['path'],entry['oid'])
  if pair not in checker.pinned or pair in allowed or entry['oid']not in contents:raise AssertionError('Unexpected historical pair')
  allowed[pair]=contents[entry['oid']]
 if data.get('historicalImportContracts')!={'_pqm_functionality_parent_server': {'commit': '43b14a99c97382ab3e220fdd24699d001faa827b', 'tree': '2aae4ef0e41a0e8cc4a14d3fedc9b26fe160ff23', 'server': 'f71c11d2ceebbc992a43b98a3d1336f9ec6965a0', 'module': '16b877c3219e7270f4473d7fe54362dfe2e1a526'}, '_sandbox_clarity_parent_server': {'commit': '4d7ccba3a0d5157fcc9fddf1e6885d944aa4feac', 'tree': '9da62050fada5c83dce2b4d8d64fbef8b2b6c173', 'server': 'cacf247638f3fd609c5d625ef356155dd0f6f4aa', 'module': '16b877c3219e7270f4473d7fe54362dfe2e1a526'}}:raise AssertionError('Historical import contract mismatch')
 if set(contents)!=({v['oid']for v in data['entries']}|{c['module']for c in data['historicalImportContracts'].values()}):raise AssertionError('Unused historical blobs')
 original=old.HistoricalBlobs
 class AdditiveHistoricalBlobs(original):
  def read(self,source,name,oid):
   if (name,oid)in allowed:return allowed[name,oid]
   return super().read(source,name,oid)
 old.HistoricalBlobs=AdditiveHistoricalBlobs

 # Exact old aliases can import a private historical module; runtime cannot.
 import builtins,types
 native_import=builtins.__import__;cache={}
 def scoped_import(name,globals=None,locals=None,fromlist=(),level=0):
  contract=data['historicalImportContracts'].get((globals or {}).get('__name__'))
  if name=='protocol_pdf' and level==0 and contract:
   caller=Path(globals['__file__']);server=caller.read_bytes()
   if old.blob_oid(server)!=contract['server']:raise AssertionError('Historical importer identity mismatch')
   oid=contract['module']
   if oid not in cache:
    module=types.ModuleType('_pqm_v329_history_'+oid);module.__file__='<pinned historical protocol_pdf>'
    exec(compile(contents[oid],module.__file__,'exec'),module.__dict__);cache[oid]=module
   return cache[oid]
  return native_import(name,globals,locals,fromlist,level)
 builtins.__import__=scoped_import
 _installed=True
