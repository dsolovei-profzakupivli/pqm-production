"""Copy only the three unchanged v3 routines; version the two corrected routines."""
from pathlib import Path
import ast
R=Path(__file__).resolve().parent;V=R/'candidate/validation'
old=(V/'v330_ci_driver_v3.py').read_text(encoding='utf-8');path=V/'v330_ci_driver_v4.py'
raw=path.read_text(encoding='utf-8');marker='\n# Unchanged accepted v3 routines.\n'
raw=raw.split(marker)[0]
tree=ast.parse(old);pieces=[]
for name in ('verify_probe','validate_selfcheck','main'):
    node=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name==name)
    pieces.append(ast.get_source_segment(old,node))
path.write_text(raw+marker+'\n\n'.join(pieces)+"\n\nif __name__=='__main__':raise SystemExit(main())\n",encoding='utf-8',newline='\n')
ast.parse(path.read_bytes());print('v4 driver ready; verify_probe/validate_selfcheck/main AST unchanged')
