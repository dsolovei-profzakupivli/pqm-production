"""Read-only verified closure for exact immutable historical inputs, gitless Linux."""
import hashlib,json,os,zipfile,subprocess
from pathlib import Path
_INDEX=None;_ZIP=None

def load():
    global _INDEX,_ZIP
    if _INDEX is not None:return _INDEX,_ZIP
    folder=Path(os.environ.get('PQM_V330_CLOSURE') or Path(__file__).resolve().parents[2]/'closure').resolve()
    raw=(folder/'INDEX.json').read_bytes()
    expected=os.environ.get('PQM_V330_CLOSURE_INDEX_SHA256')
    if expected and hashlib.sha256(raw).hexdigest()!=expected:raise AssertionError('Closure index SHA256 mismatch')
    index=json.loads(raw);bundle=folder/index['bundle']
    if hashlib.sha256(bundle.read_bytes()).hexdigest()!=index['bundleSha256']:raise AssertionError('Closure bundle SHA256 mismatch')
    z=zipfile.ZipFile(bundle)
    if set(z.namelist())!={'blobs/'+key for key in index['objects']} or len(z.namelist())!=len(index['objects']):raise AssertionError('Closure members mismatch')
    _INDEX,_ZIP=index,z
    return index,z

def read(key):
    index,z=load();entry=index['objects'][key];raw=z.read('blobs/'+key)
    if len(raw)!=entry['bytes'] or hashlib.sha256(raw).hexdigest()!=entry['sha256'] or hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()!=key:raise AssertionError('Historical blob identity mismatch: '+key)
    return raw

_installed=False

def install():
    global _installed
    if _installed:return
    native=subprocess.run
    def command(args,*a,**kw):
        if isinstance(args,(list,tuple)) and len(args)==4 and list(args[:3])==['git','cat-file','blob']:
            index,_=load()
            if args[3] in index['objects']:
                raw=read(args[3])
                if kw.get('text') or kw.get('encoding'):raw=raw.decode(kw.get('encoding') or 'utf-8',kw.get('errors') or 'strict')
                return subprocess.CompletedProcess(args,0,raw,'' if isinstance(raw,str) else b'')
        return native(args,*a,**kw)
    subprocess.run=command;_installed=True
