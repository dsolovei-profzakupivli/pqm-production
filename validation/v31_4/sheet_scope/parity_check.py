"""Full-size transport parity, not a resource run or profiling matrix."""
import ast,gzip,hashlib,json,sys,types
from pathlib import Path
import core as c
here=Path(__file__).parent;reference=gzip.decompress((here/'accepted_core.py.gz').read_bytes())
assert hashlib.sha256(reference).hexdigest()==json.loads((here/'accepted-reference.json').read_text())['sha256']
def definitions(source):return {node.name:ast.dump(node,include_attributes=False) for node in ast.parse(source).body if isinstance(node,(ast.FunctionDef,ast.ClassDef))}
old_defs=definitions(reference);new_defs=definitions(Path(c.__file__).read_text(encoding='utf8'))
unchanged=['Book','Session','fixture','callback_functions','scoped_planner','id_reader']
assert all(old_defs[name]==new_defs[name] for name in unchanged)
c.ROOT.mkdir(parents=True,exist_ok=True);c.bootstrap(c.ROOT/'work')
old=types.ModuleType('accepted_core_reference');old.__file__=str(here/'accepted_core.py')
exec(compile(reference,old.__file__,'exec'),old.__dict__)
old.server=c.server;old.engine=c.engine
rows=[]
for scenario in ('A','conflicts'):
    book=c.Book(c.ROOT/'synthetic-inputs',scenario=scenario);book.generate(2)
    for scope in ('all','ФОП','ЮО'):
        before=c.server.SANDBOX_MODE
        expected,dupes=old.load_source(book,scope);actual,actual_dupes=c.load_source(book,scope)
        a=c.digest(expected);b=c.digest(actual)
        assert a==b and dupes==actual_dupes and c.server.SANDBOX_MODE==before
        rows.append(dict(scenario=scenario,scope=scope,rows=len(actual['rows']),sha256=a,equivalent=True))
        del expected,actual,dupes,actual_dupes
(c.ROOT/'transport-parity.json').write_text(json.dumps({'unchanged_AST':unchanged,'comparisons':rows,'Linux_resource_acceptance':False},ensure_ascii=False,indent=2),encoding='utf8')
for path in (c.ROOT/'synthetic-inputs').glob('*.json'):
    assert path.resolve().is_relative_to(c.ROOT.resolve());path.unlink()
print(json.dumps({'transport_comparisons':len(rows),'unchanged_AST_definitions':len(unchanged)}))
