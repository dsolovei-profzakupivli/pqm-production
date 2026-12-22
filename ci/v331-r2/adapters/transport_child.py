"""Own writable paths before any test import, including inherited clean()."""
from pathlib import Path
import gc,json,logging,os,runpy,shutil,socket,sys,tempfile,traceback
ROOT=Path('/candidate')
sys.path[:0]=[str(Path(__file__).resolve().parent),str(ROOT),str(ROOT/'validation')]
home=Path(os.environ['PQM_V330_JOB_HOME']).resolve();home.mkdir(parents=True,exist_ok=True)
assert not home.is_relative_to(ROOT),'WRITABLE_OUTPUT_INSIDE_SOURCE'
from r2_job_context import transport_bindings
transport_bindings()
temporary_parent=Path(tempfile.gettempdir()).resolve()
runtime=Path(tempfile.mkdtemp(prefix='pqm-v330-child-')).resolve()
def safe():
    from validation.v330_gate_env import clean as original
    original()
    (home/'logs').mkdir(exist_ok=True)
    for name in ('data','tmp'):(runtime/name).mkdir(exist_ok=True)
    os.environ.update(PQM_DATA_DIR=str(runtime/'data'),PQM_DB_PATH=str(runtime/'data/synthetic.sqlite3'),
      PQM_LOG_DIR=str(home/'logs'),
      PQM_ENABLE_SCHEDULER='0',PQM_ENABLE_PROZORRO_SCHEDULER='0',PQM_ENABLE_VIOLATION_SCHEDULER='0',PQM_ENABLE_NAZK_SCHEDULER='0',
      PQM_ENABLE_GOOGLE='0',PQM_ENABLE_BROWSER='0',PQM_ENABLE_BIDS_UPDATE='0',PQM_BIDS_MODE='disabled',
      TEMP=str(runtime/'tmp'),TMP=str(runtime/'tmp'),TMPDIR=str(runtime/'tmp'))
    tempfile.tempdir=None
safe()
import validation.v330_gate_env as environment
native_clean=environment.clean
def safe_clean():
    environment.clean=native_clean
    try:safe()
    finally:environment.clean=safe_clean
environment.clean=safe_clean
connect=socket.socket.connect
def loopback(sock,address):
    if isinstance(address,tuple)and address[0]not in ('127.0.0.1','::1','localhost'):raise RuntimeError('TEST_EXTERNAL_NETWORK_DENIED')
    return connect(sock,address)
socket.socket.connect=loopback
script=Path(sys.argv[1]);script=(script if script.is_absolute() else ROOT/script).resolve();assert (script.is_relative_to(ROOT) or script.is_relative_to(Path('/execution/adapters'))) and script.is_file()
sys.argv=[str(script),*sys.argv[2:]]
owner={'synthetic':True,'source':str(ROOT),'jobScript':str(script),'logDir':str(home/'logs'),'runtime':str(runtime),'runtimeRemoved':False}
(home/'OWNER.json').write_text(json.dumps(owner),encoding='utf-8')
failed=False;primary=None
try:runpy.run_path(str(script),run_name='__main__')
except BaseException as error:
    failed=not(isinstance(error,SystemExit)and error.code in (0,None))
    if failed:primary={'type':type(error).__name__,'traceback':traceback.format_exc()}
    raise
finally:
    cleanup_error=None
    try:
        logging.shutdown();gc.collect()
        assert runtime.parent==temporary_parent and runtime.name.startswith('pqm-v330-child-')
        if failed and '--fault'not in sys.argv:shutil.copytree(runtime,home/'diagnostic-runtime')
        shutil.rmtree(runtime)
        owner['runtimeRemoved']=True
    except BaseException:
        cleanup_error=traceback.format_exc()
        print(cleanup_error,file=sys.stderr)
    try:
        (home/'OWNER.json').write_text(json.dumps(owner),encoding='utf-8')
        (home/'CLEANUP.json').write_text(json.dumps({'status':'FAIL'if cleanup_error else'PASS','primaryFailure':primary,'cleanupError':cleanup_error,'runtimeRemoved':owner['runtimeRemoved']}),encoding='utf-8')
    except BaseException:
        if primary is None:raise
        traceback.print_exc()
    if cleanup_error and primary is None:raise RuntimeError('OWNED_CHILD_CLEANUP_FAILED')
