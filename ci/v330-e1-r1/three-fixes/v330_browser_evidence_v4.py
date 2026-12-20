"""Explicit startup/cleanup adapter; every inherited browser assertion is exact."""
from pathlib import Path
import ast,hashlib,json,os,subprocess,sys,traceback
from validation.v330_gate_artifacts_v3 import atomic_json

def assertions(tree):
    return [ast.dump(n,include_attributes=False)for n in ast.walk(tree)if isinstance(n,ast.Assert)]

def transformed(source,kind,backend_script=None):
    old=ast.parse(source);required=assertions(old);tree=ast.parse(source)
    class Reads(ast.NodeTransformer):
        def visit_Call(self,node):
            self.generic_visit(node)
            if isinstance(node.func,ast.Attribute)and isinstance(node.func.value,ast.Attribute)and isinstance(node.func.value.value,ast.Name):
                obj=node.func.value
                if obj.value.id in ('process','proc')and obj.attr=='stderr'and node.func.attr=='read':
                    return ast.copy_location(ast.Call(ast.Name('_v4_stderr',ast.Load()),[obj.value],[]),node)
                if obj.value.id in ('process','proc')and obj.attr=='stdout'and node.func.attr=='readline':
                    return ast.copy_location(ast.Call(ast.Name('_v4_readline',ast.Load()),[obj.value],[]),node)
            if backend_script and isinstance(node.func,ast.Attribute)and isinstance(node.func.value,ast.Name)and node.func.value.id=='subprocess'and node.func.attr=='Popen':
                if node.args and isinstance(node.args[0],ast.List):
                    node.args[0].elts=[ast.Constant(str(backend_script))if isinstance(x,ast.Name)and x.id=='__file__'else x for x in node.args[0].elts]
            return node
    tree=Reads().visit(tree)
    blocks=[n for n in tree.body if isinstance(n,ast.Try)];assert len(blocks)==1,'BROWSER_TRY_BOUNDARY_CHANGED'
    block=blocks[0]
    if kind=='reader':
        handler=ast.parse("try:\n pass\nexcept BaseException:\n results.update(status='ERROR',traceback=traceback.format_exc())\n raise\n").body[0].handlers[0]
        block.handlers.append(handler)
    block.finalbody=ast.parse('_v4_finish(globals())').body
    tree.body.insert(1,ast.Import(names=[ast.alias(name='traceback')]))
    ast.fix_missing_locations(tree)
    assert assertions(tree)==required,'BUSINESS_ASSERTIONS_CHANGED'
    return tree,{'assertionCount':len(required),'assertionsAstSha256':hashlib.sha256(json.dumps(required).encode()).hexdigest(),'unchanged':True}

