"""Load the pinned E1/E2 operation catalogue without its machine-specific paths."""
import ast,copy,hashlib,json,os,pathlib,re,sqlite3,sys,time,statistics,traceback,zipfile
from types import SimpleNamespace
from unittest.mock import patch
from validation.v31_4.fixtures import f
import edr_monitoring_projection as projection
import supplier_classification as classification
from edr_cache_contract import PLAN as APPROVED

ARCHIVE_SHA='1142c4961ce985d88d53c4abeeb1b1e6c9656c0af6b96e82c76bd15e5a510d6e'

def load(output):
 archive=pathlib.Path(__file__).with_name('accepted_e12.zip');raw=archive.read_bytes()
 if hashlib.sha256(raw).hexdigest()!=ARCHIVE_SHA:raise ValueError('Accepted E1/E2 archive changed')
 ns=dict(globals(),__name__='accepted_e12_catalogue',O=output,P=pathlib.Path(__file__).resolve().parents[2],CONTRACT=copy.deepcopy(APPROVED['contract']))
 with zipfile.ZipFile(archive) as z:
  exec(compile(z.read('mechanism.py').decode('utf-8-sig'),'accepted_e12/mechanism.py','exec'),ns)
  tree=ast.parse(z.read('study.py').decode('utf-8-sig'))
 start=next(i for i,n in enumerate(tree.body) if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='BASE' for t in n.targets))
 end=next(i for i,n in enumerate(tree.body[start:],start) if isinstance(n,ast.Assert))
 nodes=tree.body[start:end+1]+[n for n in tree.body[end+1:] if isinstance(n,(ast.FunctionDef,ast.ClassDef,ast.Assign,ast.AnnAssign))]
 exec(compile(ast.Module(nodes,type_ignores=[]),'accepted_e12/study-catalogue','exec'),ns)
 if ns['PLAN']['object_manifest']!=APPROVED['object_manifest']:raise ValueError('Compiled E1/E2 plan differs')
 return SimpleNamespace(**ns)
