"""Module-local TemporaryDirectory proxy for exactly the two pinned test sites."""
from pathlib import Path
from contextlib import contextmanager
import ast,inspect,os,tempfile
from validation.v330_private_staging_v4 import PrivateTree

@contextmanager
def fixture_scope(module,scratch):
    origin=Path(module.__file__).resolve();tree=ast.parse(origin.read_bytes())
    sites={n.lineno for n in ast.walk(tree)if isinstance(n,ast.Call)and isinstance(n.func,ast.Attribute)and isinstance(n.func.value,ast.Name)
           and n.func.value.id=='tempfile'and n.func.attr=='TemporaryDirectory'and any(k.arg=='dir'for k in n.keywords)}
    assert len(sites)==2,'TAXONOMY_TEMP_SITES_CHANGED'
    private=PrivateTree(scratch,origin.parent,('pqm-v330-taxonomy-',))
    native=module.tempfile;events=[]
    class Proxy:
        def __getattr__(self,key):return getattr(native,key)
        def TemporaryDirectory(self,*args,**kwargs):
            frame=inspect.currentframe().f_back
            assert Path(frame.f_code.co_filename).resolve()==origin and frame.f_lineno in sites,'UNAPPROVED_TAXONOMY_TEMP_CALL'
            requested=Path(kwargs['dir']).resolve()
            assert requested in {Path.cwd().resolve(),origin.parent},'UNEXPECTED_FIXTURE_DIR'
            private.guard(private.root,directory=True)
            kwargs['dir']=private.root
            result=native.TemporaryDirectory(*args,**kwargs)
            events.append({'module':module.__name__,'origin':str(origin),'line':frame.f_lineno,'requested':str(requested),'created':result.name})
            return result
    module.tempfile=Proxy()
    try:yield events
    finally:module.tempfile=native;assert Path(module.__file__).resolve()==origin