class Evidence:
    def __init__(self,output,kind):
        self.output=Path(output);self.output.mkdir(parents=True,exist_ok=True);self.kind=kind;self.stdout=[];self.stderr=[]
        self.file={'reader':'browser.json','successor':'browser-successor.json','preview':'large-preview.json'}[kind]
        self.errfile={'reader':'browser-fixture.stderr.txt','successor':'browser-fixture.stderr.log','preview':'large-preview-backend.log'}[kind]
    def capture_stderr(self,proc):
        value=proc.stderr.read();self.stderr.append(value or '')
        (self.output/self.errfile).write_text(''.join(self.stderr),encoding='utf-8');return value
    def readline(self,proc):
        line=proc.stdout.readline();self.stdout.append(line or '')
        (self.output/'fixture.stdout.log').write_text(''.join(self.stdout),encoding='utf-8');return line
    def finish(self,ns):
        ns['_v4_finished']=True
        key='results'if self.kind=='reader'else 'result';result=ns.get(key)
        if not isinstance(result,dict):result={'status':'ERROR'};ns[key]=result
        exc=sys.exc_info()[1]
        if exc is not None and not isinstance(exc,SystemExit):result.update(status='ERROR',traceback=traceback.format_exc())
        desired=result.get('status','ERROR');errors=[]
        atomic_json(self.output/self.file,{**result,'status':'ERROR','businessStatus':desired,'cleanupPending':True})
        proc=ns.get('proc'if self.kind=='preview'else 'process')
        def error(phase,exc):errors.append({'phase':phase,'type':type(exc).__name__,'message':str(exc),'traceback':traceback.format_exc()})
        if self.kind=='preview':
            try:
                if ns.get('stop')is not None:ns['stop'].set()
                if ns.get('observer')is not None:
                    ns['observer'].join(5)
                    if ns['observer'].is_alive():raise RuntimeError('Preview observer did not stop')
            except Exception as caught:error('observer',caught)
        if proc is not None:
            try:
                if proc.poll()is None:
                    if proc.stdin is None or proc.stdin.closed:raise BrokenPipeError('Fixture stdin is already closed')
                    proc.stdin.write('\n'if self.kind=='successor'else 'stop\n');proc.stdin.flush()
            except Exception as caught:error('stop-input',caught)
            if proc.stdin is not None and proc.stdin.closed:proc.stdin=None
            try:
                out,err=proc.communicate(timeout=20 if self.kind=='reader'else 30)
                self.stdout.append(out or '');self.stderr.append(err or '')
            except Exception as caught:
                error('communicate',caught)
                try:
                    proc.terminate();out,err=proc.communicate(timeout=5);self.stdout.append(out or '');self.stderr.append(err or '')
                except Exception as caught:
                    error('terminate',caught)
                    try:
                        proc.kill();out,err=proc.communicate(timeout=5);self.stdout.append(out or '');self.stderr.append(err or '')
                    except Exception as caught:error('kill',caught)
        try:
            if self.kind=='preview'and ns.get('err')is not None:
                stream=ns['err']
                if not stream.closed:stream.flush();os.fsync(stream.fileno());stream.close()
            elif self.stderr:(self.output/self.errfile).write_text(''.join(self.stderr),encoding='utf-8')
            else:(self.output/self.errfile).touch(exist_ok=True)
            (self.output/'fixture.stdout.log').write_text(''.join(self.stdout),encoding='utf-8')
        except Exception as caught:error('persist-streams',caught)
        code=proc.returncode if proc is not None else None;result['backendExit'if self.kind=='preview'else 'fixtureExit']=code
        if desired!='PASS'or errors or code!=0:result['status']='ERROR'
        if self.kind=='successor'and 'Traceback'in ''.join(self.stderr):result['status']='ERROR'
        result.update(cleanupPending=False,cleanupErrors=errors,primaryErrorPreserved=bool(result.get('traceback')))
        atomic_json(self.output/self.file,result)
        atomic_json(self.output/'cleanup-diagnostics.json',{'status':'ERROR'if errors else 'PASS','errors':errors,'exitCode':code})
        return result

def execute(path,kind,output,*,backend_script=None):
    path=Path(path);evidence=Evidence(output,kind);tree,proof=transformed(path.read_bytes(),kind,backend_script)
    atomic_json(evidence.output/'assertion-integrity.json',{'source':str(path),'sourceSha256':hashlib.sha256(path.read_bytes()).hexdigest(),**proof})
    ns={'__name__':'__main__','__file__':str(path),'_v4_stderr':evidence.capture_stderr,'_v4_readline':evidence.readline,'_v4_finish':evidence.finish}
    try:exec(compile(tree,str(path),'exec'),ns)
    except BaseException as error:
        if kind=='preview'and '--backend'in sys.argv:
            if isinstance(error,SystemExit)and error.code in (0,None):return 0
            raise
        successful_exit=isinstance(error,SystemExit)and error.code in (0,None)and ns.get('_v4_finished')is True
        if not successful_exit:
            if not ns.get('_v4_finished'):
                result={'status':'ERROR','traceback':traceback.format_exc()};ns['results'if kind=='reader'else 'result']=result
                evidence.finish(ns)
            if not isinstance(error,SystemExit):print(traceback.format_exc(),file=sys.stderr)
            return 1
    data=json.loads((evidence.output/evidence.file).read_bytes())
    clean=(data.get('cleanupPending')is False and data.get('cleanupErrors')==[]and data.get('backendExit'if kind=='preview'else'fixtureExit')==0)
    return 0 if data.get('status')=='PASS'and clean else 1
