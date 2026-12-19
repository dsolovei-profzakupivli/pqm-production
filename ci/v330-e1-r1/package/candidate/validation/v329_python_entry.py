"""Current Python entry: additive fixtures, original script/arguments unchanged."""
import sys,runpy
from pathlib import Path
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root))
from validation.v329_historical_closure_v1 import install
install(root)
args=sys.argv[1:]
if not args:raise SystemExit('Python command required')
if args[0]=='-B':args=args[1:]
if args[0]=='-m':
 sys.argv=args[1:];runpy.run_module(args[1],run_name='__main__',alter_sys=True)
else:
 sys.argv=args;runpy.run_path(args[0],run_name='__main__')
